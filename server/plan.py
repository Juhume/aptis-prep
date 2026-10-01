"""Plan de estudio hasta el examen y estado para la pantalla «Hoy».

Todo es determinista y sale de lo hecho en la plataforma (tabla attempts): nada se apunta a mano.
El plan tiene un esqueleto por fechas (diagnóstico, bloques de práctica, simulacros, afinado, víspera) que se
genera a partir de la fecha de inicio y la del examen (config.py), y los huecos «flexibles» se rellenan con la
destreza que más lejos está de su objetivo.
"""
import datetime as dt
import json
from pathlib import Path
from urllib.parse import quote

import config

ROOT = Path(__file__).resolve().parent.parent
SCORING = ROOT / 'www' / 'data' / 'scoring.json'
EXAM_DAY = config.EXAM_DAY
START_DAY = config.START_DAY
SKILLS = ('core', 'reading', 'listening', 'writing', 'speaking')
STALE_DAYS = 10


def scoring():
    try:
        return json.loads(SCORING.read_text())
    except (OSError, ValueError):
        return {}


LEVELS = ('A1', 'A2', 'B1', 'B2', 'C1')   # los que Aptis General da por destreza


def target_level(sc):
    """El nivel MCER que buscas en cada destreza (scoring.json > target_level): de A1 a C1; si no, B2."""
    lv = sc.get('target_level', 'B2')
    return lv if lv in LEVELS else 'B2'


def level_cut(c, sc):
    """Corte de la escala 0-50 para el nivel objetivo (None en Core, que no tiene niveles)."""
    return sc.get('cuts', {}).get(c, {}).get(target_level(sc))


def cefr_of(component, scale, sc=None):
    sc = sc or scoring()
    cuts = sc.get('cuts', {}).get(component)
    if scale is None or not cuts:
        return None
    level = 'A0'
    for lv in ('A1', 'A2', 'B1', 'B2', 'C1'):
        if lv in cuts and scale >= cuts[lv]:
            level = lv
    return level


def grey_zone(component, scale, sc):
    """Zona gris: a menos de 1 SEM por debajo de un corte. Con un G&V alto Aptis sube de nivel
    (solo sube; el umbral de G&V no es público)."""
    sem = sc.get('sem', {}).get(component)
    cuts = sc.get('cuts', {}).get(component, {})
    if scale is None or not sem:
        return None
    for lv in ('C1', 'B2', 'B1'):
        c = cuts.get(lv)
        if c is not None and c - sem <= scale < c:
            return lv
    return None


# ------------------------------------------------------------------ calendario
# Cada día: lista de bloques. Un bloque es (componente, parte|None, minutos, etiqueta, modo, set)
# 'flex' = la destreza más débil; 'flexprod' = writing o speaking, la más débil de las dos;
# 'flexrec' = reading o listening, la más débil.
B = lambda c, p=None, m=15, t=None, mode='practice', ref=None: {'c': c, 'p': p, 'min': m, 't': t, 'mode': mode, 'ref': ref}  # noqa: E731

DAY_NAMES = ('Lunes', 'Martes', 'Miércoles', 'Jueves', 'Viernes', 'Sábado', 'Domingo')

# Semana tipo (lun=0): ~45-55 min entre semana. El fin de semana se descansa, salvo simulacro o diagnóstico.
WEEKDAY = {
    0: [B('core', 1, 10, 'Grammar'), B('reading', 2, 10), B('writing', 2, 8), B('writing', 3, 12), B('p4', 4, 5, 'Speaking P4 · 4 minutos'),
        B('srs', None, 8, 'Repaso')],
    1: [B('core', 2, 8, 'Vocabulary'), B('listening', 1, 10), B('writing', 2, 8), B('speaking', 2, 8), B('speaking', 3, 8),
        B('srs', None, 8, 'Repaso')],
    2: [B('core', 1, 10, 'Grammar'), B('reading', 4, 12), B('writing', 4, 25), B('p4', 4, 5, 'Speaking P4 · 4 minutos'), B('srs', None, 5, 'Repaso')],
    3: [B('core', 2, 8, 'Vocabulary'), B('listening', 4, 10), B('listening', 3, 6), B('speaking', 4, 10), B('srs', None, 8, 'Repaso')],
    4: [B('flexrec', None, 15), B('flexprod', None, 20), B('p4', 4, 5, 'Speaking P4 · 4 minutos'), B('srs', None, 8, 'Repaso')],
}
# Bloque de mantenimiento semanal de cada destreza: el resto de sus bloques fijos pasan a las destrezas
# por debajo de su objetivo cuando esta ya lo supera (lunes reading, martes speaking, miércoles writing, jueves listening)
MAINT = {'reading': 0, 'speaking': 1, 'writing': 2, 'listening': 3}
MAX_MOCKS = 3   # tantos como sets reservados por componente en scoring.json > mock_pool


