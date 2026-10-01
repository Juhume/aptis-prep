#!/usr/bin/env python3
"""Control de calidad de las claves: resolución a ciegas por otro modelo y comparación.

  qa.py strip <componente> <dir_salida>    escribe versiones SIN respuestas ni explicaciones (para el solver)
  qa.py compare <componente> <dir_respuestas>
      compara las respuestas del solver (<dir>/<id>.answers.json) con las claves y lista discrepancias

Formato de respuestas del solver: {"<clave de ítem>": índice | palabra, ...} con las claves que imprime strip
(p. ej. "grammar.3", "vocab.2.4", "p1.gap.0", "p2.0" (lista de 5 índices), "p3.5", "p4.2", "l.p1.7", ...).
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONTENT = ROOT / 'content'


def strip_core(d):
    g = [{'key': f'grammar.{i}', 'stem': it['stem'], 'options': it['options']} for i, it in enumerate(d['grammar'])]
    v = [{'instr': t['instr'], 'bank': t['bank'],
          'items': [{'key': f'vocab.{k}.{j}', 'prompt': it['prompt']} for j, it in enumerate(t['items'])]}
         for k, t in enumerate(d['vocab'])]
    return {'grammar': g, 'vocab': v}, {**{f'grammar.{i}': it['answer'] for i, it in enumerate(d['grammar'])},
                                        **{f'vocab.{k}.{j}': it['answer'] for k, t in enumerate(d['vocab']) for j, it in enumerate(t['items'])}}


def strip_reading(d):
    import random
    out, key = {}, {}
    out['p1'] = {'text': d['p1']['text'], 'gaps': [{'key': f'p1.gap.{i}', 'options': g['options']} for i, g in enumerate(d['p1']['gaps'])]}
    key.update({f'p1.gap.{i}': g['answer'] for i, g in enumerate(d['p1']['gaps'])})
    out['p2'] = []
    for k, t in enumerate(d['p2']):
        order = list(range(len(t['sentences'])))
        random.Random(k + 7).shuffle(order)
        out['p2'].append({'key': f'p2.{k}', 'first': t['first'],
                          'shuffled': [{'id': i, 'text': t['sentences'][i]} for i in order],
                          'answer_format': 'list of the ids in the correct order (positions 2..6)'})
        key[f'p2.{k}'] = list(range(len(t['sentences'])))
    out['p3'] = {'people': d['p3']['people'], 'items': [{'key': f'p3.{i}', 'statement': it['statement']} for i, it in enumerate(d['p3']['items'])]}
    key.update({f'p3.{i}': it['answer'] for i, it in enumerate(d['p3']['items'])})
    out['p4'] = {'paragraphs': [{'key': f'p4.{i}', 'text': p} for i, p in enumerate(d['p4']['paragraphs'])], 'headings': d['p4']['headings']}
    key.update({f'p4.{i}': a for i, a in enumerate(d['p4']['answers'])})
    return out, key


def script(lines):
    return '\n'.join(f"[{l['v']}] {l['t']}" for l in lines)


def strip_listening(d):
    out, key = {'p1': [], 'p4': []}, {}
    for i, t in enumerate(d['p1']):
        out['p1'].append({'key': f'l.p1.{i}', 'transcript': script(t['lines']), 'question': t['question'], 'options': t['options']})
        key[f'l.p1.{i}'] = t['answer']
    out['p2'] = {'topic': d['p2']['topic'], 'options': d['p2']['options'],
                 'speakers': [{'key': f'l.p2.{i}', 'transcript': script(s['lines'])} for i, s in enumerate(d['p2']['speakers'])]}
    key.update({f'l.p2.{i}': s['answer'] for i, s in enumerate(d['p2']['speakers'])})
    out['p3'] = {'topic': d['p3']['topic'], 'transcript': script(d['p3']['lines']) + '\n(M* voices = man, F* voices = woman)',
                 'answer_format': '0 = man, 1 = woman, 2 = both',
                 'items': [{'key': f'l.p3.{i}', 'statement': it['statement']} for i, it in enumerate(d['p3']['items'])]}
    key.update({f'l.p3.{i}': it['answer'] for i, it in enumerate(d['p3']['items'])})
    for k, t in enumerate(d['p4']):
        out['p4'].append({'context': t['context'], 'transcript': script(t['lines']),
                          'items': [{'key': f'l.p4.{k}.{j}', 'stem': it['stem'], 'options': it['options']} for j, it in enumerate(t['items'])]})
        key.update({f'l.p4.{k}.{j}': it['answer'] for j, it in enumerate(t['items'])})
    return out, key


STRIP = {'core': strip_core, 'reading': strip_reading, 'listening': strip_listening}


def main():
    cmd, comp, d = sys.argv[1], sys.argv[2], Path(sys.argv[3])
    d.mkdir(parents=True, exist_ok=True)
    for f in sorted((CONTENT / comp).glob('*.json')):
        data = json.loads(f.read_text())
        blind, key = STRIP[comp](data)
        if cmd == 'strip':
            (d / f'{f.stem}.blind.json').write_text(json.dumps(blind, ensure_ascii=False, indent=1))
        else:
            af = d / f'{f.stem}.answers.json'
            if not af.exists():
                print(f'{f.stem}: sin respuestas')
                continue
            ans = json.loads(af.read_text())
            bad = [(k, v, ans.get(k)) for k, v in key.items() if ans.get(k) != v]
            print(f'{f.stem}: {len(key) - len(bad)}/{len(key)} coinciden')
            for k, v, a in bad:
                print(f'   {k}: clave={v!r} solver={a!r}')


if __name__ == '__main__':
    main()
