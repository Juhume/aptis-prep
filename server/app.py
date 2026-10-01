#!/usr/bin/env python3
"""Aptis Prep: servidor de la plataforma de preparación del APTIS ESOL (la web de `www/` y la API).

Escucha en APTIS_HOST:APTIS_PORT (127.0.0.1:8933 por defecto; ver config.py y .env.example). Para usarlo desde
el móvil, publícalo detrás de un proxy con HTTPS (el micrófono del navegador lo exige): ver README > Deploy.

  GET  /api/state                 plan de hoy, niveles estimados, cuenta atrás
  GET  /api/next?c=&p=            siguiente ejercicio sin hacer de un componente/parte
  POST /api/attempts              guarda un intento corregido en el cliente (core/reading/listening)
  GET  /api/attempts?c=&limit=    historial
  POST /api/writing               corrige un writing con Claude (devuelve job)
  POST /api/speaking/upload       sube una respuesta grabada (cuerpo = audio; meta en la query)
  POST /api/speaking/finish       cierra una sesión de speaking y la manda corregir (job)
  GET  /api/speaking/session?id=  estado de transcripción de una sesión
  GET  /api/jobs/<id>             estado/resultado de una corrección
  GET  /api/rec/<id>              audio grabado (para escucharse)
  GET  /api/srs/due?n=            tarjetas de repaso que tocan hoy
  POST /api/srs/review            resultado de una tarjeta
  POST /api/srs/add               añade tarjetas (fallos de core/reading → repaso automático)

Todo lo diario sale de lo que se hace en la plataforma: no hay registros manuales.
"""
import json, os, re, sqlite3, subprocess, sys, threading, time, uuid
import datetime as dt
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse, parse_qs

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'server'))
import config               # noqa: E402
import plan as planmod      # noqa: E402
import grader               # noqa: E402

WWW = ROOT / 'www'
STATE = config.STATE
REC = STATE / 'recordings'
DB_PATH = config.DB_PATH
TZ = config.TZ
MAX_UPLOAD = 25 * 1024 * 1024
STATE.mkdir(parents=True, exist_ok=True)
REC.mkdir(exist_ok=True)
DB_PATH.parent.mkdir(parents=True, exist_ok=True)
MIME = {'.html': 'text/html; charset=utf-8', '.js': 'text/javascript; charset=utf-8',
        '.mjs': 'text/javascript; charset=utf-8', '.css': 'text/css; charset=utf-8',
        '.json': 'application/json; charset=utf-8', '.webmanifest': 'application/manifest+json',
        '.svg': 'image/svg+xml', '.png': 'image/png', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg',
        '.webp': 'image/webp', '.mp3': 'audio/mpeg', '.m4a': 'audio/mp4', '.ico': 'image/x-icon',
        '.txt': 'text/plain; charset=utf-8'}

SCHEMA = """
CREATE TABLE IF NOT EXISTS attempts(
  id INTEGER PRIMARY KEY, ts TEXT, day TEXT, mode TEXT, component TEXT, part INTEGER, ref TEXT,
  raw REAL, max REAL, scale REAL, cefr TEXT, duration_s INTEGER, detail TEXT, mock TEXT, job TEXT);
CREATE INDEX IF NOT EXISTS attempts_c ON attempts(component, part, ts);
CREATE TABLE IF NOT EXISTS jobs(
  id TEXT PRIMARY KEY, ts TEXT, kind TEXT, status TEXT, input TEXT, result TEXT, error TEXT,
  attempt INTEGER, finished TEXT);
CREATE TABLE IF NOT EXISTS recordings(
  id TEXT PRIMARY KEY, ts TEXT, session TEXT, ref TEXT, part INTEGER, q INTEGER, path TEXT, mime TEXT,
  limit_s REAL, status TEXT, transcript TEXT, metrics TEXT);
CREATE INDEX IF NOT EXISTS rec_session ON recordings(session);
CREATE TABLE IF NOT EXISTS srs(
  card TEXT PRIMARY KEY, kind TEXT, payload TEXT, ef REAL, ivl REAL, reps INTEGER, lapses INTEGER,
  due TEXT, last TEXT, added TEXT, source TEXT);
CREATE TABLE IF NOT EXISTS kv(k TEXT PRIMARY KEY, v TEXT);
CREATE TABLE IF NOT EXISTS explain(k TEXT PRIMARY KEY, ts TEXT, result TEXT);
"""