def build_calendar(start, exam, sc=None):
    """Esqueleto del plan a partir de la fecha de inicio y la del examen. Devuelve (días fijos, recta final):
    {fecha: (título, bloques)} y {fecha: bloques}. Los días que no salen aquí siguen la semana tipo (WEEKDAY).

    - Diagnóstico: el examen entero repartido en los 3 primeros días, con sets propios reservados
      (scoring.json > diag_pool), y un cuarto día para leer la nota y la estrategia.
    - Simulacros: hasta 3, en sábado, a 1, 2 y 3 semanas del examen (el sábado de esa semana o el anterior), con
      el repaso al día siguiente. El día antes del primero, el test oficial de práctica en la interfaz real.
    - Recta final: los días -4 y -3 sin material nuevo, el -2 afinado y el -1 víspera.

    Si dos cosas caen el mismo día gana la que se coloca antes: examen > víspera > diagnóstico > afinado >
    lectura del diagnóstico > simulacros > recta final. En un plan corto se caen primero los simulacros más
    tempranos (no caben antes del 6.º día) y después la recta final."""
    sc = sc if sc is not None else scoring()
    diag = sc.get('diag_pool', {})
    cal, late = {}, {}

    def put(day, title, blocks, *, into=None):
        k = day.isoformat()
        if not (start <= day <= exam) or k in cal or k in late:
            return False
        if into is None:
            cal[k] = (title, blocks)
        else:
            into[k] = blocks
        return True

    s = lambda n: start + dt.timedelta(days=n)  # noqa: E731
    e = lambda n: exam - dt.timedelta(days=n)   # noqa: E731
    put(exam, 'Examen', [])
    put(e(1), 'Víspera', [B('guide', 'frases', 15, 'Frases clave y logística'), B('speaking', 1, 5, 'Calentar: Part 1'),
                          B('srs', None, 10, 'Repaso')])
    # Diagnóstico: conocer el formato haciendo el examen entero, repartido en 3 días
    put(s(0), 'Diagnóstico I', [B('core', None, 25, 'Core completo', 'exam', diag.get('core')),
                                B('reading', None, 35, 'Reading completo', 'exam', diag.get('reading'))])
    put(s(1), 'Diagnóstico II', [B('listening', None, 40, 'Listening completo', 'exam', diag.get('listening')),
                                 B('srs', None, 5, 'Repaso')])
    put(s(2), 'Diagnóstico III', [B('writing', None, 50, 'Writing completo', 'exam', diag.get('writing')),
                                  B('speaking', None, 15, 'Speaking completo', 'exam', diag.get('speaking'))])
    # Afinado final: lo más débil + frases hechas, nada nuevo
    put(e(2), 'Afinado', [B('core', 1, 10, 'Grammar'), B('flex', None, 20), B('speaking', 4, 10, None), B('srs', None, 10, 'Repaso')])
    put(s(3), 'Lee tu diagnóstico', [B('guide', 'nota', 15, 'Guía: tu nota y la estrategia'), B('flex', None, 20),
                                     B('srs', None, 10, 'Repaso')])
    # Simulacros completos, en sábado; el día siguiente, repasar lo fallado, poco y ligero
    mocks = []
    for k in range(1, MAX_MOCKS + 1):
        m = e(7 * k)
        m -= dt.timedelta(days=(m.weekday() - 5) % 7)
        if m >= s(5):
            mocks.append(m)
    mocks.sort()
    for i, m in enumerate(mocks, 1):
        near = i == len(mocks) and (exam - m).days <= 10   # el último, ya con la logística del examen encima
        put(m, f'Simulacro {i}', [B('mock', None, 165, 'Simulacro completo', 'exam')]
            + ([B('guide', 'dia', 2, '¿Sabes ya la sede y la hora del examen?')] if near else []))
        put(m + dt.timedelta(days=1), 'Repaso del simulacro',
            [B('mockreview', None, 15, 'Revisa el simulacro de ayer'), B('flexprod', None, 20), B('srs', None, 10, 'Repaso')]
            + ([B('guide', 'dia', 2, 'Sede, documento y ruta para el examen')] if near else []))
    # La interfaz real (TestReach) una vez antes del primer simulacro, en un día más ligero
    if mocks and mocks[0] - dt.timedelta(days=1) >= s(4):
        d = mocks[0] - dt.timedelta(days=1)
        put(d, DAY_NAMES[d.weekday()], [B('ext', 'examen', 30, 'Test oficial de práctica (interfaz real)'), B('writing', 2, 8),
                                        B('p4', 4, 5, 'Speaking P4 · 4 minutos'), B('srs', None, 8, 'Repaso')])
    # La última semana el núcleo se adelgaza: sin writing largo nuevo salvo si es lo débil
    if e(4) > s(3):
        put(e(4), None, [B('writing', 4, 25), B('speaking', None, 15, 'Speaking completo', 'exam'), B('srs', None, 8, 'Repaso')], into=late)
    if e(3) > s(3):
        put(e(3), None, [B('flexrec', None, 20), B('flexprod', None, 20), B('srs', None, 8, 'Repaso')], into=late)
    return cal, late


SCHEDULE, LATE = build_calendar(START_DAY, EXAM_DAY)
MOCK_DAYS = sorted(k for k, v in SCHEDULE.items() if any(b['c'] == 'mock' for b in v[1]))


# Minutos reales de una parte suelta, con la corrección leída (los bloques reasignados heredaban los del bloque
# original y un Writing P4 salía «10′»)
PART_MIN = {'core': {1: 10, 2: 8}, 'reading': {1: 6, 2: 8, 3: 8, 4: 12}, 'listening': {1: 10, 2: 6, 3: 6, 4: 10},
            'writing': {1: 4, 2: 8, 3: 12, 4: 30}, 'speaking': {1: 4, 2: 6, 3: 6, 4: 6}}


def blocks_for(day):
    k = day.isoformat()
    if day > EXAM_DAY:
        return ('Después del examen', [])
    if day < START_DAY:
        return ('El plan aún no ha empezado', [])
    if k in SCHEDULE:
        return SCHEDULE[k]
    if k in LATE:
        return ('Recta final', LATE[k])
    return (DAY_NAMES[day.weekday()], WEEKDAY.get(day.weekday(), []))


