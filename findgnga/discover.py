"""Catálogo vivo: productos nuevos descubiertos en tiendas, además de los 69 fijos de ``accessories.json``.

Para cada tipo (ratón, teclado, hub…) se pregunta a las fuentes qué es lo más vendido y mejor valorado:
- PcComponentes (sin clave): valoración media y nº de opiniones de su buscador.
- Google Shopping vía SerpApi (si hay clave y quedan búsquedas): estrellas y nº de reseñas.
- AliExpress (API oficial, si hay claves): % de valoraciones positivas y ventas.

Sólo entra lo que tiene valoración REAL y suficiente (``RULES``). Si el anuncio es un producto del catálogo
fijo, no se duplica: se le pone su foto y su valoración. Se guarda en ``data/user/discovered.json`` (sólo
textos y enlaces; ninguna imagen) y se renueva como mucho cada ``discover_days`` días por tipo, para no
gastar búsquedas de SerpApi. La compatibilidad de lo descubierto NO se conoce: se marca «sin confirmar».
"""

from __future__ import annotations

import asyncio
import hashlib
import math
import re
from datetime import datetime, timedelta
from typing import Any

from . import media, storage
from . import settings as settings_mod
from .providers import aliexpress, pccomponentes, serpapi
from .providers.base import FOREIGN_LAYOUT, matcher, new_client, norm

FILE = "discovered"
PER_KIND = 12            # como mucho, productos descubiertos por tipo
KIND_ICON = {"keyboard": "⌨️", "mouse": "🖱️", "headset": "🎧", "light": "💡", "webcam": "📷", "hub": "🔌", "charger": "🔋",
             "cable": "🧵", "arm": "🦾", "stand": "📐", "mousepad": "🟫", "speakers": "🔊", "storage": "💾",
             "phone_acc": "📱", "ps5_acc": "🎮"}
# Qué se busca por tipo y qué debe decir el título para ser de ese tipo (sobre el título normalizado)
KINDS: dict[str, dict[str, Any]] = {
    "keyboard": {"q": ["teclado inalambrico", "teclado mecanico"], "re": r"\bteclado\b", "no": r"\b(funda|reposamunecas|teclas sueltas|keycaps)\b"},
    "mouse": {"q": ["raton inalambrico", "raton gaming"], "re": r"\b(raton|mouse)\b", "no": r"\b(alfombrilla|pad|bungee|patines)\b"},
    "headset": {"q": ["auriculares gaming inalambricos", "auriculares con microfono"], "re": r"\b(auriculares|cascos|headset)\b",
                "no": r"\b(soporte|almohadillas|funda|adaptador)\b"},
    "light": {"q": ["lampara monitor barra de luz"], "re": r"\b(lampara|barra de luz|light ?bar|screenbar)\b"},
    "webcam": {"q": ["webcam 1080p", "webcam 4k"], "re": r"\b(webcam|camara web)\b", "no": r"\b(tapa|cubierta|soporte)\b"},
    "hub": {"q": ["hub usb c hdmi", "dock usb c"], "re": r"\b(hub|dock|docking|adaptador multipuerto)\b"},
    "charger": {"q": ["cargador usb c gan"], "re": r"\bcargador\b", "no": r"\b(coche|mechero|inalambrico para coche)\b"},
    "cable": {"q": ["cable usb c 100w", "cable hdmi 2.1"], "re": r"\bcable\b"},
    "arm": {"q": ["brazo monitor"], "re": r"\b(brazo|soporte) (de |para )?monitor\b|\bmonitor arm\b"},
    "stand": {"q": ["soporte portatil aluminio"], "re": r"\bsoporte\b.*\b(portatil|laptop|macbook)\b"},
    "mousepad": {"q": ["alfombrilla raton xxl", "alfombrilla escritorio"], "re": r"\b(alfombrilla|mousepad|desk ?mat)\b"},
    "speakers": {"q": ["altavoces pc"], "re": r"\baltavo(z|ces)\b", "no": r"\b(soporte|funda)\b"},
    "storage": {"q": ["ssd externo usb c"], "re": r"\b(ssd|disco)\b.*\bexterno\b|\bexterno\b.*\b(ssd|disco)\b|\bportable ssd\b"},
    "phone_acc": {"q": ["cargador inalambrico magsafe", "soporte movil escritorio"], "re": r"\b(magsafe|cargador inalambrico|soporte (de |para )?movil)\b"},
    "ps5_acc": {"q": ["mando ps5", "base carga dualsense"], "re": r"\b(dualsense|mando|base de carga|estacion de carga)\b.*\bps5\b|\bps5\b.*\b(dualsense|mando|base de carga)\b"},
}
# Valoración mínima por fuente: (estrellas mínimas, nº mínimo de opiniones o ventas)
RULES = {"pccomponentes": (4.5, 25), "serpapi": (4.5, 150), "aliexpress": (aliexpress.MIN_POSITIVE / 20, aliexpress.MIN_SALES)}
COMBO = re.compile(r"\s\+\s|\b(pack|combo|lote|bundle|kit de)\b")
PRIOR_STARS, PRIOR_N = 4.2, 50  # media bayesiana: pocas opiniones no ganan a muchas


