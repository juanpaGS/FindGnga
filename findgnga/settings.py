"""Ajustes del usuario (data/user/settings.json)."""

from __future__ import annotations

import os
from typing import Any

from . import storage

DEFAULTS: dict[str, Any] = {
    "serpapi_key": "",
    "providers": {"serpapi": True, "serpapi_amazon": True, "serpapi_ebay": False, "serpapi_idealo": True,
                  "chollometro": True,
                  "idealo": True, "stores": True, "watched": True, "aliexpress": True},
    "verify_top": 6,  # ofertas más baratas que se comprueban en la propia tienda (0 = no verificar)
    "resolve_links": 3,  # productos de Google Shopping cuya ficha se abre para tener el enlace directo (1 búsqueda c/u)
    "max_offer_age_days": 3,
    "serpapi_cache_hours": 12,  # una búsqueda igual en ese plazo no gasta consulta (con «Buscar ahora»: 1 h)
    "include_used": False,
    "targets": {},  # product_id -> precio objetivo (alerta)
    "alerts_auto_hours": 12,  # cada cuántas horas se comprueban solas las alertas con la app abierta (0 = nunca)
    "anthropic_key": "",  # opcional: reconocer los dispositivos de una foto del escritorio (Claude, visión)
    # opcional: API oficial de afiliados de AliExpress (alta gratuita); sin claves no se consulta
    "aliexpress_app_key": "",
    "aliexpress_app_secret": "",
    "aliexpress_tracking_id": "",
    "discover_days": 7,  # cada cuántos días se renueva el «catálogo vivo» de cada tipo (como mucho)
}
SECRETS = ("serpapi_key", "anthropic_key", "aliexpress_app_key", "aliexpress_app_secret")
ENV = {"serpapi_key": "SERPAPI_KEY", "anthropic_key": "ANTHROPIC_API_KEY",
       "aliexpress_app_key": "ALIEXPRESS_APP_KEY", "aliexpress_app_secret": "ALIEXPRESS_APP_SECRET"}


def get() -> dict[str, Any]:
    data = storage.read_user("settings", {})
    out = {**DEFAULTS, **data, "providers": {**DEFAULTS["providers"], **data.get("providers", {})}}
    for k, env in ENV.items():
        if not out[k] and os.environ.get(env):
            out[k] = os.environ[env]
    return out


def update(changes: dict[str, Any]) -> dict[str, Any]:
    current = storage.read_user("settings", {})
    current.update({k: v for k, v in changes.items() if k in DEFAULTS})
    storage.write_user("settings", current)
    return get()


def public(s: dict[str, Any]) -> dict[str, Any]:
    """Ajustes para la web: las claves nunca salen, sólo si están puestas y sus 4 últimas letras."""
    out = dict(s)
    for k in SECRETS:
        v = s.get(k) or ""
        out[k] = ""
        out[f"{k}_set"] = bool(v)
        out[f"{k}_hint"] = ("…" + v[-4:]) if len(v) > 8 else ""
    return out