# ------------------------------------------------------------------ niveles
# Sets oficiales (`<componente>-oficial`, p. ej. si importas el test oficial de práctica para uso propio): nunca entran
# en la rotación de práctica ni en los simulacros, y sirven de ancla para corregir la dificultad de los sets propios.
OFFICIAL = '-oficial'


def equating(con):
    """Desfase por destreza entre los sets propios y el test oficial: oficial − media de al menos 2 tests propios
    hechos en la semana ANTERIOR al oficial (los posteriores mezclan el progreso con la dificultad del set), a la
    mitad y acotado a ±3. Si el oficial se hace antes que ningún set propio, no hay desfase."""
    off = {}
    for c in ('core', 'reading', 'listening'):
        o = con.execute("SELECT scale, day FROM attempts WHERE component=? AND part=0 AND ref LIKE ? AND scale IS NOT NULL"
                        " AND mode != 'discarded' ORDER BY ts DESC LIMIT 1", (c, '%' + OFFICIAL)).fetchone()
        if not o:
            continue
        own = [r['scale'] for r in con.execute(
            "SELECT scale FROM attempts WHERE component=? AND part=0 AND scale IS NOT NULL AND mode != 'discarded'"
            " AND ref NOT LIKE ? AND julianday(day) BETWEEN julianday(?) - 7 AND julianday(?)",
            (c, '%' + OFFICIAL, o['day'], o['day']))]
        if len(own) >= 2:
            off[c] = max(-3, min(3, round((o['scale'] - sum(own) / len(own)) / 2)))
    return off


# Con un único test la nota es poco fiable (SEM de 2-4 puntos): para dar una destreza por segura se le quita esto
ONE_TEST_DOUBT = 2


def levels(con, today, sc):
    """Nivel estimado por destreza: media ponderada de los 3 últimos tests completos (más peso al último).
    `cons` es la lectura prudente (la peor de las dos últimas, o la única menos ONE_TEST_DOUBT): con ella se decide
    si una destreza está a salvo, para que un test con suerte no la saque del plan.
    `status`: below (por debajo del corte del nivel objetivo) · just (llega, sin margen) · margin (con margen = objetivo)."""
    off = equating(con)
    out = {}
    for c in SKILLS:
        rs = [dict(r) for r in con.execute(
            "SELECT scale, day, mode, ref FROM attempts WHERE component=? AND part=0 AND scale IS NOT NULL"
            " AND mode != 'discarded' ORDER BY ts DESC LIMIT 3", (c,))]
        if not rs:
            out[c] = {'scale': None, 'cefr': None, 'n': 0, 'last': None, 'stale': False, 'cons': None, 'status': None}
            continue
        w = [3, 2, 1][:len(rs)]
        adj = [r['scale'] + (0 if (r['ref'] or '').endswith(OFFICIAL) else off.get(c, 0)) for r in rs]
        scale = max(0, min(50, round(sum(a * k for a, k in zip(adj, w)) / sum(w))))
        cons = min(scale, min(adj[:2])) if len(adj) >= 2 else scale - ONE_TEST_DOUBT
        last = rs[0]['day']
        cut = level_cut(c, sc)
        cut = target(c, sc) if cut is None else cut
        status = 'below' if scale < cut else ('margin' if cons >= target(c, sc) else 'just')
        out[c] = {'scale': scale, 'cefr': cefr_of(c, scale, sc), 'n': len(rs), 'last': last,
                  'stale': (today - dt.date.fromisoformat(last)).days > STALE_DAYS, 'grey': grey_zone(c, scale, sc),
                  'offset': off.get(c), 'cons': cons, 'status': status}
    return out


def lowest_counts(sc):
    """¿Cuenta la destreza más baja (no la media)? Es lo que hacen, por ejemplo, muchas universidades españolas.
    scoring.json > lowest_skill_counts; por defecto, sí."""
    return sc.get('lowest_skill_counts', True) is not False


def overall(lv, sc):
    """CEFR global según la regla de Aptis (a partir de los 4 niveles de destreza) y el que cuenta para ti:
    el global o el de tu peor destreza (lowest_counts)."""
    order = ['A0', 'A1', 'A2', 'B1', 'B2', 'C1']
    skills = ['reading', 'listening', 'writing', 'speaking']
    if any(lv[s]['cefr'] is None for s in skills):
        return {'cefr': None, 'total': None, 'missing': [s for s in skills if lv[s]['cefr'] is None]}
    nums = [order.index(lv[s]['cefr']) for s in skills]
    lowest = order[min(nums)]
    rule = sc.get('overall_rule', 'mean_round_half_up')
    mean = sum(nums) / 4
    idx = int(mean + 0.5) if rule == 'mean_round_half_up' else int(mean)
    return {'cefr': order[idx], 'lowest': lowest, 'total': sum(lv[s]['scale'] for s in skills), 'mean': mean, 'missing': [],
            'counts': 'lowest' if lowest_counts(sc) else 'mean'}


def target(c, sc):
    """Objetivo con margen de una destreza (scoring.json > targets). Nunca por debajo del corte del nivel objetivo."""
    cut = level_cut(c, sc)
    t = sc.get('targets', {}).get(c)
    if t is None:
        return cut if cut is not None else 40
    return t if cut is None else max(t, cut)


# A igualdad de margen, primero lo que más cuesta subir y más pesa en el examen
PRIORITY = ('writing', 'speaking', 'listening', 'reading', 'core')