def _id(url: str, title: str) -> str:
    return "live-" + hashlib.sha1(f"{url}|{norm(title)}".encode()).hexdigest()[:10]


def score(stars: float, n: int) -> float:
    """Estrellas «justas»: media bayesiana + un poco por volumen (orientativo, para ordenar)."""
    return round((stars * n + PRIOR_STARS * PRIOR_N) / (n + PRIOR_N) + 0.05 * math.log10(max(n, 1)), 3)


def _title_key(title: str) -> str:
    words = [w for w in norm(title).split() if len(w) > 1][:6]
    return " ".join(words)


def _query_for(title: str, brand: str | None) -> str:
    """Búsqueda corta para luego pedir su precio: marca + primeras palabras con letras y números."""
    words = [w for w in re.sub(r"[^\w\s.-]", " ", title).split() if len(w) > 1][:7]
    q = " ".join(words)
    if brand and brand.lower() not in q.lower():
        q = f"{brand} {q}"
    return q[:80]


def _match_rules(title: str) -> dict[str, list[str]]:
    """Reglas mínimas para reconocer el mismo producto en otras tiendas: 2-3 palabras distintivas."""
    toks = [w for w in norm(title).split() if len(w) >= 2 and not w.isdigit()][:8]
    unit = re.compile(r"^\d+(dpi|hz|w|gb|tb|mm|cm|m|mah|k|p|fps|v|a)$")
    model = [w for w in toks if re.search(r"\d", w) and re.search(r"[a-z]", w) and not unit.match(w)][:2]
    distinct = ([toks[0]] if toks else []) + model if model else toks[:2]
    if model and all(len(w) <= 3 for w in model) and len(toks) > 1 and toks[1] not in distinct:
        distinct.insert(1, toks[1])  # «Razer Basilisk V3»: la palabra del modelo también cuenta
    return {"all": [rf"\b{re.escape(w)}\b" for w in distinct[:3]]}


def classify(kind: str, title: str) -> bool:
    spec = KINDS[kind]
    t = norm(title)
    if COMBO.search(f" {title} ") or COMBO.search(t):
        return False  # packs de varios productos («auriculares + ratón»)
    if not re.search(spec["re"], t) or (spec.get("no") and re.search(spec["no"], t)):
        return False
    if kind == "keyboard" and re.search(FOREIGN_LAYOUT, t):
        return False  # distribución no española
    return True


