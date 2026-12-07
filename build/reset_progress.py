#!/usr/bin/env python3
"""Borra TODO el progreso (intentos, correcciones, grabaciones y el estado del mazo) y vuelve a sembrar el mazo.

Antes guarda una copia de la base de datos en state/backups/. Úsalo para limpiar pruebas o para empezar de cero.

  build/reset_progress.py
"""
import datetime as dt
import shutil
import sqlite3
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'server'))
import config  # noqa: E402

if not config.DB_PATH.exists():
    sys.exit(f'no hay base de datos en {config.DB_PATH}: nada que borrar')
if input('¿Borrar todo el progreso? (escribe BORRAR) ').strip() != 'BORRAR':
    sys.exit('nada borrado')
backups = config.DB_PATH.parent / 'backups'
backups.mkdir(exist_ok=True)
copy = backups / f'antes-de-reset-{dt.datetime.now():%Y%m%d-%H%M%S}.sqlite'
with sqlite3.connect(config.DB_PATH) as src, sqlite3.connect(copy) as dst:
    src.backup(dst)
print(f'copia guardada en {copy}', flush=True)
con = sqlite3.connect(config.DB_PATH)
con.executescript('DELETE FROM attempts; DELETE FROM jobs; DELETE FROM recordings; DELETE FROM srs; DELETE FROM kv;')
con.commit()
con.execute('VACUUM')
con.close()
shutil.rmtree(config.STATE / 'recordings', ignore_errors=True)
(config.STATE / 'recordings').mkdir(parents=True, exist_ok=True)
subprocess.run([config.PYTHON, str(ROOT / 'build' / 'build.py'), '--no-tts'], check=True)