def db():
    con = sqlite3.connect(DB_PATH, timeout=30)
    con.row_factory = sqlite3.Row
    con.execute('PRAGMA journal_mode=WAL')
    con.execute('PRAGMA busy_timeout=30000')
    return con


def init_db():
    with db() as con:
        con.executescript(SCHEMA)


init_db()


def now():
    return dt.datetime.now(TZ)


def today():
    return now().date().isoformat()


def load_index():
    """Índice de contenido que genera build/build.py (refs por componente/parte)."""
    p = WWW / 'data' / 'index.json'
    try:
        return json.loads(p.read_text())
    except (OSError, ValueError):
        return {'components': {}}


def rows(con, sql, *args):
    return [dict(r) for r in con.execute(sql, args)]


# ---------------------------------------------------------------- trabajos en segundo plano
JOB_EVENT = threading.Event()
TRANSCRIBER = {'proc': None}
TLOCK = threading.Lock()
RESETS = {}   # grabaciones devueltas a la cola tras morir el transcriptor (p. ej. por falta de RAM)


def kick_transcriber():
    """Lanza server/transcribe.py si no está corriendo: vacía la cola y sale (libera la RAM del modelo)."""
    with TLOCK:
        p = TRANSCRIBER['proc']
        if p is not None and p.poll() is None:
            return
        TRANSCRIBER['proc'] = subprocess.Popen(
            [config.PYTHON, str(ROOT / 'server' / 'transcribe.py')],
            stdout=open(STATE / 'transcribe.log', 'a'), stderr=subprocess.STDOUT)


def next_runnable_job():
    """El trabajo más antiguo que se puede corregir ya. Un speaking espera a sus transcripciones
    sin bloquear a los writings que lleguen detrás."""
    with db() as con:
        jobs = rows(con, "SELECT * FROM jobs WHERE status IN ('queued','waiting') ORDER BY ts")
        for job in jobs:
            inp = json.loads(job['input'])
            if job['kind'] == 'speaking':
                recs = rows(con, 'SELECT * FROM recordings WHERE session=? ORDER BY part, q', inp['session'])
                alive = TRANSCRIBER['proc'] is not None and TRANSCRIBER['proc'].poll() is None
                if not alive:
                    for r in recs:
                        if r['status'] == 'running':
                            n = RESETS[r['id']] = RESETS.get(r['id'], 0) + 1
                            con.execute('UPDATE recordings SET status=? WHERE id=?',
                                        ('queued' if n <= 3 else 'error', r['id']))
                            r['status'] = 'queued' if n <= 3 else 'error'
                if any(r['status'] in ('queued', 'running') for r in recs):
                    if job['status'] != 'waiting':
                        con.execute("UPDATE jobs SET status='waiting' WHERE id=?", (job['id'],))
                    kick_transcriber()
                    continue
                inp['recordings'] = recs
            prev = [json.loads(r['result']).get('priorities_es') or [] for r in con.execute(
                "SELECT result FROM jobs WHERE kind=? AND status='done' AND result IS NOT NULL ORDER BY finished DESC LIMIT 2",
                (job['kind'],))]
            inp['prev_priorities'] = [x for lst in prev for x in lst][:4]
            con.execute("UPDATE jobs SET status='running' WHERE id=?", (job['id'],))
            return job, inp
    return None, None