def gap(c, lv, sc):
    """Orden de urgencia (menor = más urgente): margen prudente sobre el objetivo, luego margen sobre el corte del nivel.
    Lo usan a la vez el titular («tu peor destreza»), los huecos flexibles y el aviso de Telegram."""
    x = lv.get(c, {})
    if x.get('scale') is None:
        return (-99, -99, PRIORITY.index(c))
    cut = level_cut(c, sc)
    cut = target(c, sc) if cut is None else cut
    return (x['cons'] - target(c, sc), x['scale'] - cut, PRIORITY.index(c))


def weakest(lv, among, sc):
    """La destreza con menos margen sobre su objetivo (sin dato = la más urgente)."""
    return min(among, key=lambda c: gap(c, lv, sc))


def safe(c, lv, sc):
    """A salvo: la lectura prudente (ver levels) ya llega a su objetivo, con un test completo reciente."""
    x = lv.get(c, {})
    return x.get('cons') is not None and not x.get('stale') and x['cons'] >= target(c, sc)


def part_stats(con):
    st = {}
    # los tests completos también cuentan por parte (detail.byPart)
    for r in con.execute(
            "SELECT component, part, raw, max, detail, day FROM attempts WHERE component IN ('core','reading','listening')"
            " AND max>0 AND mode != 'discarded' ORDER BY ts"):
        d = json.loads(r['detail'] or '{}')
        parts = d.get('byPart') or ({str(r['part']): {'raw': r['raw'], 'max': r['max']}} if r['part'] else {})
        for p, v in parts.items():
            k = f"{r['component']}.{p}"
            s = st.setdefault(k, {'n': 0, 'recent': []})
            s['n'] += 1
            s['recent'] = (s['recent'] + [v['raw'] / v['max'] if v['max'] else 0])[-3:]
            s['last'] = r['day']
    for r in con.execute(
            "SELECT component, part, detail, day FROM attempts WHERE component IN ('writing','speaking')"
            " AND mode != 'discarded' ORDER BY ts"):
        d = json.loads(r['detail'] or '{}')
        for p, b in (d.get('bands') or {}).items():
            k = f"{r['component']}.{p}"
            s = st.setdefault(k, {'n': 0, 'recent': []})
            s['n'] += 1
            if b and b.get('max'):
                s['recent'] = (s['recent'] + [b['score'] / b['max']])[-3:]
                s['band'] = {'score': b['score'], 'max': b['max'], 'day': r['day']}   # la última, para pintarla
            s['last'] = r['day']
    for s in st.values():
        s['acc'] = round(sum(s['recent']) / len(s['recent']), 2) if s['recent'] else None
        del s['recent']
    return st


# Peso de cada parte en la nota (ítems × peso de scoring.json, o peso de la banda en writing/speaking)
PART_POINTS = {'core': {1: 25, 2: 25}, 'reading': {1: 5, 2: 6, 3: 7, 4: 7}, 'listening': {1: 13, 2: 4, 3: 4, 4: 4},
               'writing': {2: 5, 3: 7, 4: 9}, 'speaking': {1: 3, 2: 5, 3: 5, 4: 9}}


def weakest_part(component, ps, avoid=(), sc=None):
    """La parte que más puntos le quita: (1 − acierto reciente) × lo que pesa. Sin datos cuenta como 50 %.
    En Writing/Speaking el acierto se mide contra una banda más de la que pide el nivel objetivo, no contra el máximo
    (en P4 el 6 es C2: medido contra él, P4 se lo comía todo). `avoid`: partes que ya tiene ese día (None si no queda ninguna)."""
    need = (sc or {}).get('target_bands', {}).get(component, {})
    mx = (sc or {}).get('rating', {}).get(component, {})

    def lost(p):
        acc = ps.get(f'{component}.{p}', {}).get('acc')
        acc = 0.5 if acc is None else acc
        k = str(p)
        if k in need and k in mx:
            acc = min(1, acc * mx[k] / min(mx[k], need[k] + 1))
        return (1 - acc) * PART_POINTS[component][p]
    left = [p for p in PART_POINTS[component] if p not in avoid]
    return max(left, key=lambda p: (lost(p), p)) if left else None


# ------------------------------------------------------------------ hecho / no hecho
def day_done(con, day):
    """Qué se ha hecho un día: {(component, part, mode)} + nº de tarjetas repasadas."""
    done = set()
    srs = 0
    for r in con.execute("SELECT component, part, mode FROM attempts WHERE day=? AND mode != 'discarded'", (day.isoformat(),)):
        if r['component'] == 'srs':
            srs += 1
        else:
            done.add((r['component'], r['part'], r['mode']))
    return done, srs


def block_done(b, done, srs, mock_done):
    c, p = b['c'], b['p']
    if c == 'srs':
        return srs >= 10
    if c in ('guide', 'ext', 'mockreview'):
        return None   # sin registro: no se marca (ni se pinta como pendiente)
    if c == 'p4':
        return any(d[0] == 'speaking' and d[1] in (4, 0) for d in done)
    if c == 'mock':
        return mock_done
    if p is None:
        return any(d[0] == c and d[1] == 0 for d in done)
    return any(d[0] == c and (d[1] == p or d[1] == 0) for d in done)


SKILLS4 = ['reading', 'listening', 'writing', 'speaking']


def flex_among(b, lv, sc, day):
    """Destrezas entre las que se elige si el bloque es flexible (o reasignable); None si es fijo."""
    if b['c'] in SKILLS4 and b['mode'] == 'practice' and day is not None \
            and day.isoformat() not in SCHEDULE and safe(b['c'], lv, sc) and MAINT.get(b['c']) != day.weekday():
        # ya a salvo y no es su día de mantenimiento: el bloque pasa a las que están por debajo de su objetivo
        return [c for c in SKILLS4 if not safe(c, lv, sc)] or None
    return {'flex': SKILLS4, 'flexprod': ['writing', 'speaking'], 'flexrec': ['reading', 'listening']}.get(b['c'])


