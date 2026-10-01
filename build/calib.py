#!/usr/bin/env python3
"""Calibración del corrector contra actuaciones con nivel de referencia (calib/corpus.json).

  calib.py run [--runs 3] [--jobs 3] [--ids a,b] [--tag nombre]   puntúa a ciegas y guarda calib/results-<tag>.json
  calib.py report <tag>                                            métricas: acierto, sesgo, variabilidad
Escala numérica común: A2=2, B1=3, B1+=3.5, B2=4, B2+=4.5, C1=5, C2=6.
"""
import argparse, json, statistics as st, sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'server'))
import grader  # noqa: E402

LV = {'A1': 1, 'A1+': 1.5, 'A2': 2, 'A2+': 2.5, 'B1': 3, 'B1+': 3.5, 'B2': 4, 'B2+': 4.5, 'C1': 5, 'C1+': 5.5, 'C2': 6}


def ref_level(s):
    c = (s.get('ref') or {}).get('cefr', '').replace(' ', '').upper().replace('PLUS', '+')
    return LV.get(c)


def load_corpus():
    c = json.loads((ROOT / 'calib' / 'corpus.json').read_text())
    a = ROOT / 'calib' / 'corpus_audio.json'
    return c + (json.loads(a.read_text()) if a.exists() else [])


def run(args):
    corpus = load_corpus()
    if args.audio_only:
        corpus = [s for s in corpus if s.get('from_audio')]
    if args.ids:
        keep = set(args.ids.split(','))
        corpus = [s for s in corpus if s['id'] in keep]
    corpus = [s for s in corpus if ref_level(s) is not None and (not args.kind or s['kind'] == args.kind)]
    if args.exclude_anchors:
        anc = ROOT / 'calib' / 'anchors.json'
        ids = {a['id'] for a in json.loads(anc.read_text())} if anc.exists() else set()
        corpus = [s for s in corpus if s['id'] not in ids]
    jobs = [(s, r) for s in corpus for r in range(args.runs)]
    print(f'{len(corpus)} muestras × {args.runs} = {len(jobs)} llamadas', flush=True)

    def one(j):
        s, r = j
        try:
            out = grader.rate_level(s['kind'], s.get('task_type', ''), s.get('prompt', ''), s['text'],
                                    metrics=json.dumps(s['metrics']) if s.get('metrics') else None)
            return s['id'], r, out.get('band'), out.get('why', '')
        except Exception as e:  # noqa: BLE001
            return s['id'], r, None, f'ERROR {e}'[:200]
    res = {}
    with ThreadPoolExecutor(args.jobs) as ex:
        for i, (sid, r, band, why) in enumerate(ex.map(one, jobs), 1):
            res.setdefault(sid, []).append({'band': band, 'why': why})
            if i % 10 == 0:
                print(f'  {i}/{len(jobs)}', flush=True)
    out = ROOT / 'calib' / f'results-{args.tag}.json'
    out.write_text(json.dumps(res, ensure_ascii=False, indent=1))
    report(args.tag)


def report(tag):
    corpus = {s['id']: s for s in load_corpus()}
    res = json.loads((ROOT / 'calib' / f'results-{tag}.json').read_text())
    rows = []
    for sid, runs in res.items():
        bands = [r['band'] for r in runs if r['band'] is not None]
        if not bands or sid not in corpus:
            continue
        lv = [grader.BAND_TO_LEVEL[b] for b in bands]
        med = st.median(lv)
        rows.append({'id': sid, 'kind': corpus[sid]['kind'], 'ref': ref_level(corpus[sid]), 'pred': med,
                     'spread': max(lv) - min(lv), 'runs': lv})
    if not rows:
        print('sin resultados'); return
    for kind in ('writing', 'speaking'):
        R = [r for r in rows if r['kind'] == kind]
        if not R:
            continue
        err = [r['pred'] - r['ref'] for r in R]
        exact = sum(abs(e) < 0.01 for e in err)
        half = sum(abs(e) <= 0.5 for e in err)
        # el límite que importa: ¿cae del lado correcto de B2?
        side = sum((r['pred'] >= 4) == (r['ref'] >= 4) for r in R)
        print(f"\n{kind}: n={len(R)}  exacto {exact}/{len(R)}  ±medio nivel {half}/{len(R)}  "
              f"lado correcto de B2 {side}/{len(R)}  sesgo medio {st.mean(err):+.2f}  MAE {st.mean(map(abs, err)):.2f}  "
              f"variabilidad media entre corridas {st.mean(r['spread'] for r in R):.2f}")
        by = {}
        for r in R:
            by.setdefault(r['ref'], []).append(r['pred'] - r['ref'])
        for k in sorted(by):
            print(f"   ref {k:>3}: n={len(by[k])} sesgo {st.mean(by[k]):+.2f}")
        for r in sorted(R, key=lambda r: abs(r['pred'] - r['ref']), reverse=True)[:6]:
            print(f"   peor: {r['id']} ref {r['ref']} pred {r['pred']} runs {r['runs']}")


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('cmd')
    ap.add_argument('tag', nargs='?', default='base')
    ap.add_argument('--runs', type=int, default=3)
    ap.add_argument('--jobs', type=int, default=3)
    ap.add_argument('--ids')
    ap.add_argument('--kind')
    ap.add_argument('--exclude-anchors', action='store_true')
    ap.add_argument('--audio-only', action='store_true')
    a = ap.parse_args()
    if a.cmd == 'run':
        run(a)
    else:
        report(a.tag)
