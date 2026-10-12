#!/usr/bin/env python3
"""Pone tipo (grader.ERROR_TAGS) a las correcciones hechas antes de que el corrector lo diera, para «tus errores
más repetidos». Solo AÑADE filas kv `tags:<job>` = {"<parte>:<i>": tipo}; no toca intentos ni correcciones.

  venv/bin/python build/tag_mistakes.py [--db RUTA] [--dry]
"""
import json
import sqlite3
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'server'))
import grader  # noqa: E402

SCHEMA = {'type': 'object', 'properties': {'tags': {'type': 'array', 'items': {
    'type': 'object', 'properties': {'id': {'type': 'string'}, 'tag': {'type': 'string', 'enum': grader.ERROR_TAGS}},
    'required': ['id', 'tag']}}}, 'required': ['tags']}
SYSTEM = ('You classify corrections of a Spanish learner\'s English (Aptis exam). For each item return its error type. '
          + grader.TAG_HELP + '. Return only the JSON requested.')


def classify(items):
    cmd = [grader.claude_bin(), '-p', '--restricted', '--tools', '', '--strict-mcp-config', '--no-session-persistence',
           '--model', 'sonnet', '--effort', 'low', '--output-format', 'json',
           '--json-schema', json.dumps(SCHEMA), '--system-prompt', SYSTEM]
    r = subprocess.run(cmd, input=json.dumps(items, ensure_ascii=False, indent=1), capture_output=True, text=True,
                       timeout=180, cwd=grader.CWD)
    if r.returncode != 0:
        raise RuntimeError((r.stderr or r.stdout)[-400:])
    out = json.loads(r.stdout)
    res = out.get('structured_output') or json.loads(out.get('result') or '{}')
    return {t['id']: t['tag'] for t in res.get('tags', [])}


def main():
    db = sys.argv[sys.argv.index('--db') + 1] if '--db' in sys.argv else str(grader.config.DB_PATH)
    con = sqlite3.connect(db, timeout=30)
    con.row_factory = sqlite3.Row
    for job in con.execute("SELECT id, result FROM jobs WHERE status='done' ORDER BY ts").fetchall():
        if con.execute('SELECT 1 FROM kv WHERE k=?', (f"tags:{job['id']}",)).fetchone():
            continue
        res = json.loads(job['result'] or '{}')
        items = [{'id': f"{p.get('part')}:{i}", 'original': c.get('original'), 'corrected': c.get('corrected'),
                  'why_es': c.get('why_es')}
                 for p in res.get('parts', []) for i, c in enumerate(p.get('corrections') or []) if not c.get('tag')]
        if not items:
            continue
        tags = classify(items)
        print(job['id'], len(items), 'correcciones →', json.dumps(tags))
        if '--dry' not in sys.argv:
            with con:
                con.execute('INSERT OR REPLACE INTO kv(k, v) VALUES(?, ?)', (f"tags:{job['id']}", json.dumps(tags)))


if __name__ == '__main__':
    main()