def resolve(b, lv, ps, sc, day=None, used=frozenset()):
    """Bloque concreto: los flexibles van a la destreza más urgente y a su parte más floja que no esté ya ese día
    (`used` = {(componente, parte)} del día); si esa destreza no tiene parte libre, a la siguiente."""
    b = dict(b)
    among = flex_among(b, lv, sc, day)
    if among:
        for c in sorted(among, key=lambda c: gap(c, lv, sc)):
            p = weakest_part(c, ps, {q for cc, q in used if cc == c}, sc)
            if p is not None:
                break
        else:
            c = weakest(lv, among, sc)
            p = weakest_part(c, ps, sc=sc)
        b.update(c=c, p=p, t=None, flex=True)
    if b['mode'] == 'practice' and b['p'] and b['c'] in PART_MIN and not b.get('ref'):
        b['min'] = PART_MIN[b['c']][b['p']]
    return b


def resolve_day(blocks, lv, ps, sc, day):
    """Todos los bloques del día resueltos sin repetir parte: primero los fijos, luego los flexibles."""
    fixed = [not flex_among(b, lv, sc, day) for b in blocks]
    used = {('speaking', 4) if b['c'] == 'p4' else (b['c'], b['p']) for b, f in zip(blocks, fixed) if f}
    out = []
    for b, f in zip(blocks, fixed):
        rb = resolve(b, lv, ps, sc, day, frozenset(used))
        if not f:
            used.add((rb['c'], rb['p']))
        out.append(rb)
    return out


def day_blocks(con, day, lv, ps, sc, freeze=False):
    """Los bloques resueltos de un día. El de hoy se congela la primera vez que se pide (kv plan:<fecha>): así los
    huecos flexibles no cambian a mitad de día al ir haciendo cosas, y el aviso de Telegram, Hoy y el Pendiente de
    mañana hablan de lo mismo. Un día pasado que nunca se abrió se resuelve con los datos de ahora."""
    k = f'plan:{day.isoformat()}'
    src = json.dumps(blocks_for(day)[1], sort_keys=True)   # si cambia el calendario de ese día, se vuelve a resolver
    r = con.execute('SELECT v FROM kv WHERE k=?', (k,)).fetchone()
    if r:
        try:
            v = json.loads(r['v'])
            if v.get('src') == src:
                return v['blocks']
        except (ValueError, AttributeError):
            pass
    out = resolve_day(blocks_for(day)[1], lv, ps, sc, day)
    if freeze:
        con.execute('INSERT OR REPLACE INTO kv(k, v) VALUES(?, ?)',
                    (k, json.dumps({'src': src, 'blocks': out}, ensure_ascii=False)))
    return out


PART_NAMES = {
    'core': {1: 'Grammar', 2: 'Vocabulary'},
    'reading': {1: 'Sentence comprehension', 2: 'Text cohesion', 3: 'Opinion matching', 4: 'Long text'},
    'listening': {1: 'Information recognition', 2: 'Information matching', 3: 'Opinion matching', 4: 'Monologues'},
    'writing': {1: 'Word-level', 2: 'Short text', 3: 'Chat responses', 4: 'Emails'},
    'speaking': {1: 'Personal information', 2: 'Describe a photo', 3: 'Compare photos', 4: 'Abstract topic'},
}
CNAME = {'core': 'Core', 'reading': 'Reading', 'listening': 'Listening', 'writing': 'Writing', 'speaking': 'Speaking',
         'srs': 'Repaso', 'guide': 'Guía', 'mock': 'Simulacro', 'p4': 'Speaking', 'ext': 'Guía',
         'mockreview': 'Simulacro'}


def item_view(b):
    c, p = b['c'], b['p']
    title = b.get('t') or (f"{CNAME[c]} · Part {p}" if p else CNAME[c])
    sub = PART_NAMES.get(c, {}).get(p) if p and not b.get('t') and c in PART_NAMES else None
    if c == 'srs':
        href = 'repaso'
    elif c in ('guide', 'ext'):
        href = 'guia' + (f'/{p}' if p else '')
    elif c in ('mock', 'mockreview'):
        href = 'simulacro'
    elif c == 'p4':
        href = 'run/speaking/4?pool=p4'
    else:
        q = [x for x in ('mode=exam' if b['mode'] == 'exam' else '', f"ref={b['ref']}" if b.get('ref') else '') if x]
        href = f"run/{c}" + (f"/{p}" if p else '') + ('?' + '&'.join(q) if q else '')
    kind = 'info' if c in ('guide', 'ext', 'mockreview') else 'task'
    return {'c': 'speaking' if c == 'p4' else ('mock' if c == 'mockreview' else c), 'p': p, 'title': title, 'sub': sub,
            'min': b['min'], 'href': href, 'mode': b['mode'], 'flex': b.get('flex', False), 'kind': kind}


