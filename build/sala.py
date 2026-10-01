#!/usr/bin/env python3
"""Ruido de sala para practicar el Speaking como el día del examen (~20 personas hablando a la vez).
Mezcla 8 voces de Kokoro contando cosas distintas, desfasadas, en un bucle de ~80 s -> www/audio/sala.mp3"""
import subprocess, sys, tempfile
from pathlib import Path
import numpy as np, soundfile as sf
from kokoro_onnx import Kokoro
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'server'))
import config  # noqa: E402
T = [
 ("bf_emma", "In this picture I can see two people in a kitchen. They seem to be cooking dinner together, and judging by their faces they're having a great time. In the background there's a window, so it must be quite late in the evening."),
 ("bm_george", "Well, I usually spend my weekends with my family. On Saturdays we often go to the market in the morning, and in the afternoon I like to go for a run in the park near my house. Sundays are more relaxed."),
 ("bf_isabella", "Both photos show people travelling, but in the first one they're on a crowded train, whereas in the second one a family is driving along a quiet road. I'd say the train is probably faster and cheaper."),
 ("bm_lewis", "To be honest, I think technology has changed the way we communicate completely. On the one hand, it's easier to keep in touch with friends abroad. On the other hand, people spend less time talking face to face."),
 ("bf_alice", "I remember the first time I travelled on my own. I was about nineteen and I went to London for a summer course. I was really nervous at the beginning, but in the end it was one of the best experiences of my life."),
 ("bm_daniel", "My favourite place in my city is the old town. There are lots of small cafés and bookshops, and the buildings are beautiful. I usually recommend it to visitors because it's the best way to understand the history."),
 ("bf_lily", "As far as I'm concerned, young people should learn to cook at school. It's a practical skill, it helps them eat more healthily, and it can save them a lot of money when they leave home."),
 ("bm_fable", "Moving on to the last question, I believe that society as a whole needs to take more responsibility for the environment. Governments should invest in public transport, and individuals can recycle more."),
]
k = Kokoro(str(config.MODELS / 'kokoro-v1.0.fp16.onnx'), str(config.MODELS / 'voices-v1.0.bin'))
SR = 24000; L = 80 * SR
mix = np.zeros(L, dtype=np.float32)
rng = np.random.default_rng(31)
for i, (v, t) in enumerate(T):
    s, sr = k.create(t + ' ' + t, voice=v, speed=1.0, lang='en-gb')
    s = s.astype(np.float32)
    # cada voz a una "distancia" distinta y desfasada; bucle sin cortes
    gain = rng.uniform(0.25, 0.6)
    off = int(rng.uniform(0, L))
    tr = np.zeros(L, dtype=np.float32)
    seg = s[:L]
    idx = (np.arange(len(seg)) + off) % L
    tr[idx] += seg * gain
    mix += tr
    print('voz', i + 1, flush=True)
# un poco de "sala": paso bajo suave y normalizado bajito
kernel = np.ones(6, dtype=np.float32) / 6
mix = np.convolve(mix, kernel, mode='same')
mix = mix / (np.abs(mix).max() + 1e-6) * 0.22  # bajito: iOS ignora audio.volume
with tempfile.NamedTemporaryFile(suffix='.wav') as tmp:
    sf.write(tmp.name, mix, SR)
    out = ROOT / 'www/audio/sala.mp3'
    subprocess.run(['ffmpeg', '-loglevel', 'error', '-y', '-i', tmp.name, '-ac', '1', '-b:a', '64k', str(out)], check=True)
print('ok', out)
