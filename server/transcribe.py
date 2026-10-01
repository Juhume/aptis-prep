#!/usr/bin/env python3
"""Transcribe las respuestas de speaking pendientes (faster-whisper small.en, CPU int8) y sale.

Lo lanza app.py cuando hay grabaciones en cola. Mantiene el modelo cargado mientras lleguen
respuestas (una sesión de speaking sube 11 audios en ~13 min) y sale tras IDLE_S sin trabajo,
para devolver la RAM (~600 MB) al sistema.

Además del texto calcula métricas de fluidez a partir de los tiempos por palabra: palabras por
minuto, pausas, tiempo usado del disponible y muletillas. Whisper tiende a «limpiar» lo que oye
(quita algunas muletillas y corrige algún error), así que el corrector lo trata como aproximado.
"""
import json, re, sqlite3, sys, time
from pathlib import Path

import config

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = config.DB_PATH
MODEL = config.env('APTIS_WHISPER', 'small.en')
IDLE_S = 120
PROMPT = "Umm, let me think. Well, er, I mean, uh, in my opinion, the photo shows... hmm."
FILLERS = re.compile(r"\b(um+|uh+|er+m?|hmm+|ah+|eh+)\b", re.I)


def db():
    con = sqlite3.connect(DB_PATH, timeout=60)
    con.row_factory = sqlite3.Row
    con.execute('PRAGMA busy_timeout=60000')
    return con


def claim():
    with db() as con:
        r = con.execute("SELECT * FROM recordings WHERE status='queued' ORDER BY ts LIMIT 1").fetchone()
        if not r:
            return None
        n = con.execute("UPDATE recordings SET status='running' WHERE id=? AND status='queued'", (r['id'],)).rowcount
        return dict(r) if n else claim()


def metrics(words, duration, limit_s, text):
    m = {'duration': round(duration, 1), 'limit': limit_s or None, 'words': len(words)}
    if not words:
        m.update({'wpm': 0, 'speech_span': 0, 'first_word_at': None, 'used_ratio': 0,
                  'pauses_1s': 0, 'pauses_2s': 0, 'longest_pause': None, 'fillers': 0, 'unclear': []})
        return m
    start, end = words[0]['start'], words[-1]['end']
    span = max(end - start, 0.1)
    gaps = [b['start'] - a['end'] for a, b in zip(words, words[1:])]
    ref = limit_s or duration
    m.update({
        'speech_span': round(span, 1),
        'first_word_at': round(start, 1),
        'used_ratio': round(min(end / ref, 1.0), 2) if ref else None,
        'wpm': round(len(words) / span * 60),
        'pauses_1s': sum(1 for g in gaps if g >= 1.0),
        'pauses_2s': sum(1 for g in gaps if g >= 2.0),
        'longest_pause': round(max(gaps), 1) if gaps else 0,
        'fillers': len(FILLERS.findall(text)),
        # señal débil: palabras que whisper reconoció con poca seguridad (pronunciación o ruido)
        'unclear': [w['word'] for w in words if w['p'] < 0.45][:20],
    })
    return m


def main():
    try:
        from faster_whisper import WhisperModel
    except ImportError:
        # sin el paquete no hay nada que hacer: las grabaciones pendientes pasan a error con el motivo (la corrección
        # lo enseña) en vez de quedarse en cola para siempre; «Reintentar» las vuelve a poner en cola
        msg = f'falta faster-whisper en {sys.executable}: pip install -r requirements.txt'
        print(msg, file=sys.stderr, flush=True)
        with db() as con:
            con.execute("UPDATE recordings SET status='error', transcript=? WHERE status IN ('queued', 'running')",
                        ('ERROR ' + msg,))
        return
    model = None
    idle_since = time.time()
    while True:
        r = claim()
        if not r:
            if time.time() - idle_since > IDLE_S:
                return
            time.sleep(2)
            continue
        if model is None:
            t = time.time()
            model = WhisperModel(MODEL, device='cpu', compute_type='int8', cpu_threads=4)
            print(f'modelo {MODEL} cargado en {time.time() - t:.1f}s', flush=True)
        t = time.time()
        try:
            segs, info = model.transcribe(
                r['path'], language='en', word_timestamps=True, vad_filter=True,
                vad_parameters={'min_silence_duration_ms': 700}, initial_prompt=PROMPT,
                condition_on_previous_text=False, beam_size=5)
            words, parts = [], []
            for s in segs:
                parts.append(s.text.strip())
                for w in s.words or []:
                    words.append({'word': w.word.strip(), 'start': w.start, 'end': w.end, 'p': w.probability})
            text = ' '.join(p for p in parts if p)
            m = metrics(words, info.duration, r['limit_s'], text)
            with db() as con:
                con.execute("UPDATE recordings SET status='done', transcript=?, metrics=? WHERE id=?",
                            (text, json.dumps(m), r['id']))
            print(f"{r['id']} p{r['part']}q{r['q']} {info.duration:.0f}s audio en {time.time() - t:.1f}s: "
                  f"{len(words)} palabras", flush=True)
        except Exception as e:  # noqa: BLE001
            with db() as con:
                con.execute("UPDATE recordings SET status='error', transcript=?, metrics=NULL WHERE id=?",
                            (f'ERROR {type(e).__name__}: {e}'[:500], r['id']))
            print(f"{r['id']} ERROR {e}", file=sys.stderr, flush=True)
        idle_since = time.time()


if __name__ == '__main__':
    main()
