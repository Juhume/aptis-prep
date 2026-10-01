"""Corrector de Writing y Speaking con Claude (CLI de Claude Code: `claude -p`, con tu sesión iniciada).

- `--restricted` quita las herramientas que ejecutan código e ignora los settings del usuario y del proyecto: tus
  hooks y permisos de Claude Code no se cuelan en las correcciones.
- Sin herramientas (`--tools ""`), salida validada con `--json-schema`.
- Las rúbricas viven en server/rubrics/*.md (no van en el repo: ver server/rubrics/README.md) y la conversión de
  bandas a la escala 0-50 en www/data/scoring.json.
"""
import json
import os
import shutil
import subprocess
import time
from pathlib import Path

import config

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / 'www' / 'data'
RUBRICS = ROOT / 'server' / 'rubrics'
CLAUDE = config.CLAUDE
CWD = config.STATE / 'claude-cwd'
CWD.mkdir(parents=True, exist_ok=True)
MODEL = config.MODEL
FALLBACK = config.FALLBACK


def rubric(name):
    """Descriptores de Aptis (server/rubrics/*.md). No van en el repo: ver server/rubrics/README.md."""
    f = RUBRICS / name
    if not f.exists():
        raise RuntimeError(f'falta server/rubrics/{name}: ver server/rubrics/README.md')
    return f.read_text()


def scoring():
    return json.loads((DATA / 'scoring.json').read_text())


def load_set(component, ref):
    return json.loads((DATA / component / f'{ref}.json').read_text())


def wc(t):
    return len([w for w in (t or '').split() if any(ch.isalnum() for ch in w)])


def candidate():
    """Quién es el candidato, según scoring.json (nivel objetivo y si cuenta la destreza más baja)."""
    sc = scoring()
    lv = sc.get('target_level', 'B2')
    if sc.get('lowest_skill_counts', True) is not False:
        return f'who needs {lv} in EACH of the four skills (the lowest skill is the level that counts)'
    return f'who is aiming for an overall {lv}'


SYSTEM_TEMPLATE = """You are a senior, certified Aptis ESOL examiner (British Council) rating a Spanish-speaking adult
candidate {candidate}.
Rate realistically with the official Aptis task-specific rating scales you are given: do not inflate scores
to be nice, and do not punish the candidate for things the scale does not assess. Remember that band 5 on the
A1/A2/B1-target tasks simply means performance ABOVE the task's target level: B2-level language with some minor
errors still earns it (the top band is not reserved for flawless answers). Rate each part independently, as a
different examiner would, without letting a strong or weak part influence the others.
All feedback addressed to the candidate is written in Spanish (Spain), short and concrete; corrections
and model language stay in English. Return only the JSON requested."""


def system_prompt():
    return SYSTEM_TEMPLATE.format(candidate=candidate())

# Tipo de cada error: con ellos se arma «tus errores más repetidos» (la lista para repasar antes de entregar)
ERROR_TAGS = ['spelling', 'verb_form', 'verb_pattern', 'preposition', 'article', 'punctuation', 'register',
              'word_choice', 'structure', 'task', 'other']
TAG_HELP = ('error type: spelling = typos/spelling/capitals; verb_form = tense or verb form (irregular past, 3rd person -s,'
            ' perfect tenses); verb_pattern = to-infinitive/-ing/bare infinitive after verbs and for purpose; preposition;'
            ' article; punctuation = comma splices, run-on sentences, missing full stops, linking words misused; register ='
            ' formality, contractions, greetings/closings, tone; word_choice = wrong word, false friend, collocation;'
            ' structure = word order or sentence that does not hold together; task = content missing or off-task; other')

