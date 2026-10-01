#!/usr/bin/env python3
"""Calibración del Speaking con AUDIO real puntuado por expertos (calib/audio_sources.json):
descarga (yt-dlp), recorta los turnos del candidato, transcribe con el MISMO whisper de la app y añade las
muestras a calib/corpus.json como kind=speaking con `metrics`, listas para `calib.py run --kind speaking`.

  calib_audio.py            procesa las fuentes que falten
"""
import json, re, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'server'))
from transcribe import metrics, PROMPT  # noqa: E402

CAL = ROOT / 'calib'
AUD = CAL / 'audio'
AUD.mkdir(parents=True, exist_ok=True)
YTDLP = str(ROOT / 'venv' / 'bin' / 'yt-dlp')   # actualizado (el de ~/.local fallaba con YouTube)
NODE = str(Path.home() / '.nvm' / 'versions' / 'node' / 'v24.22.2' / 'bin' / 'node')


def secs(t):
    p = [float(x) for x in str(t).split(':')]
    return sum(v * 60 ** i for i, v in enumerate(reversed(p)))


def main():
    srcs = json.loads((CAL / 'audio_sources.json').read_text())
    out_f = CAL / 'corpus_audio.json'   # aparte de corpus.json (lo escribe otro proceso)
    corpus = json.loads(out_f.read_text()) if out_f.exists() else []
    have = {s['id'] for s in corpus}
    from faster_whisper import WhisperModel
    model = WhisperModel('small.en', device='cpu', compute_type='int8', cpu_threads=4)
    for src in srcs:
        full = AUD / f"{src['id']}.m4a"
        if not full.exists():
            url = src.get('direct_media_url') or src['url']
            r = subprocess.run([YTDLP, '-q', '--js-runtimes', f'node:{NODE}', '--extractor-args', 'youtube:player_client=mweb',
                                '-x', '--audio-format', 'm4a', '-o', str(full.with_suffix('.%(ext)s')), url],
                               capture_output=True, text=True)
            if r.returncode != 0 or not full.exists():
                print('✗ no se pudo bajar', src['id'], r.stderr[-200:]); continue
        segs_src = [g for g in src.get('segments', []) if g.get('task', 'long turn') == 'long turn'][:1] or src.get('segments', [])[:1]
        for k, seg in enumerate(segs_src):
            sid = f"{src['id']}-s{k + 1}"
            if sid in have:
                continue
            cut = AUD / f'{sid}.wav'
            a, b = secs(seg['start']), secs(seg['end'])
            subprocess.run(['ffmpeg', '-loglevel', 'error', '-y', '-ss', str(a), '-to', str(b), '-i', str(full),
                            '-ac', '1', '-ar', '16000', str(cut)], check=True)
            segs, info = model.transcribe(str(cut), language='en', word_timestamps=True, vad_filter=True,
                                          vad_parameters={'min_silence_duration_ms': 700}, initial_prompt=PROMPT,
                                          condition_on_previous_text=False, beam_size=5)
            words, parts = [], []
            for sg in segs:
                parts.append(sg.text.strip())
                words += [{'word': w.word.strip(), 'start': w.start, 'end': w.end, 'p': w.probability} for w in sg.words or []]
            text = ' '.join(parts)
            m = metrics(words, info.duration, b - a, text)
            corpus.append({'id': sid, 'kind': 'speaking', 'source': src.get('notes', '') or src['url'], 'url': src['url'],
                           'task_type': seg.get('task', 'long turn'), 'prompt': seg.get('prompt', ''), 'text': text,
                           'words': len(words), 'metrics': {k2: m[k2] for k2 in ('wpm', 'pauses_2s', 'longest_pause', 'fillers', 'speech_span')},
                           'ref': {'cefr': src['ref_cefr'], 'notes': 'audio → whisper de la app'}, 'from_audio': True})
            print('✓', sid, src['ref_cefr'], len(words), 'palabras', flush=True)
            out_f.write_text(json.dumps(corpus, ensure_ascii=False, indent=1))


if __name__ == '__main__':
    main()