def job_worker():
    """Corrige writings y sesiones de speaking de una en una (claude -p)."""
    while True:
        try:
            JOB_EVENT.wait(timeout=5)
            JOB_EVENT.clear()
            while True:
                job, inp = next_runnable_job()
                if not job:
                    break
                run_job(job, inp)
        except Exception as e:  # noqa: BLE001 — el hilo no puede morir: se registra y sigue
            print(f'job_worker: {type(e).__name__}: {e}', flush=True)
            time.sleep(5)


def thin_writing(inp):
    """Writing completo con menos de la mitad de las palabras mínimas de las partes 2-4 (270): no mide tu nivel
    (un examen enviado a medias por el reloj hundía la destreza más débil)."""
    if inp.get('part') or sorted(inp.get('parts') or [1, 2, 3, 4]) != [1, 2, 3, 4]:
        return False
    r = inp.get('responses') or {}
    p4 = r.get('p4') or {}
    words = grader.wc(r.get('p2')) + sum(grader.wc(x) for x in r.get('p3') or []) \
        + grader.wc(p4.get('informal')) + grader.wc(p4.get('formal'))
    return words < 135


def run_job(job, inp):
    try:
        result = grader.grade_writing(inp) if job['kind'] == 'writing' else grader.grade_speaking(inp)
        thin = job['kind'] == 'writing' and thin_writing(inp)
        if thin:
            result['_thin'] = True
        with db() as con:
            attempt_id = save_attempt(con, {
                # sin una palabra (micro) o un Writing casi vacío no es un resultado: se guarda descartado, no cuenta
                'mode': 'discarded' if result.get('_silent') or thin else inp.get('mode', 'practice'),
                'component': job['kind'], 'part': inp.get('part') or 0, 'ref': inp.get('ref'),
                'raw': result.get('raw'), 'max': result.get('max'),
                'scale': result.get('scale'), 'cefr': result.get('cefr'),
                'duration_s': inp.get('duration_s'), 'mock': inp.get('mock'),
                'detail': {'bands': result.get('bands')}, 'job': job['id']})
            # tus propios errores vuelven en Repaso (frase tuya → versión correcta)
            cards = []
            for p in result.get('parts', []):
                if job['kind'] == 'writing' and p.get('part') == 1:
                    continue   # en Writing 1 no puntúan ortografía ni mayúsculas
                for c in (p.get('corrections') or [])[:2]:
                    if c.get('original') and c.get('corrected') and c['original'].strip() != c['corrected'].strip():
                        cards.append({'card': f"e:{job['id']}:{len(cards)}", 'kind': 'fix', 'payload': {
                            'tag': f"tu {job['kind']} · part {p.get('part')}", 'prompt': c['original'],
                            'term': c['corrected'], 'example': c.get('why_es', ''), 'component': job['kind']}})
            if cards and not result.get('_silent'):
                srs_add(con, cards[:5], f"{job['kind']}:{inp.get('ref')}")
            con.execute("UPDATE jobs SET status='done', result=?, attempt=?, finished=? WHERE id=?",
                        (json.dumps(result, ensure_ascii=False), attempt_id, now().isoformat(), job['id']))
    except Exception as e:  # noqa: BLE001 — se guarda el error para enseñarlo y reintentar
        with db() as con:
            con.execute("UPDATE jobs SET status='error', error=?, finished=? WHERE id=?",
                        (f'{type(e).__name__}: {e}'[:2000], now().isoformat(), job['id']))


def save_attempt(con, a):
    n = now()
    cur = con.execute(
        'INSERT INTO attempts(ts,day,mode,component,part,ref,raw,max,scale,cefr,duration_s,detail,mock,job)'
        ' VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
        (n.isoformat(), n.date().isoformat(), a.get('mode', 'practice'), a['component'], int(a.get('part') or 0),
         a.get('ref'), a.get('raw'), a.get('max'), a.get('scale'), a.get('cefr'), a.get('duration_s'),
         json.dumps(a.get('detail') or {}, ensure_ascii=False), a.get('mock'), a.get('job')))
    return cur.lastrowid