PART_SCHEMA = {
    'type': 'object',
    'properties': {
        'part': {'type': 'integer'},
        'score': {'type': 'integer', 'description': 'band on the official Aptis scale for this part'},
        'cefr': {'type': 'string', 'description': 'CEFR level the performance on this part shows: A1/A2/B1/B2/C1/C2'},
        'comment_es': {'type': 'string', 'description': '2-4 sentences in Spanish: why this band, what is missing for the next one'},
        'corrections': {
            'type': 'array', 'maxItems': 8,
            'items': {'type': 'object', 'properties': {
                'original': {'type': 'string'}, 'corrected': {'type': 'string'},
                'why_es': {'type': 'string', 'description': 'one short line in Spanish'},
                'tag': {'type': 'string', 'enum': ERROR_TAGS, 'description': TAG_HELP}},
                'required': ['original', 'corrected', 'why_es', 'tag']}},
        'improved': {'type': 'string', 'description': "the candidate's own answer rewritten ONE band higher (for parts 1-3: the band-5 version; for part 4: a solid band-4/5 B2+ version), keeping their ideas and the task's length limits, natural rather than showy"},
    },
    'required': ['part', 'score', 'cefr', 'comment_es', 'corrections', 'improved'],
}
SCHEMA = {
    'type': 'object',
    'properties': {
        'parts': {'type': 'array', 'items': PART_SCHEMA},
        'summary_es': {'type': 'string', 'description': (
            '2-3 sentences in Spanish: which parts reach the band the target level needs and which part is holding the candidate back,'
            ' and why. Do NOT state an overall CEFR level or overall score: the platform computes it from your bands'
            ' with its own conversion and shows it next to your text, so any overall level you write may contradict it')},
        'priorities_es': {'type': 'array', 'maxItems': 3, 'items': {'type': 'string'},
                          'description': 'the 1-3 most impactful things to fix before the exam, in Spanish, concrete'},
        'vocab': {'type': 'array', 'maxItems': 8, 'items': {'type': 'string'},
                  'description': 'useful words or chunks at or above the target level that the candidate could have used here'},
    },
    'required': ['parts', 'summary_es', 'priorities_es', 'vocab'],
}


def prev_block(inp):
    prev = inp.get('prev_priorities') or []
    if not prev:
        return ''
    lines = '\n'.join(f'- {x}' for x in prev)
    return ('\n\n# What this candidate was told to fix last time\n' + lines +
            '\nIn summary_es, say briefly (one sentence) whether these are now fixed or still happening.')


def claude_bin():
    """El CLI de Claude Code, o un error claro si no está (lo verás en «la corrección falló», con Reintentar)."""
    if not (Path(CLAUDE).is_file() or shutil.which(CLAUDE)):
        raise RuntimeError(f'no encuentro el CLI de Claude Code ({CLAUDE}): instálalo e inicia sesión, '
                           'o indica su ruta en APTIS_CLAUDE (ver README > Grading)')
    return CLAUDE


def call_claude(prompt, model, schema=None, system=None, effort='medium', timeout=420):
    cmd = [claude_bin(), '-p', '--restricted', '--tools', '', '--strict-mcp-config', '--no-session-persistence',
           '--model', model, '--effort', effort, '--output-format', 'json',
           '--json-schema', json.dumps(schema or SCHEMA), '--system-prompt', system or system_prompt()]
    env = dict(os.environ)
    env.setdefault('HOME', str(Path.home()))
    p = subprocess.run(cmd, input=prompt, capture_output=True, text=True, timeout=timeout, cwd=CWD, env=env)
    if p.returncode != 0:
        raise RuntimeError(f'claude salió con {p.returncode}: {(p.stderr or p.stdout)[-600:]}')
    out = json.loads(p.stdout)
    if out.get('is_error'):
        raise RuntimeError(f"claude: {str(out.get('result'))[:600]}")
    res = out.get('structured_output')
    if not res:
        res = json.loads(out.get('result') or '{}')
    res['_model'] = list((out.get('modelUsage') or {}).keys())
    res['_secs'] = round((out.get('duration_ms') or 0) / 1000)
    return res


def ask(prompt):
    try:
        return call_claude(prompt, MODEL)
    except Exception as e:  # noqa: BLE001 — segundo intento con el modelo de respaldo
        time.sleep(2)
        res = call_claude(prompt, FALLBACK)
        res['_fallback'] = f'{type(e).__name__}: {str(e)[:200]}'
        return res


