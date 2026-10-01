#!/usr/bin/env python3
"""Valida el contenido de content/ y lo publica en www/data/ (+ audios con Kokoro y mazo de repaso).

  build.py            valida, genera audios que falten, publica, siembra el mazo
  build.py --check    solo valida (no escribe nada)
  build.py --no-tts   publica sin generar audios nuevos

Formato de cada componente: ver content/README.md. Las respuestas se comprueban por estructura
(índices dentro de rango, 3 opciones, banco de 10 palabras, sin opciones repetidas…); la corrección
lingüística de las claves se revisó al redactarlas.
"""
import datetime as dt
import json
import re
import sqlite3
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'server'))
import config  # noqa: E402

CONTENT = ROOT / 'content'
WWW = ROOT / 'www'
DATA = WWW / 'data'
PY = config.PYTHON
ERRORS = []


def err(where, msg):
    ERRORS.append(f'{where}: {msg}')


def need(cond, where, msg):
    if not cond:
        err(where, msg)
    return cond


def words(t):
    return len([w for w in str(t).split() if any(c.isalnum() for c in w)])


def mcq(it, where, n=3):
    need(isinstance(it.get('options'), list) and len(it['options']) == n, where, f'necesita {n} opciones')
    opts = it.get('options') or []
    need(len(set(map(str.strip, map(str, opts)))) == len(opts), where, 'opciones repetidas')
    need(isinstance(it.get('answer'), int) and 0 <= it['answer'] < len(opts), where, 'answer fuera de rango')
    need(bool(it.get('explain')), where, 'falta explain')


def lines_ok(lines, where):
    need(isinstance(lines, list) and lines and all(isinstance(l, dict) and l.get('t') and l.get('v') for l in lines),
         where, 'lines debe ser [{v, t}]')


# ------------------------------------------------------------------ validadores por componente
def v_core(d, w):
    g = d.get('grammar', [])
    need(len(g) == 25, w, f'grammar tiene {len(g)} ítems (25)')
    for i, it in enumerate(g):
        mcq(it, f'{w} grammar[{i}]')
        need('___' in it.get('stem', ''), f'{w} grammar[{i}]', 'el stem necesita ___')
    v = d.get('vocab', [])
    need(len(v) == 5, w, f'vocab tiene {len(v)} tareas (5)')
    for i, t in enumerate(v):
        ww = f'{w} vocab[{i}]'
        bank = t.get('bank', [])
        need(len(bank) == 10 and len(set(bank)) == 10, ww, 'banco de 10 palabras distintas')
        need(len(t.get('items', [])) == 5, ww, '5 ítems')
        need(bool(t.get('instr')), ww, 'falta instr')
        ans = [it.get('answer') for it in t.get('items', [])]
        need(len(set(ans)) == len(ans), ww, 'respuestas repetidas dentro de la tarea')
        for j, it in enumerate(t.get('items', [])):
            need(it.get('answer') in bank, f'{ww}.items[{j}]', f"answer {it.get('answer')!r} no está en el banco")
            need(bool(it.get('prompt')), f'{ww}.items[{j}]', 'falta prompt')


def v_reading(d, w):
    p1 = d.get('p1', {})
    gaps = p1.get('gaps', [])
    need(len(gaps) == 5, w, 'p1: 5 huecos')
    for i, g in enumerate(gaps):
        mcq(g, f'{w} p1.gaps[{i}]')
        need('{%d}' % i in p1.get('text', ''), w, f'p1: falta {{{i}}} en el texto')
    p2 = d.get('p2', [])
    need(len(p2) == 2, w, 'p2: 2 tareas de ordenar')
    for i, t in enumerate(p2):
        need(bool(t.get('first')) and len(t.get('sentences', [])) in (5, 6), f'{w} p2[{i}]', 'first + 5/6 frases')
    p3 = d.get('p3', {})
    need(len(p3.get('people', [])) == 4, w, 'p3: 4 personas')
    need(len(p3.get('items', [])) == 7, w, 'p3: 7 afirmaciones')
    for i, it in enumerate(p3.get('items', [])):
        need(isinstance(it.get('answer'), int) and 0 <= it['answer'] < 4, f'{w} p3.items[{i}]', 'answer 0-3')
    used = {it.get('answer') for it in p3.get('items', [])}
    need(len(used) == 4, w, 'p3: cada persona debería ser respuesta al menos una vez')
    p4 = d.get('p4', {})
    need(len(p4.get('paragraphs', [])) == 7 and len(p4.get('headings', [])) == 8, w, 'p4: 7 párrafos y 8 títulos')
    a = p4.get('answers', [])
    need(len(a) == 7 and len(set(a)) == 7 and all(isinstance(x, int) and 0 <= x < 8 for x in a), w, 'p4: 7 respuestas distintas 0-7')
    tw = sum(words(p) for p in p4.get('paragraphs', []))
    need(550 <= tw <= 950, w, f'p4: {tw} palabras (≈750)')


