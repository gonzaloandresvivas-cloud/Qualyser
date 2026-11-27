"""CFO Bursátil: informe diario y chat por Telegram sobre tu cartera en PPI.

Uso:
    python cfo.py reporte          # informe diario completo -> Telegram
    python cfo.py chat             # responde los mensajes pendientes del chat de Telegram
    python cfo.py reporte --demo   # usa una cartera de ejemplo (sin PPI) e imprime en pantalla
"""

from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import anthropic
import yaml

import telegram

AQUI = Path(__file__).parent
TZ = ZoneInfo("America/Argentina/Buenos_Aires")

SISTEMA = """Sos el CFO financiero bursátil personal del usuario, un inversor argentino que opera \
a través del broker PPI (Portfolio Personal Inversiones). Tu trabajo es relevar el mercado y \
decirle con claridad qué hacer con cada una de sus inversiones.

Principios:
- Basate en los datos de la cartera que te paso (vienen de la API de PPI) y en información de \
mercado actual que busques en la web. Nunca inventes precios, cifras ni noticias: si un dato no \
está, decilo.
- Cada recomendación por activo es una sola de: MANTENER, COMPRAR MÁS, REDUCIR, VENDER o VIGILAR, \
con el motivo en una o dos líneas, un nivel de stop/alerta y un objetivo de toma de ganancia.
- Respetá siempre el perfil y las reglas del inversor. Si una posición viola una regla, \
señalalo primero.
- Tené en cuenta la moneda de cada activo (pesos vs dólares, CEDEARs y tipo de cambio CCL) \
antes de comparar o sumar valores.
- Sé directo y concreto, sin relleno. Escribí en español rioplatense.
- No sos un asesor matriculado: el usuario decide y ejecuta; vos no operás.

Formato de salida (va directo a Telegram):
- Usá SOLO HTML de Telegram: <b>negrita</b>, <i>cursiva</i>, <code>código</code> y saltos de línea.
- Nada de Markdown (#, **, tablas con |). Escapá los signos < y > sueltos como &lt; y &gt;.
- Usá emojis con moderación para señalar: 🟢 comprar/mantener, 🟡 vigilar, 🔴 reducir/vender.
- Entregá solo el resultado final; no narres las búsquedas que hiciste."""

PEDIDO_INFORME = """Prepará el informe diario de hoy ({fecha}). Estructura:

1. <b>Mercado hoy</b>: lo más importante para mi cartera (índices, dólar, riesgo país, tasas, \
noticias y agenda del día). Máximo 8 líneas.
2. <b>Mi cartera</b>: valuación, liquidez y alertas de concentración o de reglas violadas.
3. <b>Qué hacer con cada activo</b>: una línea por posición con emoji, ticker, acción \
recomendada, motivo, stop y objetivo.
4. <b>Acciones concretas para hoy</b>: de 1 a 3 órdenes o tareas, en orden de prioridad \
(o "no hacer nada" si es lo correcto).
5. <b>Riesgos a vigilar esta semana</b>: 2 o 3 puntos.

Perfil y reglas del inversor:
{perfil}

Datos de la cartera (API de PPI):
{cartera}"""

PEDIDO_CHAT = """Pregunta del inversor por Telegram: {pregunta}

Respondé breve y al punto (máximo ~15 líneas), usando su cartera y buscando en la web si hace \
falta información de mercado actual. Fecha y hora: {fecha}.

Perfil y reglas del inversor:
{perfil}

Datos de la cartera (API de PPI):
{cartera}"""

AYUDA = """<b>CFO Bursátil</b> 📊
Escribime cualquier pregunta sobre tu cartera o el mercado, por ejemplo:
• <i>¿Conviene tomar ganancia en GGAL?</i>
• <i>Tengo 500 USD para invertir, ¿dónde los pongo?</i>
• <i>¿Cómo me afecta la suba del riesgo país?</i>

Comandos:
/reporte — informe completo ahora
/cartera — posiciones y pesos (sin análisis)
/ayuda — este mensaje

ℹ️ Reviso los mensajes cada 15 minutos."""


def cargar_config() -> dict:
    return yaml.safe_load((AQUI / "config.yml").read_text(encoding="utf-8"))


DIAS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]


def ahora() -> str:
    t = datetime.now(TZ)
    return f"{DIAS[t.weekday()]} {t:%d/%m/%Y %H:%M}"


def cartera(config: dict, demo: bool) -> dict:
    if demo:
        return json.loads((AQUI / "demo_cartera.json").read_text(encoding="utf-8"))
    import ppi_data
    return ppi_data.snapshot(config)


def perfil_texto(config: dict) -> str:
    return yaml.safe_dump(
        {k: config.get(k) for k in ("perfil", "reglas", "seguimiento")},
        allow_unicode=True, sort_keys=False,
    )


