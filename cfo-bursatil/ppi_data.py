"""Lectura de cartera y precios desde la API de PPI (Portfolio Personal Inversiones)."""

from __future__ import annotations

import os
from datetime import datetime, timedelta

import yaml

# Mapeo del nombre de grupo que devuelve PPI en BalancesAndPositions al tipo de
# instrumento que espera MarketData. Se compara en minúsculas y por "contiene".
_TIPOS = [
    ("cedear", "CEDEARS"),
    ("accion", "ACCIONES"),
    ("acción", "ACCIONES"),
    ("bono", "BONOS"),
    ("letra", "LETRAS"),
    ("obligac", "ON"),
    ("negociable", "ON"),
]


def _tipo_instrumento(grupo: str) -> str | None:
    g = (grupo or "").lower()
    for clave, tipo in _TIPOS:
        if clave in g:
            return tipo
    return None  # FCI, cauciones, etc.: sin serie histórica


def _sma(valores: list[float], n: int) -> float | None:
    return round(sum(valores[-n:]) / n, 2) if len(valores) >= n else None


def _rsi(valores: list[float], n: int = 14) -> float | None:
    if len(valores) <= n:
        return None
    subas, bajas = 0.0, 0.0
    for a, b in zip(valores[-n - 1:-1], valores[-n:]):
        d = b - a
        subas += max(d, 0)
        bajas += max(-d, 0)
    if bajas == 0:
        return 100.0
    rs = subas / bajas
    return round(100 - 100 / (1 + rs), 1)


def _var(valores: list[float], dias: int) -> float | None:
    if len(valores) <= dias or not valores[-dias - 1]:
        return None
    return round((valores[-1] / valores[-dias - 1] - 1) * 100, 2)


def indicadores(precios: list[float]) -> dict:
    """Indicadores técnicos a partir de cierres diarios ordenados (antiguo -> reciente)."""
    if not precios:
        return {}
    ultimo = precios[-1]
    sma50, sma200 = _sma(precios, 50), _sma(precios, 200)
    return {
        "cierre_ultimo": ultimo,
        "var_1d_pct": _var(precios, 1),
        "var_5d_pct": _var(precios, 5),
        "var_21d_pct": _var(precios, 21),
        "var_252d_pct": _var(precios, 252),
        "sma50": sma50,
        "sma200": sma200,
        "sobre_sma50": None if sma50 is None else ultimo > sma50,
        "sobre_sma200": None if sma200 is None else ultimo > sma200,
        "rsi14": _rsi(precios),
        "max_52s": round(max(precios[-252:]), 2),
        "min_52s": round(min(precios[-252:]), 2),
    }


def cargar_costos() -> dict[str, float]:
    """Precio promedio de compra por ticker, desde el secret CARTERA_COSTOS (YAML o JSON)."""
    raw = os.environ.get("CARTERA_COSTOS", "").strip()
    if not raw:
        return {}
    data = yaml.safe_load(raw) or {}
    return {str(k).upper(): float(v) for k, v in data.items()}


def snapshot(config: dict) -> dict:
    """Devuelve la foto de la cartera: liquidez, posiciones con indicadores y pesos."""
    from ppi_client.ppi import PPI

    ppi = PPI(sandbox=False)
    ppi.account.login_api(os.environ["PPI_API_KEY"], os.environ["PPI_API_SECRET"])

    cuenta = os.environ.get("PPI_ACCOUNT") or config.get("ppi", {}).get("cuenta")
    if not cuenta:
        cuentas = ppi.account.get_accounts()
        cuenta = cuentas[0]["accountNumber"]

    liquidacion = config.get("ppi", {}).get("liquidacion", "A-24HS")
    balance = ppi.account.get_balance_and_positions(cuenta)
    costos = cargar_costos()

    liquidez = [
        {
            "moneda": d.get("name") or d.get("symbol"),
            "liquidacion": d.get("settlement"),
            "monto": d.get("amount"),
        }
        for d in balance.get("groupedAvailability", [])
    ]

    hoy = datetime.now()
    desde = hoy - timedelta(days=400)
    posiciones = []
    for grupo in balance.get("groupedInstruments", []):
        nombre_grupo = grupo.get("name", "")
        tipo = _tipo_instrumento(nombre_grupo)
        for ins in grupo.get("instruments", []):
            ticker = ins.get("ticker")
            pos = {
                "ticker": ticker,
                "descripcion": ins.get("description"),
                "grupo": nombre_grupo,
                "cantidad": ins.get("quantity"),
                "precio": ins.get("price"),
                "valuacion": ins.get("amount"),
                "moneda": ins.get("currency"),
            }
            costo = costos.get(str(ticker).upper())
            if costo and ins.get("price"):
                pos["precio_promedio_compra"] = costo
                pos["resultado_pct"] = round((ins["price"] / costo - 1) * 100, 2)
            if tipo:
                try:
                    serie = ppi.marketdata.search(
                        ticker, tipo, liquidacion,
                        desde.strftime("%Y-%m-%d"), hoy.strftime("%Y-%m-%d"),
                    ) or []
                    serie = sorted(serie, key=lambda r: r.get("date", ""))
                    precios = [float(r["price"]) for r in serie if r.get("price")]
                    pos["tecnico"] = indicadores(precios)
                except Exception as e:  # una serie que falla no debe frenar el informe
                    pos["tecnico_error"] = type(e).__name__
            posiciones.append(pos)

    total = sum(p["valuacion"] or 0 for p in posiciones)
    for p in posiciones:
        p["peso_pct"] = round((p["valuacion"] or 0) / total * 100, 2) if total else None

    feriados = {}
    try:
        feriados = {
            "feriado_local": bool(ppi.configuration.is_local_holiday()),
            "feriado_eeuu": bool(ppi.configuration.is_usa_holiday()),
        }
    except Exception:
        pass

    return {
        "fecha": hoy.strftime("%Y-%m-%d %H:%M"),
        "liquidez": liquidez,
        "valuacion_total_posiciones": round(total, 2),
        "posiciones": posiciones,
        **feriados,
    }