def finalize(component, res, parts, sc):
    """Bandas → escala 0-50 → CEFR, con los máximos oficiales de cada parte."""
    maxes = {int(k): v for k, v in sc['rating'][component].items()}
    bands = {}
    for p in res.get('parts', []):
        n = int(p.get('part', 0))
        if n not in maxes or n not in parts:
            continue
        p['max'] = maxes[n]
        # calibración contra actuaciones con nivel oficial (calib/, scoring.json > calibration)
        shift = int(sc.get('calibration', {}).get(f'{component}_band_shift', 0))
        p['model_score'] = int(p.get('score', 0))
        p['score'] = max(0, min(p['model_score'] + (shift if p['model_score'] > 0 else 0), maxes[n]))
        bands[str(n)] = {'score': p['score'], 'max': maxes[n], 'cefr': p.get('cefr')}
    res['parts'] = sorted([p for p in res.get('parts', []) if str(p.get('part')) in bands], key=lambda p: p['part'])
    res['bands'] = bands
    res['raw'] = sum(b['score'] for b in bands.values())
    res['max'] = sum(b['max'] for b in bands.values())
    if sorted(parts) == sorted(maxes):
        # conversión a 0-50 (estimada): cada parte pesa según su nivel, la 4 la que más
        w = {int(k): v for k, v in sc.get('rating_weights', {}).get(component, {}).items()}
        tot = sum(w.get(n, 1) for n in maxes)
        res['scale'] = round(50 * sum(bands[str(n)]['score'] / maxes[n] * w.get(n, 1) for n in maxes) / tot)
        cuts = sc['cuts'][component]
        lv = 'A0'
        for k in ('A1', 'A2', 'B1', 'B2', 'C1'):
            if k in cuts and res['scale'] >= cuts[k]:
                lv = k
        res['cefr'] = lv
    else:
        res['scale'] = None
        res['cefr'] = res['parts'][0]['cefr'] if len(res['parts']) == 1 else None
    # nivel MCER de cada parte calculado de la banda (no del modelo) y banda que pide el nivel objetivo en la destreza
    order = ['A0', 'A1', 'A2', 'B1', 'B2', 'C1', 'C2']
    for p in res['parts']:
        tl = sc.get('task_level', {}).get(component, {}).get(str(p['part']))
        if tl:
            i = order.index(tl)
            b = p['score']
            if p['max'] == 3:   # Writing 1 (0-3): 3 = por encima de A1
                p['cefr'] = ['A0', 'A1', 'A1', 'A2'][b]
            else:
                p['cefr'] = order[max(i - 2, 0)] if b == 0 else order[max(i - 1, 0)] if b <= 2 else tl if b <= 4 \
                    else order[min(i + (b - 4), len(order) - 1)]
        p['target_band'] = sc.get('target_bands', {}).get(component, {}).get(str(p['part']))
    if res['scale'] is None and len(res['parts']) == 1:
        # una parte suelta: el nivel de la insignia es el calculado de la banda (antes, el que decía el modelo, y un
        # 4/5 en P2 salía «B2» en grande con «A2» en la parte)
        res['cefr'] = res['parts'][0]['cefr']
    return res


# ---------------------------------------------------------------- writing
def grade_writing(inp):
    s = load_set('writing', inp['ref'])
    r = inp['responses']
    parts = inp.get('parts') or [1, 2, 3, 4]
    rub = rubric('writing.md')
    blocks = []
    if 1 in parts:
        qa = '\n'.join(f'  Q{i + 1}: {q}\n  A{i + 1}: {a!r}' for i, (q, a) in enumerate(zip(s['p1']['questions'], r.get('p1', []))))
        blocks.append(f"## Part 1 (word-level writing)\nContext: {s['p1']['context']}\n{qa}")
    if 2 in parts:
        blocks.append(f"## Part 2 (short text, 20-30 words)\nContext: {s['p2']['context']}\nQuestion: {s['p2']['question']}\n"
                      f"Answer ({wc(r.get('p2'))} words):\n{r.get('p2', '')}")
    if 3 in parts:
        qa = '\n'.join(f"  {m['who']}: {m['text']}\n  Candidate ({wc(a)} words): {a}"
                       for m, a in zip(s['p3']['messages'], r.get('p3', [])))
        blocks.append(f"## Part 3 (three chat responses, 30-40 words each)\nContext: {s['p3']['context']}\n{qa}")
    if 4 in parts:
        p4 = r.get('p4', {})
        blocks.append(f"## Part 4 (informal about 50 words + formal 120-150 words)\nMessage received ({s['p4']['from']}):\n{s['p4']['message']}\n\n"
                      f"Task A: {s['p4']['informal']}\nCandidate ({wc(p4.get('informal'))} words):\n{p4.get('informal', '')}\n\n"
                      f"Task B: {s['p4']['formal']}\nCandidate ({wc(p4.get('formal'))} words):\n{p4.get('formal', '')}")
    timing = ''
    if inp.get('duration_s'):
        timing = f"\nThe candidate used {round(inp['duration_s'] / 60)} min" + (' and ran out of time' if inp.get('timeout') else '') + '.'
    prompt = (f"# Official Aptis Writing rating scales and guidance\n{rub}\n\n{anchors_block('writing')}"
              f"# Task set: {s.get('title', s['id'])}{timing}\n\n" + '\n\n'.join(blocks) +
              prev_block(inp) +
              f"\n\n# What to return\nRate ONLY these parts: {parts}. One object per part in `parts` (part number = Aptis part)."
              " Word counts are computed for you; apply the scale's guidance on length. In Part 4 the `improved` field contains"
              " both emails separated by a line with '---'. Corrections: the most useful ones first (grammar, vocabulary,"
              " register), quoting the candidate's exact words in `original`. If an answer is empty, band 0 and say so.")
    res = ask(prompt)
    return finalize('writing', res, parts, scoring())


