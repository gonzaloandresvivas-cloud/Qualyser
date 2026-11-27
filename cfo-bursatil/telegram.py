"""Envío y recepción de mensajes por la Bot API de Telegram."""

from __future__ import annotations

import os
import re

import requests

API = "https://api.telegram.org/bot{token}/{method}"
LIMITE = 4000  # Telegram corta en 4096 caracteres por mensaje


def _call(method: str, **params):
    url = API.format(token=os.environ["TELEGRAM_BOT_TOKEN"], method=method)
    r = requests.post(url, json=params, timeout=60)
    return r


def _partir(texto: str, limite: int = LIMITE) -> list[str]:
    """Parte el texto en bloques <= limite, respetando párrafos y líneas."""
    partes, actual = [], ""
    for parrafo in texto.split("\n"):
        while len(parrafo) > limite:  # línea gigante: corte duro
            if actual:
                partes.append(actual)
                actual = ""
            partes.append(parrafo[:limite])
            parrafo = parrafo[limite:]
        candidato = f"{actual}\n{parrafo}" if actual else parrafo
        if len(candidato) > limite:
            partes.append(actual)
            actual = parrafo
        else:
            actual = candidato
    if actual.strip():
        partes.append(actual)
    return partes


def _sin_html(texto: str) -> str:
    texto = re.sub(r"<[^>]+>", "", texto)
    return texto.replace("&lt;", "<").replace("&gt;", ">").replace("&amp;", "&")


def enviar(texto: str, chat_id: str | None = None) -> None:
    chat_id = chat_id or os.environ["TELEGRAM_CHAT_ID"]
    for parte in _partir(texto):
        r = _call("sendMessage", chat_id=chat_id, text=parte,
                  parse_mode="HTML", disable_web_page_preview=True)
        if r.status_code == 400:  # HTML inválido: reenviar como texto plano
            r = _call("sendMessage", chat_id=chat_id, text=_sin_html(parte),
                      disable_web_page_preview=True)
        r.raise_for_status()


def escribiendo(chat_id: str | None = None) -> None:
    _call("sendChatAction", chat_id=chat_id or os.environ["TELEGRAM_CHAT_ID"], action="typing")


def mensajes_pendientes() -> list[dict]:
    """Lee los mensajes nuevos y los marca como leídos en Telegram.

    Se confirman antes de procesarlos, así un error no genera respuestas duplicadas
    en la siguiente corrida. Solo se devuelven mensajes del chat autorizado.
    """
    r = _call("getUpdates", timeout=0, allowed_updates=["message"])
    r.raise_for_status()
    updates = r.json().get("result", [])
    if not updates:
        return []
    _call("getUpdates", offset=updates[-1]["update_id"] + 1, timeout=0)

    autorizado = str(os.environ["TELEGRAM_CHAT_ID"])
    mensajes = []
    for u in updates:
        m = u.get("message") or {}
        if str(m.get("chat", {}).get("id")) == autorizado and m.get("text"):
            mensajes.append({"texto": m["text"].strip(), "fecha": m.get("date")})
    return mensajes
