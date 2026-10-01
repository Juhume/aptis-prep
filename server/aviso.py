#!/usr/bin/env python3
"""Aviso diario por Telegram con la tarea del día (opcional).

Lo lanza un timer (plantilla en deploy/systemd/aptis-aviso.timer, a la hora que quieras). Fuera del plan (antes del
día de inicio o después del examen) no manda nada. Necesita el servidor en marcha y, en el entorno o en .env:

  TELEGRAM_BOT_TOKEN   el token de tu bot (te lo da @BotFather)
  TELEGRAM_CHAT_ID     el chat al que se manda (escríbele algo a tu bot y míralo en getUpdates)
  APTIS_PUBLIC_URL     opcional: la URL de la app, para el botón «Abrir»

  aviso.py            manda el aviso de hoy
  aviso.py --dry      lo imprime sin mandarlo
"""
import datetime as dt
import html
import json
import sys
import urllib.parse
import urllib.request

import config

_HOST = '127.0.0.1' if config.HOST in ('', '0.0.0.0', '::') else config.HOST
API = f'http://{_HOST}:{config.PORT}/api/state'
NAMES = {'reading': 'Reading', 'listening': 'Listening', 'writing': 'Writing', 'speaking': 'Speaking'}


def state():
    with urllib.request.urlopen(API, timeout=20) as r:
        return json.load(r)


def veredicto(w):
    """Lo mismo que el titular de Hoy (www/js/views/today.js > verdict)."""
    lv = w.get('level', 'B2')
    if w['status'] == 'below':
        return f"le {'falta' if w['to_target'] == 1 else 'faltan'} {w['to_target']} para {lv}"
    return f'{lv} con margen' if w['status'] == 'margin' else f'{lv} justo, sin margen'


def mensaje(st):
    hoy = dt.date.fromisoformat(st['today']['date'])
    dias = (config.EXAM_DAY - hoy).days
    e = html.escape
    if dias == 0:
        return (f'<b>Hoy es el examen</b> ({config.EXAM_TIME}).\n\n'
                '• Llega 30 minutos antes a la sede que te indicaron.\n'
                '• Lleva el documento de identidad ORIGINAL con el que te inscribiste.\n'
                '• Sin reloj ni móvil; solo agua en una botella sin etiqueta.\n'
                '• Calienta la voz 10 min en inglés de camino: el Speaking suele ir primero.\n\n'
                'Mucha suerte. 💪')
    cab = f"<b>Aptis · {'mañana es el examen' if dias == 1 else f'faltan {dias} días'}</b>\n{e(st['today']['title'])}"
    lineas = []
    for it in st['today']['items']:
        # ✓ hecho · ○ por hacer · • lectura (guía, revisión: no se registra)
        mark = '•' if it['done'] is None else '✓' if it['done'] else '○'
        sub = f" — {e(it['sub'])}" if it.get('sub') else ''
        flex = ' (tu punto débil)' if it.get('flex') else ''
        n = f" ({st['srs_due']} tarjetas)" if it['href'] == 'repaso' and st.get('srs_due') and not it['done'] else ''
        lineas.append(f"{mark} {e(it['title'])}{n}{sub}{flex} · {it['min']}′")
    for it in st.get('pending') or []:
        cuando = 'de ayer' if it['from'] == 'ayer' else it['from']
        lineas.append(f"○ {e(it['title'])} — pendiente {e(cuando)} · {it['min']}′")
    extra = []
    w = st.get('worst')
    if w:
        extra.append(f"{NAMES[w['c']]} es tu peor destreza: {w['scale']}/50 ({w['cefr']}), {veredicto(w)}"
                     + ('' if w['complete'] else ' (de las hechas)'))
    if dias in (7, 5):
        extra.append('¿Sabes ya la sede y la hora del examen? Suele llegar por email unos días antes.')
    if st.get('streak', 0) > 2:
        extra.append(f"Racha: {st['streak']} días seguidos")
    return '\n'.join([cab, ''] + lineas + ([''] + extra if extra else []))


def enviar(texto):
    token, chat = config.env('TELEGRAM_BOT_TOKEN'), config.env('TELEGRAM_CHAT_ID')
    if not token or not chat:
        sys.exit('faltan TELEGRAM_BOT_TOKEN y/o TELEGRAM_CHAT_ID (en el entorno o en .env): ver .env.example')
    data = {'chat_id': chat, 'text': texto, 'parse_mode': 'HTML', 'disable_web_page_preview': 'true'}
    url = config.env('APTIS_PUBLIC_URL')
    if url:
        data['reply_markup'] = json.dumps({'inline_keyboard': [[{'text': 'Abrir Aptis', 'url': url}]]})
    req = urllib.request.Request(f'https://api.telegram.org/bot{token}/sendMessage',
                                 data=urllib.parse.urlencode(data).encode())
    with urllib.request.urlopen(req, timeout=20) as r:
        res = json.load(r)
    if not res.get('ok'):
        raise RuntimeError(res)


if __name__ == '__main__':
    hoy = dt.datetime.now(config.TZ).date()
    if not config.START_DAY <= hoy <= config.EXAM_DAY:
        print(f'fuera del plan ({config.START_DAY} → {config.EXAM_DAY}): no se manda nada')
        sys.exit(0)
    texto = mensaje(state())
    if '--dry' in sys.argv:
        print(texto)
    else:
        enviar(texto)
        print('enviado')