# ---------------------------------------------------------------- speaking
def silent_result(parts):
    """Ni una palabra en ninguna respuesta: casi siempre es el micrófono. No se gasta una corrección."""
    sc = scoring()
    res = {'parts': [{'part': p, 'score': 0, 'cefr': 'A0', 'corrections': [], 'improved': '',
                      'comment_es': 'No se ha oído ninguna palabra en esta parte.'} for p in parts],
           'summary_es': 'No se ha oído nada en ninguna respuesta. Comprueba que el navegador tiene permiso de '
                         'micrófono y que el medidor se mueve al hablar antes de empezar.',
           'priorities_es': [], 'vocab': [], '_silent': True}
    return finalize('speaking', res, parts, sc)


def grade_speaking(inp):
    s = load_set('speaking', inp['ref'])
    parts = inp.get('parts') or [1, 2, 3, 4]
    recs = inp.get('recordings', [])
    if not any((r.get('transcript') or '').strip() and r.get('status') == 'done' for r in recs):
        failed = [r['transcript'] for r in recs if r.get('status') == 'error' and (r.get('transcript') or '').startswith('ERROR')]
        if failed:   # no es silencio: no se pudo transcribir (p. ej. falta faster-whisper)
            raise RuntimeError('no se pudo transcribir el audio: ' + failed[0].removeprefix('ERROR').strip())
        return silent_result(parts)
    rub = rubric('speaking.md')
    blocks = []
    for p in parts:
        P = s[f'p{p}']
        lines = [f"## Part {p}"]
        if P.get('photo'):
            lines.append(f"Photo shown: {P['photo'].get('desc') or P['photo'].get('alt')}")
        for k, ph in enumerate(P.get('photos') or []):
            lines.append(f"Photo {k + 1} shown: {ph.get('desc') or ph.get('alt')}")
        if p == 4:
            lines.append('Questions (answered together in one 2-minute turn after 1 minute of preparation):')
            lines += [f'  - {q}' for q in P['questions']]
            qs = [(0, 'all three questions')]
        else:
            qs = list(enumerate(P['questions']))
        for qi, q in qs:
            rec = next((x for x in recs if x['part'] == p and x['q'] == qi), None)
            if p != 4:
                lines.append(f'Q{qi + 1}: {q}')
            if not rec or rec.get('status') != 'done':
                lines.append('  (no recording / transcription failed)')
                continue
            m = json.loads(rec['metrics']) if isinstance(rec.get('metrics'), str) else (rec.get('metrics') or {})
            lines.append(f"  Transcript: {rec.get('transcript') or '(silence)'}")
            lines.append(f"  Timing: spoke {m.get('speech_span')}s of the {m.get('limit')}s available "
                         f"(used {round(100 * (m.get('used_ratio') or 0))}%), {m.get('wpm')} words/min, "
                         f"{m.get('pauses_2s')} pauses ≥2s, longest pause {m.get('longest_pause')}s, "
                         f"first word at {m.get('first_word_at')}s, fillers detected {m.get('fillers')}.")
            if m.get('unclear'):
                lines.append(f"  Words the recogniser was unsure about (weak hint of unclear pronunciation): {', '.join(m['unclear'])}")
        blocks.append('\n'.join(lines))
    prompt = (f"# Official Aptis Speaking rating scales and guidance\n{rub}\n\n{anchors_block('speaking')}"
              f"# Task set: {s.get('title', s['id'])}\n"
              "You only have an automatic transcript (Whisper) plus timing metrics, not the audio. Whisper tends to clean up"
              " speech (it may drop some fillers or fix small slips), so judge grammar and vocabulary from the transcript but"
              " treat pronunciation as unknown unless the hints are strong; judge fluency mainly from the timing metrics."
              " In the comment say explicitly if the candidate wasted time (Aptis rewards using most of the time)."
              " Part 2/3 photo descriptions are given so you can check relevance.\n\n" + '\n\n'.join(blocks) +
              prev_block(inp) +
              f"\n\n# What to return\nRate ONLY these parts: {parts}. One object per part. `improved` = what the candidate"
              " could have said at C1 for that part (for parts with several questions, one short paragraph per question,"
              " each prefixed with Q1/Q2/Q3), natural spoken English, fitting the time limit.")
    res = ask(prompt)
    return finalize('speaking', res, parts, scoring())


