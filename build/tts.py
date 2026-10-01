#!/usr/bin/env python3
"""Genera los audios (Kokoro-82M, voces británicas y alguna americana) que faltan.

Entrada: lista JSON de trabajos por stdin o en un fichero: [{"out": "audio/x.mp3", "lines": [{"v": "F1", "t": "..."}], "gap": 0.4}]
Cada audio lleva al lado un .key con el hash de su texto/voces: si no cambió, no se regenera.
Salida: mp3 mono 64 kbps (Safari/iOS lo reproduce sin problemas).
"""
import hashlib, json, subprocess, sys, tempfile, time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'server'))
import config  # noqa: E402

WWW = ROOT / 'www'
MODELS = config.MODELS
VOICES = {
    # británicas por defecto (Aptis es sobre todo inglés británico); A* = americanas para variar acentos
    'F1': 'bf_emma', 'F2': 'bf_isabella', 'F3': 'bf_alice', 'F4': 'bf_lily',
    'M1': 'bm_george', 'M2': 'bm_lewis', 'M3': 'bm_daniel', 'M4': 'bm_fable',
    'AF': 'af_heart', 'AF2': 'af_bella', 'AM': 'am_michael', 'AM2': 'am_adam',
    'EX': 'bf_emma',  # examinadora (preguntas de speaking)
}


def key_of(job):
    return hashlib.sha1(json.dumps([job.get('lines'), job.get('gap', 0.45), job.get('speed', 1.0), 'v2'],
                                   sort_keys=True).encode()).hexdigest()[:16]


def main(jobs):
    todo = []
    for j in jobs:
        out = WWW / j['out']
        k = key_of(j)
        kf = out.with_suffix('.key')
        if out.exists() and kf.exists() and kf.read_text().strip() == k:
            continue
        todo.append((j, out, kf, k))
    print(f'{len(todo)} audios por generar de {len(jobs)}', flush=True)
    if not todo:
        return
    import numpy as np
    import soundfile as sf
    from kokoro_onnx import Kokoro
    tts = Kokoro(str(MODELS / 'kokoro-v1.0.fp16.onnx'), str(MODELS / 'voices-v1.0.bin'))
    t0 = time.time()
    total = 0.0
    for n, (j, out, kf, k) in enumerate(todo, 1):
        out.parent.mkdir(parents=True, exist_ok=True)
        pieces, sr = [], 24000
        gap = j.get('gap', 0.45)
        for ln in j['lines']:
            voice = VOICES.get(ln.get('v', 'F1'), ln.get('v', 'bf_emma'))
            lang = 'en-us' if voice.startswith('a') else 'en-gb'
            text = ln['t'].strip()
            if not text:
                continue
            s, sr = tts.create(text, voice=voice, speed=ln.get('speed', j.get('speed', 1.0)), lang=lang)
            pieces.append(s)
            pieces.append(np.zeros(int(sr * ln.get('pause', gap)), dtype=s.dtype))
        audio = np.concatenate([np.zeros(int(sr * 0.3), dtype=np.float32)] + pieces) if pieces else np.zeros(sr)
        total += len(audio) / sr
        with tempfile.NamedTemporaryFile(suffix='.wav') as tmp:
            sf.write(tmp.name, audio, sr)
            subprocess.run(['ffmpeg', '-loglevel', 'error', '-y', '-i', tmp.name, '-ac', '1', '-codec:a', 'libmp3lame',
                            '-b:a', '64k', str(out)], check=True)
        kf.write_text(k)
        if n % 10 == 0 or n == len(todo):
            print(f'  {n}/{len(todo)} · {total:.0f}s de audio en {time.time() - t0:.0f}s', flush=True)


if __name__ == '__main__':
    src = sys.argv[1] if len(sys.argv) > 1 else None
    main(json.loads(Path(src).read_text() if src else sys.stdin.read()))
