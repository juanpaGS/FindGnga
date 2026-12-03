"""Fotos y valoraciones de los productos, SIN descargar ninguna imagen.

Las tiendas (PcComponentes, Google Shopping, AliExpress) ya dicen en sus resultados dónde está la foto
del producto. Aquí sólo se guarda ESE ENLACE (texto) en ``data/user/media.json``; la web carga la foto
directamente desde la tienda al verla. Si el enlace deja de funcionar, la web pinta una ilustración propia.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any
from urllib.parse import urlparse

from . import storage

FILE = "media"
MAX_URL = 1000
# Fuentes de foto por preferencia: PcComponentes da 530 px limpios; Google da miniaturas pequeñas
SOURCE_RANK = {"pccomponentes": 3, "aliexpress": 2, "serpapi": 1}


def safe_url(url: Any) -> str | None:
    """Sólo enlaces https normales (nada de data:, javascript: ni direcciones locales)."""
    if not isinstance(url, str) or len(url) > MAX_URL:
        return None
    u = urlparse(url.strip())
    host = (u.hostname or "").lower()
    if u.scheme != "https" or not host or host in ("localhost", "127.0.0.1") or host.endswith(".local"):
        return None
    return url.strip()


def _rank(listing: dict[str, Any]) -> tuple:
    src = listing.get("store_id") or listing.get("store") or listing.get("provider") or ""
    return (SOURCE_RANK.get(src, SOURCE_RANK.get(listing.get("provider", ""), 0)),
            float(listing.get("reviews") or 0), -float(listing.get("price") or 0))


def pick(listings: list[dict[str, Any]]) -> dict[str, Any] | None:
    """La mejor foto y la valoración más representativa (la de más opiniones) de unos anuncios."""
    with_img = [x for x in listings if safe_url(x.get("image")) and not x.get("suspicious")]
    rated = [x for x in listings if x.get("rating") and x.get("reviews") and not x.get("suspicious")]
    if not with_img and not rated:
        return None
    out: dict[str, Any] = {"seen_at": datetime.now().isoformat(timespec="seconds")}
    if with_img:
        best = max(with_img, key=_rank)
        out.update(image=safe_url(best["image"]), image_source=best.get("store_name") or best.get("store") or "tienda",
                   image_page=safe_url(best.get("url")))
    if rated:
        r = max(rated, key=lambda x: float(x.get("reviews") or 0))
        out.update(rating=round(float(r["rating"]), 2), reviews=int(r["reviews"]),
                   rating_source=r.get("store_name") or r.get("store") or "tienda")
    return out


def remember(product_id: str, listings: list[dict[str, Any]]) -> dict[str, Any] | None:
    found = pick(listings)
    if not found:
        return None
    data = storage.read_user(FILE, {})
    old = data.get(product_id, {})
    # una foto nueva sustituye a la vieja; una valoración sin opiniones nunca pisa a una con más
    merged = {**old, **{k: v for k, v in found.items() if k not in ("rating", "reviews", "rating_source")}}
    if found.get("reviews", 0) >= old.get("reviews", 0):
        merged.update({k: found[k] for k in ("rating", "reviews", "rating_source") if k in found})
    data[product_id] = merged
    storage.write_user(FILE, data)
    return merged


def get(product_id: str, _cache: dict[str, Any] | None = None) -> dict[str, Any] | None:
    data = _cache if _cache is not None else storage.read_user(FILE, {})
    return data.get(product_id)


def thumb(product_id: str, _cache: dict[str, Any] | None = None, product: dict[str, Any] | None = None) -> dict[str, Any] | None:
    """Lo mínimo para pintar la foto: enlace y tienda de donde sale (o None → la web pone la ilustración)."""
    m = get(product_id, _cache) or {}
    live = (product or {}).get("discovered") or {}
    if not m.get("image") and live.get("image"):
        return {"image": live["image"], "image_source": live.get("store_name")}
    return {"image": m["image"], "image_source": m.get("image_source")} if m.get("image") else None


def all_media() -> dict[str, Any]:
    return storage.read_user(FILE, {})