def qualifies(item: dict[str, Any]) -> tuple[bool, str]:
    src = item["source"]
    stars, need = RULES[src]
    n = item.get("sales") if src == "aliexpress" else item.get("reviews")
    if not item.get("rating") or not n:
        return False, "sin valoración"
    if item["rating"] < stars:
        return False, f"valoración baja ({item['rating']})"
    if n < need:
        return False, f"pocas {'ventas' if src == 'aliexpress' else 'opiniones'} ({n})"
    if src == "aliexpress":
        brand = aliexpress.brand_of(item["title"])
        if brand and not (brand in norm(item.get("seller") or "") and re.search(r"\b(official|oficial|store)\b", norm(item.get("seller") or ""))):
            return False, "marca fuera de su tienda oficial (posible imitación)"
    return True, ""


def to_product(kind: str, it: dict[str, Any]) -> dict[str, Any]:
    n = it.get("sales") if it["source"] == "aliexpress" else it.get("reviews")
    what = f"{n:,} ventas".replace(",", ".") if it["source"] == "aliexpress" else f"{n:,} opiniones".replace(",", ".")
    stars = f"{it['positive']:.0f} % positivas" if it.get("positive") else f"{str(it['rating']).replace('.', ',')}★"
    seen = it["seen_at"][:10].split("-")
    return {
        "id": it["id"], "kind": kind, "icon": KIND_ICON.get(kind, "📦"), "name": it["title"][:110],
        "ref_price": it["price"], "quality": None, "search_query": _query_for(it["title"], it.get("brand")),
        "specs": {}, "match": _match_rules(it["title"]),
        "notes": f"Descubierto en {it['store_name']}: {stars} ({what}). Precio visto el {seen[2]}/{seen[1]} (orientativo).",
        "discovered": {k: it.get(k) for k in ("source", "store_name", "url", "image", "rating", "reviews", "sales",
                                              "positive", "seller", "brand", "seen_at", "score")},
    }


async def _gather(kind: str, cfg: dict[str, Any], client) -> tuple[list[dict[str, Any]], dict[str, str]]:
    """Anuncios en bruto de un tipo, con la fuente; estado por fuente."""
    raw: list[dict[str, Any]] = []
    status: dict[str, str] = {}
    jobs = []
    for q in KINDS[kind]["q"]:
        jobs.append(("pccomponentes", pccomponentes.search(client, q)))
        if cfg.get("serpapi_key") and cfg["providers"].get("serpapi") and not serpapi.usage().get("quota_out"):
            jobs.append(("serpapi", serpapi.search(client, q, cfg["serpapi_key"])))
        keys = (cfg.get("aliexpress_app_key"), cfg.get("aliexpress_app_secret"))
        if all(keys) and cfg["providers"].get("aliexpress", True):
            jobs.append(("aliexpress", aliexpress.search(client, q, *keys, cfg.get("aliexpress_tracking_id") or "")))
    results = await asyncio.gather(*(j for _, j in jobs), return_exceptions=True)
    for (src, _), res in zip(jobs, results):
        if isinstance(res, Exception):
            status[src] = f"error: {type(res).__name__}"
            continue
        status.setdefault(src, "ok")
        for r in res:
            s = "aliexpress" if src == "aliexpress" or "aliexpress" in str(r.get("store_name", "")).lower() else src
            raw.append({**r, "source": s})
    return raw, status