def review_href(con, b, day):
    """Una tarea de hoy ya hecha abre lo que hiciste (la corrección o tus respuestas), no un ejercicio nuevo: el último
    intento del día que la cumple, con el mismo criterio que block_done (la parte suelta antes que el test completo).
    Devuelve (href o None, estado de la corrección si aún no tiene nota: 'error' o en marcha)."""
    c = 'speaking' if b['c'] == 'p4' else b['c']
    parts = (4, 0) if b['c'] == 'p4' else (0,) if b['p'] is None else (b['p'], 0)
    r = con.execute(f"SELECT id, part, job FROM attempts WHERE day=? AND component=? AND mode != 'discarded'"
                    f" AND part IN ({','.join('?' * len(parts))}) ORDER BY part=? DESC, ts DESC LIMIT 1",
                    (day.isoformat(), c, *parts, parts[0])).fetchone()
    def feedback(job, part):
        title = quote(f"{CNAME[c]} · {'Part ' + str(part) if part else 'completo'}")
        return f"run/feedback?job={job}&kind={c}&title={title}"
    if r:
        if c in ('writing', 'speaking'):
            return (feedback(r['job'], r['part']), None) if r['job'] else (None, None)
        return f"run/{c}?attempt={r['id']}", None
    # enviado y aún corrigiéndose (~1 min) o con la corrección fallida: a esa pantalla (espera o «Reintentar»), no a otro
    if c in ('writing', 'speaking'):
        for j in con.execute("SELECT id, status, input FROM jobs WHERE kind=? AND status IN ('queued','waiting','running','error')"
                             " AND ts>=? AND ts<? ORDER BY ts DESC",
                             (c, day.isoformat(), (day + dt.timedelta(days=1)).isoformat())):
            inp = json.loads(j['input'])
            if not inp.get('mock') and (inp.get('part') or 0) in parts:
                return feedback(j['id'], inp.get('part')), j['status']
    return None, None


def mock_status(con):
    """Simulacros: por id, qué componentes están hechos y su nota."""
    ms = {}
    for r in con.execute("SELECT mock, component, scale, cefr, day, ts FROM attempts WHERE mock IS NOT NULL"
                         " AND mode != 'discarded' ORDER BY ts"):
        m = ms.setdefault(r['mock'], {'id': r['mock'], 'started': r['day'], 'done': {}})
        m['done'][r['component']] = {'scale': r['scale'], 'cefr': r['cefr'], 'day': r['day']}
    # writing/speaking enviados y aún corrigiéndose: cuentan como hechos (sin nota todavía); si la corrección falló,
    # se marca con el trabajo para poder reintentarla desde el simulacro (antes se quedaba «corrigiendo…» para siempre)
    for r in con.execute("SELECT id, kind, status, input, ts FROM jobs WHERE status IN ('queued','waiting','running','error')"):
        inp = json.loads(r['input'])
        if inp.get('mock') and inp.get('part') in (0, None):
            m = ms.setdefault(inp['mock'], {'id': inp['mock'], 'started': r['ts'][:10], 'done': {}})
            m['done'].setdefault(r['kind'], {'scale': None, 'cefr': None, 'day': r['ts'][:10], 'pending': True,
                                             'error': r['status'] == 'error', 'job': r['id']})
    return sorted(ms.values(), key=lambda m: m['id'])


DIAS = ['lunes', 'martes', 'miércoles', 'jueves', 'viernes', 'sábado', 'domingo']


# Desde la víspera no se arrastra nada (ni pendientes ni fallos por rehacer): solo lo del día
CALM_FROM = EXAM_DAY - dt.timedelta(days=1)


def pending_items(con, today, lv, ps, sc):
    """Lo que quedó sin hacer en días anteriores. Diagnósticos y tests completos se arrastran hasta que se hacen
    (cualquier día posterior cuenta); la práctica corriente solo un día (la de ayer, tal como se le planteó).
    Un simulacro perdido NO se arrastra: 2 h 45 colgando toda la semana; lo cubre el siguiente."""
    if today >= CALM_FROM:
        return []
    out, seen = [], set()
    d = START_DAY
    while d < today:
        yesterday = d == today - dt.timedelta(days=1)
        for b in (day_blocks(con, d, lv, ps, sc) if yesterday else blocks_for(d)[1]):
            if b['c'] in ('srs', 'guide', 'ext', 'mockreview', 'mock'):
                continue
            big = b['mode'] == 'exam' or b.get('ref')
            if not big and not yesterday:
                continue
            if b.get('ref'):
                ok = con.execute("SELECT 1 FROM attempts WHERE ref=? AND mode != 'discarded' AND part=0 LIMIT 1",
                                 (b['ref'],)).fetchone() is not None
            elif big:
                ok = con.execute("SELECT 1 FROM attempts WHERE component=? AND part=0 AND day>=? AND mode != 'discarded' LIMIT 1",
                                 (b['c'], d.isoformat())).fetchone() is not None
            else:
                comp = 'speaking' if b['c'] == 'p4' else b['c']
                ok = con.execute("SELECT 1 FROM attempts WHERE component=? AND (part=? OR part=0) AND day>=? AND mode != 'discarded' LIMIT 1",
                                 (comp, b['p'] or 0, d.isoformat())).fetchone() is not None
            if ok:
                continue
            v = item_view(b)
            if v['href'] in seen:
                continue
            seen.add(v['href'])
            v['from'] = 'ayer' if d == today - dt.timedelta(days=1) else f"del {DIAS[d.weekday()]} {d.day}"
            v['done'] = False
            out.append(v)
        d += dt.timedelta(days=1)
    return out


SRS_DAY_CAP = 40   # tarjetas al día (8-10 min): lo que no cabe pasa al día siguiente
SRS_NO_NEW_FROM = EXAM_DAY - dt.timedelta(days=2)   # los tres últimos días solo se repasa lo visto (y tus fallos)
SRS_LAST_DUE = EXAM_DAY - dt.timedelta(days=2)      # un repaso que caería después se da por sabido hasta pasado el examen