def v_listening(d, w):
    p1 = d.get('p1', [])
    need(len(p1) == 13, w, f'p1: {len(p1)} ítems (13)')
    for i, t in enumerate(p1):
        mcq(t, f'{w} p1[{i}]')
        need(bool(t.get('question')), f'{w} p1[{i}]', 'falta question')
        lines_ok(t.get('lines'), f'{w} p1[{i}]')
    p2 = d.get('p2', {})
    need(len(p2.get('options', [])) == 6, w, 'p2: 6 opciones')
    sp = p2.get('speakers', [])
    need(len(sp) == 4, w, 'p2: 4 hablantes')
    need(len({s.get('answer') for s in sp}) == 4, w, 'p2: respuestas distintas')
    for i, s in enumerate(sp):
        need(isinstance(s.get('answer'), int) and 0 <= s['answer'] < 6, f'{w} p2.speakers[{i}]', 'answer 0-5')
        lines_ok(s.get('lines'), f'{w} p2.speakers[{i}]')
    p3 = d.get('p3', {})
    lines_ok(p3.get('lines'), f'{w} p3')
    need(len(p3.get('items', [])) == 4, w, 'p3: 4 afirmaciones')
    for i, it in enumerate(p3.get('items', [])):
        need(it.get('answer') in (0, 1, 2), f'{w} p3.items[{i}]', 'answer 0=man 1=woman 2=both')
    p4 = d.get('p4', [])
    need(len(p4) == 2, w, 'p4: 2 monólogos')
    for i, t in enumerate(p4):
        lines_ok(t.get('lines'), f'{w} p4[{i}]')
        need(len(t.get('items', [])) == 2, f'{w} p4[{i}]', '2 preguntas')
        for j, it in enumerate(t.get('items', [])):
            mcq(it, f'{w} p4[{i}].items[{j}]')
    if d.get('official_audio'):  # audio oficial: cada ruta dada tiene que existir (no hay TTS que la cree)
        for where, x in [(f'p1[{i}]', t) for i, t in enumerate(p1)] + [('p2', p2), ('p3', p3)] + \
                        [(f'p4[{i}]', t) for i, t in enumerate(p4)]:
            if need(isinstance(x.get('audio'), str), f'{w} {where}', 'official_audio: falta audio'):
                need((WWW / x['audio']).is_file(), f'{w} {where}', f"no existe {x['audio']}")


def v_writing(d, w):
    need(len(d.get('p1', {}).get('questions', [])) == 5, w, 'p1: 5 preguntas')
    need(bool(d.get('p2', {}).get('question')), w, 'p2: falta question')
    need(len(d.get('p3', {}).get('messages', [])) == 3, w, 'p3: 3 mensajes')
    p4 = d.get('p4', {})
    need(all(p4.get(k) for k in ('from', 'message', 'informal', 'formal')), w, 'p4: from/message/informal/formal')


def v_speaking(d, w):
    need(len(d.get('p1', {}).get('questions', [])) == 3, w, 'p1: 3 preguntas')
    for p in ('p2', 'p3', 'p4'):
        need(len(d.get(p, {}).get('questions', [])) == 3, w, f'{p}: 3 preguntas')
    for p, ph in (('p2', [d.get('p2', {}).get('photo')]), ('p3', d.get('p3', {}).get('photos') or [None, None]),
                  ('p4', [d.get('p4', {}).get('photo')])):
        for k, x in enumerate(ph):
            if need(isinstance(x, dict) and x.get('src') and x.get('desc'), w, f'{p}: foto {k} con src y desc'):
                need((WWW / x['src']).exists(), w, f"{p}: no existe {x['src']}")
    need(len(d.get('p3', {}).get('photos') or []) == 2, w, 'p3: 2 fotos')


def v_p4(d, w):
    q = d.get('p4', {}).get('questions', [])
    need(len(q) == 3 and all(isinstance(x, str) and x for x in q), w, 'p4: 3 preguntas')
    need(isinstance(d.get('plan'), list) and len(d['plan']) == 3, w, 'plan: 3 columnas')
    need(isinstance(d.get('model'), str) and 180 <= words(d['model']) <= 320, w, 'model: 180-320 palabras')


VALIDATORS = {'core': v_core, 'reading': v_reading, 'listening': v_listening, 'writing': v_writing, 'speaking': v_speaking, 'speaking-p4': v_p4}


