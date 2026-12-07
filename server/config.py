"""Configuración de la plataforma: variables de entorno, con un `.env` opcional en la raíz del repo.

Todas las variables, sus valores por defecto y para qué sirven están en `.env.example` (y en el README).
Lo que ya venga del entorno manda sobre el `.env`.

Las fechas del plan: APTIS_EXAM_DATE y APTIS_START_DATE. Si no se configuran, el primer arranque fija
un plan de 4 semanas desde ese día y lo guarda en `state/dates.json`, para que no se mueva cada día.
"""
import datetime as dt
import json
import os
import shutil
import sys
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent


def _load_dotenv(path=ROOT / '.env'):
    """Una variable por línea (`CLAVE=valor`; `#` comenta). No pisa las que ya están en el entorno."""
    try:
        lines = path.read_text().splitlines()
    except OSError:
        return
    for line in lines:
        line = line.strip()
        if not line or line.startswith('#') or '=' not in line:
            continue
        k, v = line.split('=', 1)
        v = v.strip()
        if len(v) >= 2 and v[0] == v[-1] and v[0] in '"\'':
            v = v[1:-1]
        os.environ.setdefault(k.strip(), v)


_load_dotenv()


def env(key, default=None):
    v = os.environ.get(key, '').strip()
    return v if v else default


def path(key, default):
    """Una ruta de configuración: las relativas, respecto a la raíz del repo (no al directorio desde el que se lanza)."""
    p = Path(env(key, default)).expanduser()
    return p if p.is_absolute() else ROOT / p


# ------------------------------------------------------------------ rutas y servidor
STATE = path('APTIS_STATE', 'state')                         # BD, grabaciones, copias de seguridad
DB_PATH = path('APTIS_DB', STATE / 'aptis.sqlite')           # APTIS_DB: p. ej. una copia para pruebas
MODELS = path('APTIS_MODELS', 'models')                      # Kokoro (TTS)
HOST = env('APTIS_HOST', '127.0.0.1')
PORT = int(env('APTIS_PORT', '8933'))
TZ = ZoneInfo(env('APTIS_TZ', 'Europe/Madrid'))
_venv = ROOT / 'venv' / 'bin' / 'python'
PYTHON = str(path('APTIS_PYTHON', _venv if _venv.exists() else sys.executable))   # para transcribir y generar audio

# ------------------------------------------------------------------ corrector (Claude Code CLI)
CLAUDE = env('APTIS_CLAUDE', shutil.which('claude') or str(Path.home() / '.local' / 'bin' / 'claude'))
MODEL = env('APTIS_MODEL', 'opus')
FALLBACK = env('APTIS_MODEL_FALLBACK', 'sonnet')
EXPLAIN_MODEL = env('APTIS_EXPLAIN_MODEL', 'sonnet')   # «por qué tu respuesta no» en los ejercicios cerrados

# ------------------------------------------------------------------ examen
EXAM_TIME = env('APTIS_EXAM_TIME', '09:00')   # hora de inicio (cuenta atrás y aviso del día del examen)
try:
    dt.time.fromisoformat(EXAM_TIME)
except ValueError:
    raise SystemExit(f'aptis: APTIS_EXAM_TIME no válida ({EXAM_TIME!r}); usa HH:MM, p. ej. 09:00') from None


def _plan_dates():
    """(inicio, examen). Lo que no se configure sale de state/dates.json o, la primera vez, de hoy + 4 semanas."""
    f = STATE / 'dates.json'
    try:
        saved = json.loads(f.read_text())
    except (OSError, ValueError):
        saved = {}
    start, exam = env('APTIS_START_DATE'), env('APTIS_EXAM_DATE')
    if not (start and exam):
        auto = dict(saved)
        auto.setdefault('start', dt.datetime.now(TZ).date().isoformat())
        auto.setdefault('exam', (dt.date.fromisoformat(start or auto['start']) + dt.timedelta(days=28)).isoformat())
        if auto != saved:
            STATE.mkdir(parents=True, exist_ok=True)
            f.write_text(json.dumps(auto, indent=1) + '\n')
            print(f'aptis: sin APTIS_EXAM_DATE/APTIS_START_DATE, uso {auto} (guardado en {f}; '
                  'configúralas en .env para cambiarlas)', file=sys.stderr)
        start, exam = start or auto['start'], exam or auto['exam']
    try:
        start, exam = dt.date.fromisoformat(start), dt.date.fromisoformat(exam)
    except ValueError as e:
        raise SystemExit(f'aptis: fecha no válida ({e}); usa AAAA-MM-DD en APTIS_START_DATE y APTIS_EXAM_DATE')
    if start >= exam:
        raise SystemExit(f'aptis: el plan empieza ({start}) después del examen ({exam}): revisa APTIS_START_DATE')
    return start, exam


START_DAY, EXAM_DAY = _plan_dates()