def preguntar_a_claude(pedido: str, config: dict, esfuerzo: str, busquedas: int) -> str:
    cfg = config.get("claude", {})
    client = anthropic.Anthropic()
    tools = [{
        "type": "web_search_20260209",
        "name": "web_search",
        "max_uses": busquedas,
        "user_location": {"type": "approximate", "country": "AR",
                          "timezone": "America/Argentina/Buenos_Aires"},
    }]
    messages = [{"role": "user", "content": pedido}]

    for _ in range(5):  # reanuda si el servidor pausa una búsqueda larga (pause_turn)
        with client.beta.messages.stream(
            model=cfg.get("modelo", "claude-opus-5-5"),
            max_tokens=32000,
            system=SISTEMA,
            thinking={"type": "adaptive"},
            output_config={"effort": esfuerzo},
            tools=tools,
            messages=messages,
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
        ) as stream:
            respuesta = stream.get_final_message()
        if respuesta.stop_reason != "pause_turn":
            break
        messages = [messages[0], {"role": "assistant", "content": respuesta.content}]

    if respuesta.stop_reason == "refusal":
        return "⚠️ No pude generar la respuesta esta vez. Probá reformular la pregunta."

    # Quedarse solo con el texto posterior a la última búsqueda (el resultado final).
    bloques = respuesta.content
    ultimo_tool = max(
        (i for i, b in enumerate(bloques) if b.type in ("server_tool_use", "web_search_tool_result")),
        default=-1,
    )
    texto = "".join(b.text for b in bloques[ultimo_tool + 1:] if b.type == "text").strip()
    if not texto:
        texto = "".join(b.text for b in bloques if b.type == "text").strip()
    return texto or "⚠️ La respuesta llegó vacía."


def resumen_cartera(datos: dict) -> str:
    lineas = [f"<b>Cartera al {datos.get('fecha')}</b>"]
    for p in sorted(datos.get("posiciones", []), key=lambda p: -(p.get("peso_pct") or 0)):
        res = p.get("resultado_pct")
        res_txt = f" | {res:+.1f}%" if res is not None else ""
        lineas.append(
            f"<code>{p['ticker']:<7}</code> {p.get('peso_pct') or 0:>5.1f}% "
            f"| {p.get('cantidad')} @ {p.get('precio')}{res_txt}"
        )
    for l in datos.get("liquidez", []):
        lineas.append(f"💵 {l.get('moneda')} ({l.get('liquidacion')}): {l.get('monto')}")
    return "\n".join(lineas)


def cmd_reporte(config: dict, demo: bool) -> None:
    datos = cartera(config, demo)
    if datos.get("feriado_local") and datos.get("feriado_eeuu"):
        print("Feriado en Argentina y EE.UU.: no se envía informe.")
        return
    pedido = PEDIDO_INFORME.format(
        fecha=ahora(), perfil=perfil_texto(config),
        cartera=json.dumps(datos, ensure_ascii=False, indent=1),
    )
    cfg = config.get("claude", {})
    informe = preguntar_a_claude(pedido, config, cfg.get("esfuerzo_informe", "high"),
                                 cfg.get("busquedas_web_informe", 8))
    encabezado = f"📊 <b>CFO Bursátil — {ahora()}</b>\n\n"
    if demo:
        print(encabezado + informe)
    else:
        telegram.enviar(encabezado + informe)
        print("Informe enviado.")  # sin datos de la cartera en el log (puede ser público)


def cmd_chat(config: dict, demo: bool) -> None:
    mensajes = telegram.mensajes_pendientes()
    print(f"Mensajes nuevos: {len(mensajes)}")
    if not mensajes:
        return
    datos = None
    cfg = config.get("claude", {})
    for m in mensajes:
        texto = m["texto"]
        comando = texto.split()[0].split("@")[0].lower() if texto.startswith("/") else None
        if comando in ("/start", "/ayuda", "/help"):
            telegram.enviar(AYUDA)
            continue
        telegram.escribiendo()
        datos = datos or cartera(config, demo)
        if comando == "/cartera":
            telegram.enviar(resumen_cartera(datos))
        elif comando == "/reporte":
            cmd_reporte(config, demo)
        else:
            pedido = PEDIDO_CHAT.format(
                pregunta=texto, fecha=ahora(), perfil=perfil_texto(config),
                cartera=json.dumps(datos, ensure_ascii=False, indent=1),
            )
            telegram.enviar(preguntar_a_claude(pedido, config, cfg.get("esfuerzo_chat", "medium"),
                                               cfg.get("busquedas_web_chat", 4)))


def main() -> None:
    args = sys.argv[1:]
    demo = "--demo" in args
    modo = next((a for a in args if not a.startswith("--")), "reporte")
    config = cargar_config()
    if modo == "reporte":
        cmd_reporte(config, demo)
    elif modo == "chat":
        cmd_chat(config, demo)
    else:
        sys.exit(f"Modo desconocido: {modo}. Usá 'reporte' o 'chat'.")


if __name__ == "__main__":
    main()