# ------------------------------------------------------------------ audio
def tts_jobs(comp, d):
    """Añade rutas de audio y transcripciones al set; devuelve los trabajos de TTS."""
    jobs = []
    sid = d['id']
    names = {}

    def label(v):
        return names.setdefault(v, v)

    def script(lines):
        if len({l['v'] for l in lines}) == 1:
            return ' '.join(l['t'] for l in lines)
        return '\n'.join(f"{l.get('name') or label(l['v'])}: {l['t']}" for l in lines)

    if comp == 'listening' and d.get('official_audio'):
        # Set con audio OFICIAL (test de práctica del British Council): las rutas `audio` y los `script` vienen
        # dados en el propio set (mp3 copiados a www/audio/<id>/). No se genera TTS ni se tocan esas rutas;
        # `lines` es solo un marcador para el validador y strip_lines lo quita al publicar.
        return jobs
    if comp == 'listening':
        for i, t in enumerate(d['p1']):
            t['audio'] = f'audio/{sid}/p1-{i + 1:02d}.mp3'
            t['script'] = script(t['lines'])
            jobs.append({'out': t['audio'], 'lines': t['lines']})
        p2 = d['p2']
        p2['audio'] = f'audio/{sid}/p2.mp3'
        all_lines = []
        for k, s in enumerate(p2['speakers']):
            s['script'] = ' '.join(l['t'] for l in s['lines'])
            all_lines += [{'v': 'EX', 't': f'Speaker {k + 1}.', 'pause': 0.6}] + [dict(l, pause=0.45) for l in s['lines']]
            all_lines[-1]['pause'] = 1.4
        jobs.append({'out': p2['audio'], 'lines': all_lines})
        p2['script'] = '\n\n'.join(f"{s['name']}: {s['script']}" for s in p2['speakers'])
        p3 = d['p3']
        p3['audio'] = f'audio/{sid}/p3.mp3'
        p3['script'] = script(p3['lines'])
        jobs.append({'out': p3['audio'], 'lines': p3['lines'], 'gap': 0.35})
        for i, t in enumerate(d['p4']):
            t['audio'] = f'audio/{sid}/p4-{i + 1}.mp3'
            t['script'] = script(t['lines'])
            jobs.append({'out': t['audio'], 'lines': t['lines']})
    elif comp == 'speaking-p4':
        P = d['p4']
        P['audio'] = f'audio/{sid}/p4.mp3'
        jobs.append({'out': P['audio'], 'lines': [{'v': 'EX', 't': q, 'pause': 0.8} for q in P['questions']]})
    elif comp == 'speaking':
        for p in ('p1', 'p2', 'p3'):
            P = d[p]
            P['audio'] = []
            for i, q in enumerate(P['questions']):
                out = f'audio/{sid}/{p}-q{i + 1}.mp3'
                P['audio'].append(out)
                jobs.append({'out': out, 'lines': [{'v': 'EX', 't': q}]})
        P = d['p4']
        P['audio'] = f'audio/{sid}/p4.mp3'
        jobs.append({'out': P['audio'], 'lines': [{'v': 'EX', 't': q, 'pause': 0.8} for q in P['questions']]})
    return jobs


def strip_lines(comp, d):
    """Las líneas con voces solo sirven para el TTS; el cliente usa `script`."""
    if comp == 'listening':
        for t in d['p1'] + d['p4']:
            t.pop('lines', None)
        for s in d['p2']['speakers']:
            s.pop('lines', None)
        d['p3'].pop('lines', None)