def new_job(kind, inp):
    jid = uuid.uuid4().hex[:12]
    with db() as con:
        con.execute('INSERT INTO jobs(id,ts,kind,status,input) VALUES(?,?,?,?,?)',
                    (jid, now().isoformat(), kind, 'queued', json.dumps(inp, ensure_ascii=False)))
    JOB_EVENT.set()
    return jid


# ---------------------------------------------------------------- SRS (SM-2 simplificado)
def srs_review(con, card, grade):
    """grade: 0 = otra vez, 1 = difícil, 2 = bien, 3 = fácil."""
    r = con.execute('SELECT * FROM srs WHERE card=?', (card,)).fetchone()
    if not r:
        return None
    ef, ivl, reps, lapses = r['ef'], r['ivl'], r['reps'], r['lapses']
    q = {0: 1, 1: 3, 2: 4, 3: 5}[grade]
    if q < 3:
        reps, lapses, ivl = 0, lapses + 1, 0
    else:
        reps += 1
        ivl = 1 if reps == 1 else (3 if reps == 2 else round(ivl * ef))
        if grade == 1:
            ivl = max(1, round(ivl * 0.6))
        elif grade == 3:
            # «Fácil» salta: lo que ya sabes no vuelve mañana ni a los 3 días como con «Bien» (deja sitio a nuevas)
            ivl = 4 if reps == 1 else max(8, round(ivl * 1.3))
    ef = max(1.3, ef + 0.1 - (5 - q) * (0.08 + (5 - q) * 0.02))
    # Si el siguiente repaso cae en los dos últimos días antes del examen o después, la tarjeta se da por sabida (sale
    # del mazo hasta pasado el examen). Forzarle un último repaso amontonaba cientos de tarjetas en la última semana.
    due = now().date() + dt.timedelta(days=ivl)
    if ivl and due > planmod.SRS_LAST_DUE:
        due = planmod.EXAM_DAY + dt.timedelta(days=1)
    if ivl == 0:
        due_s = (now() + dt.timedelta(minutes=10)).isoformat()
    else:
        due_s = dt.datetime.combine(due, dt.time(4, 0), TZ).isoformat()
    con.execute('UPDATE srs SET ef=?, ivl=?, reps=?, lapses=?, due=?, last=? WHERE card=?',
                (ef, ivl, reps, lapses, due_s, now().isoformat(), card))
    return {'card': card, 'due': due_s, 'ivl': ivl}


def srs_add(con, cards, source):
    added = 0
    for c in cards:
        cid = c.get('card')
        if not cid:
            continue
        cur = con.execute(
            'INSERT OR IGNORE INTO srs(card,kind,payload,ef,ivl,reps,lapses,due,last,added,source)'
            ' VALUES(?,?,?,?,?,?,?,?,?,?,?)',
            (cid, c.get('kind', 'item'), json.dumps(c.get('payload') or {}, ensure_ascii=False),
             2.5, 0, 0, 0, now().isoformat(), None, now().isoformat(), source))
        if cur.rowcount == 0 and c.get('relapse'):
            # un fallo nuevo en algo que ya estaba en el mazo lo vuelve a poner para hoy
            con.execute('UPDATE srs SET due=?, reps=0, ivl=0, lapses=lapses+1 WHERE card=?',
                        (now().isoformat(), cid))
        added += cur.rowcount
    return added


# ---------------------------------------------------------------- HTTP
class BadRequest(ValueError):
    pass