# ---------------------------------------------------------------- calibración (build/calib.py)
LEVEL_SCHEMA = {
    'type': 'object',
    'properties': {
        'band': {'type': 'integer', 'description': '0-6 on the B2-target Aptis scale: 0 = A2 or below, 1 = B1.1, 2 = B1.2, 3 = B2.1, 4 = B2.2, 5 = C1, 6 = C2'},
        'why': {'type': 'string', 'description': 'one or two sentences in English'},
    },
    'required': ['band', 'why'],
}
BAND_TO_LEVEL = {0: 2.0, 1: 3.0, 2: 3.5, 3: 4.0, 4: 4.5, 5: 5.0, 6: 6.0}


def anchors_block(component):
    """Respuestas de referencia con nivel conocido (calib/anchors.json) que fijan la escala al corrector."""
    f = ROOT / 'calib' / 'anchors.json'
    if not f.exists():
        return ''
    items = [a for a in json.loads(f.read_text()) if a['kind'] == component]
    if not items:
        return ''
    out = ['# Calibration anchors: expert-rated performances (use them to fix the level of the scale)']
    for a in items:
        out.append(f"## Anchor rated {a['ref']} — {a['task_type']}\nTask: {a['prompt'][:400]}\nPerformance:\n{a['text']}\n"
                   f"Why: {a.get('why', '')}")
    return '\n\n'.join(out) + '\n\n'


def rate_level(kind, task_type, prompt_text, text, model=None, metrics=None):
    """Nivel de UNA actuación en la escala de la tarea B2 de Aptis (para calibrar contra muestras de referencia)."""
    rub = rubric('writing.md' if kind == 'writing' else 'speaking.md')
    task = 'Writing Task 4' if kind == 'writing' else 'Speaking Task 4'
    extra = ('' if kind == 'writing' else
             'You only have a transcript (no audio): judge pronunciation as unknown and fluency only from what the '
             'transcript shows (hesitation markers, false starts, length).\n')
    if metrics:
        extra += ('The transcript comes from automatic speech recognition (Whisper), which tidies speech; judge fluency '
                  f'mainly from these timing metrics: {metrics}.\n')
    p = (f"# Official Aptis rating scales\n{rub}\n\n{anchors_block(kind)}"
         f"# Performance to rate\nTask type: {task_type}\nTask: {prompt_text}\n\n{text}\n\n"
         f"# What to return\n{extra}This performance is a single {task_type}, not the full Aptis task, so ignore "
         f"the 'two registers' requirement. Rate the LANGUAGE LEVEL it demonstrates using the {task} descriptors "
         "(grammatical range and accuracy, vocabulary range and accuracy, cohesion, task fulfilment for this task): "
         "band 0 = A2 or below, 1 = B1.1, 2 = B1.2, 3 = B2.1, 4 = B2.2, 5 = C1, 6 = C2.")
    return call_claude(p, model or MODEL, LEVEL_SCHEMA)


# ---------------------------------------------------------------- por qué tu respuesta no (ejercicios cerrados)
EXPLAIN_SCHEMA = {
    'type': 'object',
    'properties': {
        'why_wrong_es': {'type': 'string', 'description': "why the candidate's answer does not fit HERE (1-3 sentences, Spanish from Spain); if it is a classic Spanish-speaker trap, say so"},
        'why_right_es': {'type': 'string', 'description': 'why the correct answer fits (1-2 sentences, Spanish), quoting the key words of the sentence/text/transcript that decide it'},
        'tip_es': {'type': 'string', 'description': 'optional one-line rule or trick to avoid this mistake next time (Spanish); empty if nothing useful'},
    },
    'required': ['why_wrong_es', 'why_right_es', 'tip_es'],
}
EXPLAIN_SYSTEM = """You are a patient, precise English teacher for a Spanish-speaking adult preparing the Aptis ESOL exam
(target {level}). The learner answered an exam item wrongly. Explain in Spanish (Spain), concretely and briefly, why THEIR
answer is wrong in this exact context and why the key is right. Quote the deciding words. Never contradict the answer
key. Return only JSON."""


def explain_item(ctx):
    p = ('# Item\n' + json.dumps(ctx, ensure_ascii=False, indent=1) +
         '\n\n# Task\nExplain why `given` (the learner\'s answer) is wrong and why `answer` (the key) is right.')
    res = call_claude(p, config.EXPLAIN_MODEL, EXPLAIN_SCHEMA, effort='low', timeout=90,
                      system=EXPLAIN_SYSTEM.format(level=scoring().get('target_level', 'B2')))
    res.pop('_model', None)
    res.pop('_secs', None)
    return res