def srs_today(con, now, n=40):
    """La sesión de repaso de hoy: primero tus propios errores (tarjetas fix), luego repasos vencidos y fallados, luego
    nuevas, con tope diario. Si hay atasco de repasos entran menos nuevas (15 → 5); desde dos días antes ninguna, y el día del
    examen nada. Devuelve (tarjetas, cuántas quedan hoy)."""
    if now.date() >= EXAM_DAY:
        return [], 0
    t = now.isoformat()
    day0 = now.replace(hour=0, minute=0, second=0, microsecond=0).isoformat()
    done_today = con.execute("SELECT COUNT(*) FROM attempts WHERE component='srs' AND ts>=?", (day0,)).fetchone()[0]
    room = max(0, SRS_DAY_CAP - done_today)
    q = 'SELECT card,kind,payload,reps,lapses,due FROM srs WHERE due<=? AND '
    rev = [dict(r) for r in con.execute(
        q + "NOT (reps=0 AND lapses=0 AND source='deck') ORDER BY kind='fix' DESC, lapses>0 DESC, due LIMIT ?", (t, room))]
    new_cap = 0 if now.date() >= SRS_NO_NEW_FROM else 5 if len(rev) > 30 else 15
    new = [dict(r) for r in con.execute(q + "reps=0 AND lapses=0 AND source='deck' ORDER BY due LIMIT ?",
                                        (t, max(0, min(new_cap, room - len(rev)))))]
    cards = rev + new
    return cards[:n], len(cards)


def part_bands(ps, sc, c):
    """Última banda de cada parte de Writing/Speaking frente a la que pide el nivel objetivo: dónde está el punto que falta."""
    out = []
    for p, mx in (sc.get('rating', {}).get(c) or {}).items():
        b = ps.get(f'{c}.{p}', {}).get('band')
        out.append({'p': int(p), 'max': mx, 'need': sc.get('target_bands', {}).get(c, {}).get(p),
                    'score': b['score'] if b else None, 'day': b['day'] if b else None})
    return out


def state(con, index, now):
    sc = scoring()
    today = now.date()
    lv = levels(con, today, sc)
    ps = part_stats(con)
    mocks = mock_status(con)
    title = blocks_for(today)[0]
    blocks = day_blocks(con, today, lv, ps, sc, freeze=True)
    done, srs = day_done(con, today)
    mock_today = any(m['started'] == today.isoformat() and len(m['done']) >= 5 for m in mocks)
    srs_due = srs_today(con, now)[1]
    items = []
    for rb in blocks:
        v = item_view(rb)
        v['done'] = block_done(rb, done, srs, mock_today)
        if rb['c'] == 'srs' and not v['done'] and srs_due == 0:
            v['done'] = True
        if v['done'] is not None and v['kind'] == 'task' and rb['c'] not in ('srs', 'mock'):
            v['review'], grading = review_href(con, rb, today)
            if grading:
                v['sub'] = 'la corrección falló' if grading == 'error' else 'corrigiendo…'
        items.append(v)

    road = []
    d = START_DAY
    while d <= EXAM_DAY:
        dd, ss = day_done(con, d)
        bl = day_blocks(con, d, lv, ps, sc) if d <= today else blocks_for(d)[1]
        if d == EXAM_DAY:
            status = 'exam'
        else:
            res = [block_done(b, dd, ss, any(m['started'] == d.isoformat() and len(m['done']) >= 5 for m in mocks)) for b in bl]
            res = [x for x in res if x is not None]
            status = 'done' if res and all(res) else ('part' if (dd or ss) else 'none')
        road.append({'date': d.isoformat(), 'status': status, 'mock': any(b['c'] == 'mock' for b in bl),
                     'today': d == today, 'past': d < today})
        d += dt.timedelta(days=1)

    streak = 0
    d = today
    while d >= START_DAY:
        dd, ss = day_done(con, d)
        if dd or ss:
            streak += 1
        elif d != today and blocks_for(d)[1]:   # un día sin nada planeado (descanso) no corta la racha
            break
        d -= dt.timedelta(days=1)
    pending = pending_items(con, today, lv, ps, sc)
    # fallos por corregir: ejercicios de los últimos 7 días con fallos que aún no has rehecho (hasta la víspera)
    fixes = []
    for r in con.execute(
            "SELECT id, day, component, part, ref, detail FROM attempts WHERE component IN ('core','reading','listening')"
            " AND mode != 'discarded' AND julianday(day) >= julianday(?) - 7 ORDER BY ts DESC", (today.isoformat(),)):
        if today >= CALM_FROM:
            break
        d = json.loads(r['detail'] or '{}')
        n = len(d.get('wrong') or [])
        kv = con.execute('SELECT v FROM kv WHERE k=?', (f"redone:{r['id']}",)).fetchone()
        if kv:
            left = json.loads(kv['v']).get('wrong') if kv['v'].startswith('{') else []
            n = len(left or [])
        if n and d.get('answers'):
            fixes.append({'id': r['id'], 'c': r['component'], 'n': n, 'day': r['day'],
                          'title': f"{CNAME[r['component']]}{' · Part ' + str(r['part']) if r['part'] else ''}"
                                   f"{' (oficial)' if (r['ref'] or '').endswith('oficial') else ''}",
                          'href': f"run/{r['component']}?attempt={r['id']}&redo=1"})
    known = [c for c in SKILLS4 if lv[c]['scale'] is not None]
    worst = None
    if known:
        # el mismo criterio que los huecos flexibles y el aviso de Telegram (gap)
        w = weakest(lv, known, sc)
        worst = {'c': w, 'scale': lv[w]['scale'], 'cefr': lv[w]['cefr'], 'to_target': level_cut(w, sc) - lv[w]['scale'], 'level': target_level(sc),
                 'status': lv[w]['status'], 'target': target(w, sc), 'complete': len(known) == 4,
                 'bands': part_bands(ps, sc, w) if w in ('writing', 'speaking') else None}
    exam_at = dt.datetime.combine(EXAM_DAY, dt.time.fromisoformat(config.EXAM_TIME), config.TZ)
    return {
        'now': now.isoformat(), 'today': {'date': today.isoformat(), 'title': title, 'items': items},
        'exam': {'date': EXAM_DAY.isoformat(), 'start': START_DAY.isoformat(), 'at': exam_at.isoformat(),
                 'time': config.EXAM_TIME, 'level': target_level(sc), 'lowest_counts': lowest_counts(sc)},
        'pending': pending, 'fixes': fixes[:5], 'levels': lv, 'overall': overall(lv, sc), 'worst': worst, 'cuts': sc.get('cuts', {}),
        'targets': sc.get('targets', {}), 'parts': ps,
        'road': road, 'srs_due': srs_due, 'streak': streak, 'mocks': mocks[-5:],
    }