class H(BaseHTTPRequestHandler):
    server_version = 'aptis/1'

    def log_message(self, fmt, *args):
        if os.environ.get('APTIS_LOG'):
            super().log_message(fmt, *args)

    def send_json(self, obj, code=200):
        body = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def body(self, limit=1024 * 1024):
        n = int(self.headers.get('Content-Length') or 0)
        if n > limit:
            raise ValueError('cuerpo demasiado grande')
        return self.rfile.read(n) if n else b''

    def jbody(self):
        raw = self.body()
        try:
            return json.loads(raw) if raw else {}
        except ValueError as e:
            raise BadRequest(f'JSON inválido: {e}') from e

    def send_file(self, f, mime, cache='no-cache'):
        st = f.stat()
        etag = f'"{st.st_mtime_ns:x}-{st.st_size:x}"'
        if self.headers.get('If-None-Match') == etag:
            self.send_response(304)
            self.send_header('ETag', etag)
            self.end_headers()
            return
        size, start, end = st.st_size, 0, st.st_size - 1
        rng = re.fullmatch(r'bytes=(\d*)-(\d*)', self.headers.get('Range', '').strip())
        if rng and (rng[1] or rng[2]):
            if rng[1]:
                start = int(rng[1])
                end = min(int(rng[2]), size - 1) if rng[2] else size - 1
            else:
                start = max(size - int(rng[2]), 0)
            if start > end or start >= size:
                self.send_response(416)
                self.send_header('Content-Range', f'bytes */{size}')
                self.end_headers()
                return
            self.send_response(206)
            self.send_header('Content-Range', f'bytes {start}-{end}/{size}')
        else:
            self.send_response(200)
        n = end - start + 1
        self.send_header('Content-Type', mime)
        self.send_header('Content-Length', str(n))
        self.send_header('Accept-Ranges', 'bytes')
        self.send_header('ETag', etag)
        self.send_header('Cache-Control', cache)
        self.end_headers()
        if self.command == 'HEAD':
            return
        with open(f, 'rb') as fh:
            fh.seek(start)
            left = n
            while left > 0:
                chunk = fh.read(min(65536, left))
                if not chunk:
                    break
                self.wfile.write(chunk)
                left -= len(chunk)

    def serve_static(self, path):
        rel = path.lstrip('/') or 'index.html'
        f = (WWW / rel).resolve()
        if not str(f).startswith(str(WWW.resolve()) + os.sep) or not f.is_file():
            # rutas de la app (#/…) no llegan aquí; cualquier otra cosa: 404
            return self.send_json({'error': 'no encontrado'}, 404)
        return self.send_file(f, MIME.get(f.suffix.lower(), 'application/octet-stream'))

    def do_GET(self):
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        path = u.path.rstrip('/')
        if not path.startswith('/api/'):
            return self.serve_static(u.path)
        try:
            if path == '/api/state':
                with db() as con:
                    return self.send_json(planmod.state(con, load_index(), now()))
            if path == '/api/next':
                with db() as con:
                    return self.send_json(planmod.next_ref(con, load_index(), q.get('c'), q.get('p'),
                                                           mock=q.get('mock') == '1', day=now().date()))
            if path == '/api/mistakes':
                with db() as con:
                    return self.send_json(planmod.mistakes(con, q.get('c') or None))
            if path == '/api/attempts':
                lim = min(int(q.get('limit', 200)), 1000)
                sql, args = 'SELECT * FROM attempts', []
                if q.get('c'):
                    sql += ' WHERE component=?'
                    args.append(q['c'])
                sql += ' ORDER BY ts DESC LIMIT ?'
                args.append(lim)
                with db() as con:
                    out = rows(con, sql, *args)
                    # lo que sigue mal tras «rehacer fallos» (el Historial ofrecía rehacer lo ya corregido)
                    redone = {r['k'][7:]: r['v'] for r in con.execute("SELECT k, v FROM kv WHERE k LIKE 'redone:%'")}
                for a in out:
                    a['detail'] = json.loads(a['detail'] or '{}')
                    v = redone.get(str(a['id']))
                    if v and v.startswith('{'):
                        a['redo_wrong'] = json.loads(v).get('wrong') or []
                return self.send_json(out)
            m = re.fullmatch(r'/api/attempts/(\d+)', path)
            if m:
                with db() as con:
                    a = con.execute('SELECT * FROM attempts WHERE id=?', (int(m[1]),)).fetchone()
                if not a:
                    return self.send_json({'error': 'no existe'}, 404)
                a = dict(a)
                a['detail'] = json.loads(a['detail'] or '{}')
                with db() as con:
                    r = con.execute('SELECT v FROM kv WHERE k=?', (f"redone:{a['id']}",)).fetchone()
                if r and r['v'].startswith('{'):
                    a['redo_wrong'] = json.loads(r['v']).get('wrong')
                    a['redo_answers'] = json.loads(r['v']).get('answers') or {}
                return self.send_json(a)
            m = re.fullmatch(r'/api/jobs/([0-9a-f]{12})', path)
            if m:
                with db() as con:
                    j = con.execute('SELECT * FROM jobs WHERE id=?', (m[1],)).fetchone()
                if not j:
                    return self.send_json({'error': 'no existe'}, 404)
                j = dict(j)
                j['input'] = json.loads(j['input'])
                j['result'] = json.loads(j['result']) if j['result'] else None
                if j['kind'] == 'speaking':
                    with db() as con:
                        j['recordings'] = rows(con, 'SELECT id,part,q,status,transcript,metrics,limit_s FROM recordings'
                                                    ' WHERE session=? ORDER BY part,q', j['input']['session'])
                    for r in j['recordings']:
                        r['metrics'] = json.loads(r['metrics']) if r['metrics'] else None
                return self.send_json(j)
            if path == '/api/jobs':
                with db() as con:
                    out = rows(con, 'SELECT id,ts,kind,status,attempt,finished,error FROM jobs ORDER BY ts DESC LIMIT 50')
                return self.send_json(out)
            if path == '/api/speaking/session':
                with db() as con:
                    out = rows(con, 'SELECT id,part,q,status,transcript,metrics FROM recordings WHERE session=?'
                                    ' ORDER BY part,q', q.get('id', ''))
                return self.send_json(out)
            m = re.fullmatch(r'/api/rec/([0-9a-f]{16})', path)
            if m:
                with db() as con:
                    r = con.execute('SELECT path,mime FROM recordings WHERE id=?', (m[1],)).fetchone()
                if not r:
                    return self.send_json({'error': 'no existe'}, 404)
                return self.send_file(Path(r['path']), r['mime'] or 'application/octet-stream',
                                      'private, max-age=86400')
            if path == '/api/srs/due':
                n = min(int(q.get('n', 30)), 200)
                with db() as con:
                    out, total = planmod.srs_today(con, now(), n)
                for c in out:
                    c['payload'] = json.loads(c['payload'] or '{}')
                return self.send_json({'due': total, 'cards': out})
            if path == '/api/health':
                return self.send_json({'ok': True, 'now': now().isoformat()})
            return self.send_json({'error': 'no encontrado'}, 404)
        except Exception as e:  # noqa: BLE001
            return self.send_json({'error': f'{type(e).__name__}: {e}'}, 500)

    do_HEAD = do_GET

    def do_POST(self):
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        path = u.path.rstrip('/')
        try:
            if path == '/api/attempts':
                a = self.jbody()
                if a.get('component') not in ('core', 'reading', 'listening', 'grammar', 'vocab'):
                    return self.send_json({'error': 'componente no válido'}, 400)
                with db() as con:
                    aid = save_attempt(con, a)
                    if a.get('srs'):
                        srs_add(con, a['srs'], f"{a['component']}:{a.get('ref')}")
                return self.send_json({'id': aid})
            if path == '/api/writing':
                a = self.jbody()
                if not a.get('ref') or not isinstance(a.get('responses'), dict):
                    return self.send_json({'error': 'faltan ref o responses'}, 400)
                if not (WWW / 'data' / 'writing' / f"{re.sub(r'[^a-z0-9-]', '', a['ref'])}.json").exists():
                    return self.send_json({'error': 'ref desconocida'}, 400)
                return self.send_json({'job': new_job('writing', a)})
            if path == '/api/speaking/upload':
                data = self.body(limit=MAX_UPLOAD)
                if len(data) < 500:
                    return self.send_json({'error': 'audio vacío'}, 400)
                mime = (self.headers.get('Content-Type') or 'audio/mp4').split(';')[0]
                ext = {'audio/mp4': 'm4a', 'audio/webm': 'webm', 'audio/ogg': 'ogg', 'audio/wav': 'wav',
                       'audio/mpeg': 'mp3', 'audio/aac': 'aac'}.get(mime, 'bin')
                rid = uuid.uuid4().hex[:16]
                sess = re.sub(r'[^0-9a-zA-Z_-]', '', q.get('session', ''))[:40]
                if not sess:
                    return self.send_json({'error': 'falta session'}, 400)
                d = REC / sess
                d.mkdir(exist_ok=True)
                f = d / f"p{int(q.get('part', 0))}q{int(q.get('q', 0))}-{rid}.{ext}"
                f.write_bytes(data)
                with db() as con:
                    # re-subir la misma pregunta sustituye a la anterior
                    con.execute('DELETE FROM recordings WHERE session=? AND part=? AND q=?',
                                (sess, int(q.get('part', 0)), int(q.get('q', 0))))
                    con.execute('INSERT INTO recordings(id,ts,session,ref,part,q,path,mime,limit_s,status)'
                                ' VALUES(?,?,?,?,?,?,?,?,?,?)',
                                (rid, now().isoformat(), sess, q.get('ref'), int(q.get('part', 0)),
                                 int(q.get('q', 0)), str(f), mime, float(q.get('limit', 0) or 0), 'queued'))
                kick_transcriber()
                return self.send_json({'id': rid})
            if path == '/api/speaking/finish':
                a = self.jbody()
                if not a.get('session') or not a.get('ref'):
                    return self.send_json({'error': 'faltan session o ref'}, 400)
                kick_transcriber()
                return self.send_json({'job': new_job('speaking', a)})
            m = re.fullmatch(r'/api/jobs/([0-9a-f]{12})/retry', path)
            if m:
                with db() as con:
                    j = con.execute("SELECT kind, input FROM jobs WHERE id=? AND status='error'", (m[1],)).fetchone()
                    if j and j['kind'] == 'speaking':   # las transcripciones fallidas se repiten
                        con.execute("UPDATE recordings SET status='queued' WHERE session=? AND status='error'",
                                    (json.loads(j['input']).get('session'),))
                    con.execute("UPDATE jobs SET status='queued', error=NULL WHERE id=? AND status='error'", (m[1],))
                JOB_EVENT.set()
                return self.send_json({'ok': True})
            if path == '/api/redone':
                a = self.jbody()
                # lo que sigues fallando tras rehacer: la tarjeta de Hoy se queda con eso hasta que esté todo bien
                with db() as con:
                    prev = con.execute('SELECT v FROM kv WHERE k=?', (f"redone:{int(a['id'])}",)).fetchone()
                    answers = (json.loads(prev['v']).get('answers') or {}) if prev and prev['v'].startswith('{') else {}
                    answers.update(a.get('answers') or {})   # tus respuestas corregidas sustituyen a las del intento original
                    con.execute('INSERT OR REPLACE INTO kv(k,v) VALUES(?,?)', (f"redone:{int(a['id'])}",
                                json.dumps({'ts': now().isoformat(), 'wrong': a.get('wrong') or [], 'answers': answers})))
                    if a.get('srs'):
                        srs_add(con, a['srs'], f"redo:{int(a['id'])}")
                return self.send_json({'ok': True})
            if path == '/api/explain':
                a = self.jbody()
                k = str(a.get('key', ''))[:300]
                ctx = a.get('ctx') or {}
                if not k or 'given' not in ctx or 'answer' not in ctx:
                    return self.send_json({'error': 'faltan key/ctx'}, 400)
                with db() as con:
                    r = con.execute('SELECT result FROM explain WHERE k=?', (k,)).fetchone()
                if r:
                    return self.send_json(json.loads(r['result']))
                res = grader.explain_item(ctx)
                with db() as con:
                    con.execute('INSERT OR REPLACE INTO explain(k,ts,result) VALUES(?,?,?)',
                                (k, now().isoformat(), json.dumps(res, ensure_ascii=False)))
                return self.send_json(res)
            if path == '/api/srs/review':
                a = self.jbody()
                with db() as con:
                    g = int(a.get('grade', 2))
                    if g not in (0, 1, 2, 3):
                        raise BadRequest('grade 0-3')
                    r = srs_review(con, a.get('card'), g)
                    if r:
                        con.execute('INSERT INTO attempts(ts,day,mode,component,part,ref,raw,max,detail)'
                                    ' VALUES(?,?,?,?,?,?,?,?,?)',
                                    (now().isoformat(), today(), 'srs', 'srs', 0, a.get('card'),
                                     1 if int(a.get('grade', 2)) >= 2 else 0, 1, '{}'))
                return self.send_json(r or {'error': 'no existe'}, 200 if r else 404)
            if path == '/api/srs/add':
                a = self.jbody()
                with db() as con:
                    n = srs_add(con, a.get('cards', []), a.get('source', 'manual'))
                return self.send_json({'added': n})
            return self.send_json({'error': 'no encontrado'}, 404)
        except (BadRequest, ValueError, KeyError) as e:
            return self.send_json({'error': f'{type(e).__name__}: {e}'}, 400)
        except Exception as e:  # noqa: BLE001
            return self.send_json({'error': f'{type(e).__name__}: {e}'}, 500)