def build_kind(kind: str, raw: list[dict[str, Any]], catalog: list[dict[str, Any]],
               now: datetime | None = None) -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]], dict[str, int]]:
    """De anuncios en bruto a (descubiertos, {id del catálogo fijo: anuncios que son él}, motivos de descarte)."""
    stamp = (now or datetime.now()).isoformat(timespec="seconds")
    fixed = [(p, matcher(p, reject_accessories=False)) for p in catalog if p["kind"] == kind]
    found: dict[str, dict[str, Any]] = {}
    known: dict[str, list[dict[str, Any]]] = {}
    why: dict[str, int] = {}
    for r in raw:
        title = r.get("title") or ""
        if not r.get("price") or not r.get("url") or r.get("condition") == "used" or not classify(kind, title):
            why["otro tipo o sin precio"] = why.get("otro tipo o sin precio", 0) + 1
            continue
        same = next((p for p, check in fixed if p.get("match") and check(title)[0]), None)
        if same:  # ya está en el catálogo fijo: sólo aporta foto y valoración
            known.setdefault(same["id"], []).append(r)
            continue
        item = {"title": title.strip(), "price": float(r["price"]), "url": r["url"], "image": media.safe_url(r.get("image")),
                "rating": float(r["rating"]) if r.get("rating") else None, "reviews": int(r.get("reviews") or 0) or None,
                "sales": r.get("sales"), "positive": r.get("positive"), "seller": r.get("seller"), "brand": r.get("brand"),
                "store_name": r.get("store_name") or r["source"], "source": r["source"], "seen_at": stamp}
        ok, reason = qualifies(item)
        if not ok:
            why[reason.split(" (")[0]] = why.get(reason.split(" (")[0], 0) + 1
            continue
        n = item["sales"] if item["source"] == "aliexpress" else item["reviews"]
        item["score"] = score(item["rating"], int(n))
        key = _title_key(title)
        if key not in found or item["score"] > found[key]["score"]:
            item["id"] = _id(item["url"], title)
            found[key] = item
    best = sorted(found.values(), key=lambda x: -x["score"])[:PER_KIND]
    return [to_product(kind, it) for it in best], known, why


def _state() -> dict[str, Any]:
    return storage.read_user(FILE, {"updated": {}, "items": [], "log": {}})


async def run(kinds: list[str] | None = None, force: bool = False) -> dict[str, Any]:
    """Renueva los tipos pedidos (o todos) que lleven más de ``discover_days`` sin renovarse."""
    cfg = settings_mod.get()
    st = _state()
    days = float(cfg.get("discover_days", 7) or 7)
    kinds = [k for k in (kinds or list(KINDS)) if k in KINDS]
    now = datetime.now()
    todo = [k for k in kinds if force or not st["updated"].get(k)
            or datetime.fromisoformat(st["updated"][k]) < now - timedelta(days=days)]
    catalog = storage.load_catalog("accessories")
    summary: dict[str, Any] = {"kinds": {}, "skipped": [k for k in kinds if k not in todo]}
    if todo:
        async with new_client(timeout=15) as client:
            gathered = await asyncio.gather(*(_gather(k, cfg, client) for k in todo))
        items = [i for i in st["items"] if i["kind"] not in todo]
        for kind, (raw, status) in zip(todo, gathered):
            new, known, why = build_kind(kind, raw, catalog, now)
            if not raw and all(v.startswith("error") for v in status.values()):
                items += [i for i in st["items"] if i["kind"] == kind]  # todo falló: se queda lo anterior
                summary["kinds"][kind] = {"added": 0, "sources": status, "kept_old": True}
                continue
            for pid, rows in known.items():
                media.remember(pid, rows)
            items += new
            st["updated"][kind] = now.isoformat(timespec="seconds")
            summary["kinds"][kind] = {"added": len(new), "photos_for_catalog": len(known), "sources": status, "discarded": why}
        st["items"] = items
        st["log"] = summary["kinds"]
        storage.write_user(FILE, st)
    summary["total"] = len(st["items"])
    return summary


def items(kind: str | None = None) -> list[dict[str, Any]]:
    return [i for i in _state()["items"] if kind is None or i["kind"] == kind]


def find(product_id: str) -> dict[str, Any] | None:
    return next((i for i in _state()["items"] if i["id"] == product_id), None)


def status() -> dict[str, Any]:
    st = _state()
    counts: dict[str, int] = {}
    for i in st["items"]:
        counts[i["kind"]] = counts.get(i["kind"], 0) + 1
    return {"updated": st["updated"], "counts": counts, "total": len(st["items"]), "log": st.get("log", {}),
            "kinds": list(KINDS)}