def next_ref(con, index, component, part, mock=False, sc=None, day=None):
    """Siguiente set: el menos usado (en esa parte, si se da) y, a igualdad, el primero. Los sets de
    scoring.json > mock_pool se guardan para los simulacros: la práctica no los toca y el simulacro solo usa esos.
    Pasado el último simulacro, los que sobraron quedan libres para practicar (material sin estrenar). El set del
    diagnóstico (scoring.json > diag_pool) tampoco sale en la práctica hasta que el diagnóstico de ese componente
    está hecho."""
    sc = sc or scoring()
    day = day or dt.date.today()
    sets = [s['id'] for s in index.get('components', {}).get(component, []) if not s['id'].endswith(OFFICIAL)]
    pool = set(sc.get('mock_pool', {}).get(component, []))
    if pool and (mock or (MOCK_DAYS and day.isoformat() <= MOCK_DAYS[-1])):
        chosen = [s for s in sets if (s in pool) == bool(mock)]
        sets = chosen or sets
    diag = sc.get('diag_pool', {}).get(component)
    if diag in sets and not mock and len(sets) > 1 and not con.execute(
            "SELECT 1 FROM attempts WHERE ref=? AND part=0 AND mode != 'discarded' LIMIT 1", (diag,)).fetchone():
        sets.remove(diag)
    if not sets:
        return {'ref': None}
    use = {s: (0, '') for s in sets}
    q = 'SELECT ref, part, ts FROM attempts WHERE component=?'
    comp = 'speaking' if component == 'p4' else component
    for r in con.execute(q, (comp,)):
        ref = r['ref'] or ''
        base = ref.rsplit('-p', 1)[0] if '-p' in ref and not ref.startswith('p4-') else ref
        if base in use and (part is None or str(r['part']) in (str(part), '0')):
            n, last = use[base]
            use[base] = (n + 1, max(last, r['ts']))
    ref = min(sets, key=lambda s: (use[s][0], use[s][1], sets.index(s)))
    return {'ref': ref, 'uses': use[ref][0]}


# ------------------------------------------------------------------ tus errores más repetidos
TAG_ES = {'spelling': 'Ortografía y erratas', 'verb_form': 'Tiempos y formas del verbo',
          'verb_pattern': 'to + infinitivo / -ing', 'preposition': 'Preposiciones', 'article': 'Artículos',
          'punctuation': 'Puntos, comas y conectores', 'register': 'Registro formal', 'word_choice': 'Palabra justa',
          'structure': 'Frases que se desordenan', 'task': 'Contestar a todo lo que piden', 'other': 'Otros'}


def mistakes(con, component=None, days=21, top=5):
    """Tus errores más repetidos en las correcciones de Writing/Speaking de las últimas semanas: tipo, cuántas veces y
    tus ejemplos más recientes. Es la lista con la que repasar un texto antes de entregarlo (y la víspera).
    El tipo lo pone el corrector (grader.ERROR_TAGS); las correcciones anteriores a eso, kv tags:<job>."""
    since = (dt.date.today() - dt.timedelta(days=days)).isoformat()
    sql = "SELECT id, kind, result, ts FROM jobs WHERE status='done' AND ts >= ?"
    args = [since]
    if component:
        sql += ' AND kind=?'
        args.append(component)
    agg, untagged = {}, 0
    for r in con.execute(sql + ' ORDER BY ts DESC', args):
        res = json.loads(r['result'] or '{}')
        if res.get('_silent'):
            continue
        kv = con.execute('SELECT v FROM kv WHERE k=?', (f"tags:{r['id']}",)).fetchone()
        back = json.loads(kv['v']) if kv else {}
        for p in res.get('parts', []):
            if r['kind'] == 'writing' and p.get('part') == 1:
                continue   # en Writing 1 no puntúan ortografía ni mayúsculas
            for i, c in enumerate(p.get('corrections') or []):
                t = c.get('tag') or back.get(f"{p.get('part')}:{i}")
                if not t:
                    untagged += 1
                    continue
                if t == 'other':
                    continue
                a = agg.setdefault(t, {'tag': t, 'label': TAG_ES.get(t, t), 'n': 0, 'examples': []})
                a['n'] += 1
                if len(a['examples']) < 3:
                    a['examples'].append({'original': c.get('original'), 'corrected': c.get('corrected'),
                                          'why_es': c.get('why_es'), 'kind': r['kind'], 'part': p.get('part'),
                                          'day': r['ts'][:10]})
    out = sorted(agg.values(), key=lambda a: -a['n'])
    return {'top': out[:top], 'n': sum(a['n'] for a in out), 'untagged': untagged}