BACKUPS = DB_PATH.parent / 'backups'   # junto a la BD (la copia de pruebas no mezcla con las reales)


def backup_loop():
    """Copia consistente de la base de datos (API de backup de SQLite) al arrancar y cada 6 h; guarda las 28
    últimas (~1 semana) en state/backups/ (o junto a APTIS_DB). Si tienes copias de seguridad, inclúyelas."""
    BACKUPS.mkdir(exist_ok=True)
    while True:
        try:
            dst = BACKUPS / f"aptis-{now():%Y%m%d-%H%M}.sqlite"
            out = sqlite3.connect(dst)
            with db() as src:
                src.backup(out)
            out.execute('PRAGMA journal_mode=DELETE')
            out.close()
            for old in sorted(BACKUPS.glob('aptis-*.sqlite'))[:-28]:
                old.unlink()
        except Exception as e:  # noqa: BLE001
            print(f'backup: {e}', flush=True)
        time.sleep(6 * 3600)


def recover():
    """Tras un reinicio: lo que se quedó a medias vuelve a la cola."""
    with db() as con:
        con.execute("UPDATE jobs SET status='queued' WHERE status IN ('running','waiting')")
        con.execute("UPDATE recordings SET status='queued' WHERE status='running'")
        pend = con.execute("SELECT 1 FROM recordings WHERE status='queued' LIMIT 1").fetchone()
    if pend:
        kick_transcriber()
    JOB_EVENT.set()


if __name__ == '__main__':
    recover()
    threading.Thread(target=job_worker, daemon=True).start()
    threading.Thread(target=backup_loop, daemon=True).start()
    srv = ThreadingHTTPServer((config.HOST, config.PORT), H)
    srv.daemon_threads = True
    print(f'aptis en http://{config.HOST}:{config.PORT} · plan {planmod.START_DAY} → examen {planmod.EXAM_DAY}', flush=True)
    srv.serve_forever()