# ------------------------------------------------------------------ mazo de repaso
def seed_srs(cards):
    """Mete en la BD las tarjetas nuevas del mazo, escalonadas (N nuevas al día desde el inicio del plan, hasta tres
    días antes del examen) para no ahogar el repaso. Si la BD no existe, la crea con el esquema del servidor."""
    from app import init_db   # noqa: E402 — el esquema vive en el servidor
    init_db()
    con = sqlite3.connect(config.DB_PATH)
    have = {r[0] for r in con.execute('SELECT card FROM srs')}
    new = [c for c in cards if c['card'] not in have]
    per_day = 15
    start = max(dt.datetime.now(config.TZ).date(), config.START_DAY)
    last = max(start, config.EXAM_DAY - dt.timedelta(days=3))
    pending = con.execute("SELECT COUNT(*) FROM srs WHERE source='deck' AND reps=0").fetchone()[0]
    for i, c in enumerate(new):
        day = start + dt.timedelta(days=(pending + i) // per_day)
        day = min(day, last)
        due = dt.datetime.combine(day, dt.time(4, 0), config.TZ).isoformat()
        con.execute('INSERT OR IGNORE INTO srs(card,kind,payload,ef,ivl,reps,lapses,due,last,added,source)'
                    ' VALUES(?,?,?,?,?,?,?,?,?,?,?)',
                    (c['card'], c.get('kind', 'term'), json.dumps(c['payload'], ensure_ascii=False), 2.5, 0, 0, 0,
                     due, None, dt.datetime.now().isoformat(), 'deck'))
    con.commit()
    return len(new)


def main():
    check = '--check' in sys.argv
    no_tts = '--no-tts' in sys.argv
    index = {'components': {}, 'built': dt.datetime.now().isoformat(timespec='seconds')}
    sets = {}
    for comp in VALIDATORS:
        # photos-*.json = atribuciones de las fotos del Speaking, no son sets
        files = sorted(f for f in (CONTENT / comp).glob('*.json') if not f.name.startswith('photos'))
        for f in files:
            try:
                d = json.loads(f.read_text())
            except ValueError as e:
                err(str(f.relative_to(ROOT)), f'JSON inválido: {e}')
                continue
            d.setdefault('id', f.stem)
            need(d['id'] == f.stem, f.name, 'id distinto del nombre del fichero')
            VALIDATORS[comp](d, f'{comp}/{f.name}')
            sets.setdefault(comp, []).append(d)
    decks = []
    for f in sorted((CONTENT / 'srs').glob('*.json')):
        try:
            decks.append([c for c in json.loads(f.read_text())
                          if need(c.get('card') and c.get('payload', {}).get('term') and c['payload'].get('prompt'),
                                  f.name, f'tarjeta mal formada: {c}')])
        except ValueError as e:
            err(f.name, f'JSON inválido: {e}')
    # intercalado proporcional: cada día entra un poco de cada mazo (frases, colocaciones, conectores, trampas)
    deck = [c for _, _, c in sorted((i / len(d), k, c) for k, d in enumerate(decks) for i, c in enumerate(d))]
    ids = [c['card'] for c in deck]
    need(len(ids) == len(set(ids)), 'srs', 'ids de tarjeta repetidos')

    for e in ERRORS:
        print('✗', e)
    counts = {c: len(v) for c, v in sets.items()}
    print('sets:', counts, '· tarjetas:', len(deck), '· errores:', len(ERRORS))
    if check:
        sys.exit(1 if ERRORS else 0)
    bad = {e.split(':')[0].split(' ')[0] for e in ERRORS}

    jobs = []
    for comp, lst in sets.items():
        out = DATA / ('speaking' if comp == 'speaking-p4' else comp)
        out.mkdir(parents=True, exist_ok=True)
        ok = []
        for d in lst:
            if f'{comp}/{d["id"]}.json' in bad:
                print(f'  · {comp}/{d["id"]} NO se publica (errores)')
                continue
            jobs += tts_jobs(comp, d)
            strip_lines(comp, d)
            (out / f"{d['id']}.json").write_text(json.dumps(d, ensure_ascii=False, indent=1))
            ok.append({'id': d['id'], 'title': d.get('title', d['id'])})
        index['components']['p4' if comp == 'speaking-p4' else comp] = ok
    intros = {
        1: 'Part One. In this part, I am going to ask you three short questions about yourself and your interests. '
           'You will have thirty seconds to reply to each question. Begin speaking when you hear this sound.',
        2: "Part Two. In this part, I'm going to ask you to describe a picture. Then I will ask you two questions about it. "
           'You will have forty-five seconds for each response. Begin speaking when you hear this sound.',
        3: "Part Three. In this part, I'm going to ask you to compare two pictures, and I will then ask you two questions "
           'about them. You will have forty-five seconds for each response. Begin speaking when you hear this sound.',
        4: "Part Four. In this part, I'm going to show you a picture and ask you three questions. You will have one minute "
           'to think about your answers before you start speaking. You will have two minutes to answer all three '
           'questions. Begin speaking when you hear this sound.',
    }
    jobs += [{'out': f'audio/speaking/intro-p{k}.mp3', 'lines': [{'v': 'EX', 't': t}]} for k, t in intros.items()]
    if jobs and not no_tts:
        config.STATE.mkdir(parents=True, exist_ok=True)
        tmp = config.STATE / 'tts-jobs.json'
        tmp.write_text(json.dumps(jobs, ensure_ascii=False))
        subprocess.run(['nice', '-n', '10', PY, str(ROOT / 'build' / 'tts.py'), str(tmp)], check=True)
    guide = CONTENT / 'guide.json'
    if guide.exists():
        (DATA / 'guide.json').write_text(guide.read_text())
    (DATA / 'index.json').write_text(json.dumps(index, ensure_ascii=False, indent=1))
    n = seed_srs(deck)
    print(f'publicado · {n} tarjetas nuevas en el mazo')


if __name__ == '__main__':
    main()
