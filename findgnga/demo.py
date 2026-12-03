"""Modo demo público (v1.0): enseñar FindGnga sin tus datos ni tus claves.

`python -m findgnga.cli demo` crea `data/demo/` con un escritorio de ejemplo, un historial de precios
INVENTADO a partir del precio orientativo del catálogo (tienda «demo», nunca una tienda real) y dos alertas,
y arranca la web con ``FINDGNGA_DEMO=1``. En modo demo la API no guarda claves ni busca en tiendas
(no gasta SerpApi ni Anthropic) y la web muestra un aviso permanente.
"""
from __future__ import annotations

import json
import os
import random
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from . import devices, storage

DEMO_DIR = storage.DATA_DIR / "demo"
STORE = "demo"
STORE_NAME = "Tienda de ejemplo (demo)"
DESK = [  # (tipo, modelo, posición x/z en m)
    ("laptop", "MacBook Air 13 M3", (-0.2, 0.05)),
    ("monitor", "Dell S2722QC", (0.0, -0.22)),
    ("mouse", "Logitech MX Master 3S", (0.32, 0.12)),
    ("keyboard", "Logitech MX Keys Mini", (0.05, 0.12)),
]
ALERTS = {"acc-logitech-mx-master-3s": 0.85, "acc-hyperx-cloud-iii": 0.9}  # alerta = fracción del precio orientativo
HISTORY = ("acc-logitech-mx-master-3s", "acc-hyperx-cloud-iii", "acc-webcam-c920", "acc-monitor-arm")
BLOCKED = {  # (método, prefijo de ruta) que en demo no se ejecutan
    ("PUT", "/api/settings"), ("POST", "/api/live/"), ("POST", "/api/offers"), ("POST", "/api/alerts/check"),
    ("POST", "/api/desk/photo"), ("POST", "/api/backup"), ("POST", "/api/shopcheck"),
    ("POST", "/api/discover"),
}


def enabled() -> bool:
    return os.environ.get("FINDGNGA_DEMO") == "1"


def blocked(method: str, path: str) -> bool:
    return enabled() and any(method == m and path.startswith(p) for m, p in BLOCKED)


def _ref(pid: str) -> float | None:
    from .providers import engine
    found = engine.find_product(pid)
    return float(found[0]["ref_price"]) if found and found[0].get("ref_price") else None


def build(today: datetime | None = None, seed: int = 7) -> dict[str, Any]:
    """Los ficheros de usuario de la demo (deterministas con `seed`)."""
    today = today or datetime.now().replace(hour=12, minute=0, second=0, microsecond=0)
    rnd = random.Random(seed)
    items = []
    for i, (t, model, (x, z)) in enumerate(DESK):
        card = devices.identify(t, model)
        items.append({"id": f"demo{i}", "type": t, "model": card.get("name") or model,
                      "catalog_id": card.get("catalog_id"), "specs": card.get("specs", {}),
                      "paid": None, "color": None, "pos": {"x": x, "z": z, "rot": 0.0}, "dims": None, "orient": None})
    history = []
    for pid in HISTORY:
        ref = _ref(pid)
        if not ref:
            continue
        price = ref * rnd.uniform(1.0, 1.08)
        for d in range(20, -1, -2):
            price = max(ref * 0.78, min(ref * 1.12, price * rnd.uniform(0.95, 1.03)))
            history.append({"product_id": pid, "store": STORE, "price": round(price, 2),
                            "date": (today - timedelta(days=d)).isoformat(timespec="seconds")})
    targets = {pid: round(ref * f, 2) for pid, f in ALERTS.items() if (ref := _ref(pid))}
    return {
        "desk": {"items": items, "style": {}},
        "price_history": history,
        "settings": {"targets": targets, "alerts_auto_hours": 0,
                     "providers": {k: False for k in ("serpapi", "serpapi_amazon", "serpapi_ebay", "serpapi_idealo",
                                                      "chollometro", "idealo", "stores", "watched")}},
        "offers": [], "promos": [], "feedback": {"like": ["acc-logitech-mx-keys-mini"], "hide": []},
    }


def seed(path: Path = DEMO_DIR) -> Path:
    """Escribe (o rehace) la carpeta de la demo."""
    path.mkdir(parents=True, exist_ok=True)
    for old in path.glob("*.json"):
        old.unlink()
    for name, data in build().items():
        (path / f"{name}.json").write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return path
