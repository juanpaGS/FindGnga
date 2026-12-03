"""Orquestador de la búsqueda automática de precios.

Para un producto lanza en paralelo todas las fuentes activas, se queda sólo con
los resultados que son *ese* producto (modelo correcto, sin accesorios, precio
razonable), calcula el precio final (envío + cupón) y guarda la mejor oferta de
cada tienda con su enlace directo. Las ofertas automáticas anteriores se
reemplazan, así lo agotado o lo que ha subido desaparece solo.
"""

from __future__ import annotations

import asyncio
import re
import time
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

from urllib.parse import urlparse

import httpx

from .. import settings as settings_mod
from .. import storage
from ..pricing import live
from ..pricing.core import price_offer
from .. import media
from . import aliexpress, price_index, chollometro, idealo, serpapi, stores, verify
from .base import norm, condition_of, is_bundle, is_second_hand_site, matcher, new_client, price_band, resolve_store

PROVIDERS = [
    {"id": "serpapi", "name": "Google Shopping (SerpApi)", "needs_key": True, "beta": False,
     "desc": "Precios de casi todas las tiendas españolas con enlace. La fuente más fiable; requiere API key gratuita."},
    {"id": "serpapi_amazon", "name": "Amazon.es (SerpApi)", "needs_key": True, "beta": False,
     "desc": "Resultados de Amazon.es con la misma API key (gasta una búsqueda más del plan)."},
    {"id": "serpapi_ebay", "name": "eBay.es (SerpApi)", "needs_key": True, "beta": False,
     "desc": "eBay España: mucho vendedor particular/reacondicionado. Misma API key."},
    {"id": "serpapi_idealo", "name": "Idealo (vía Google, SerpApi)", "needs_key": True, "beta": False,
     "desc": "Precio mínimo que muestra Idealo y enlace a su ficha, leído a través de Google (Idealo bloquea los accesos directos). Gasta 1 búsqueda."},
    {"id": "chollometro", "name": "Chollometro", "needs_key": False, "beta": True,
     "desc": "Chollos de la comunidad (incluye códigos promocionales)."},
    {"id": "idealo", "name": "Idealo", "needs_key": False, "beta": True,
     "desc": "Lectura directa de idealo.es. Idealo suele bloquear a los programas (responde 403): usa «Idealo vía Google»."},
    {"id": "stores", "name": "Tiendas directamente", "needs_key": False, "beta": True,
     "desc": "Busca en Amazon, PcComponentes, MediaMarkt… leyendo sus datos estructurados."},
    {"id": "aliexpress", "name": "AliExpress (API oficial de afiliados)", "needs_key": True, "beta": True,
     "desc": "Productos muy vendidos y bien valorados de AliExpress, con precio con IVA para España. Requiere App Key y "
             "App Secret gratuitos del portal de afiliados. Las marcas sólo cuentan si las vende su tienda oficial."},
    {"id": "watched", "name": "URLs vigiladas", "needs_key": False, "beta": False,
     "desc": "Vuelve a comprobar las fichas de producto que guardaste."},
]

CACHE_SECONDS = 20 * 60
# Títulos que EMPIEZAN por un accesorio («Mando DualSense para PS5», «Unidad de disco PS5 Slim»): no son la consola
CONSOLE_ACCESSORY_START = re.compile(r"^(unidad de disco|lector de discos?|mando|soporte|funda|skin|vinilo|pegatina|cargador|"
                                     r"base de carga|estacion de carga|auriculares|cable|disco duro|ssd|ventilador|carcasa|"
                                     r"protector|tapas?|placas?|cubierta|juego|bolsa|maleta|mochila)\b")
NOT_CONSOLE = re.compile(r"\b(tv|televisor|television|smart tv|monitor|qled|oled|qned|miniled|barra de sonido|soundbar|proyector)\b")
INFLATED_MAX = 1.6  # hasta 1,6× el tope normal se enseña como «precio inflado» en vez de descartarlo
_cache: dict[str, tuple[float, dict[str, Any]]] = {}


def find_product(product_id: str) -> tuple[dict[str, Any], str] | None:
    for name, cat in (("monitors", "monitor"), ("consoles", "console"), ("accessories", "accessory")):
        for p in storage.load_catalog(name):
            if p["id"] == product_id:
                return p, cat
    if product_id.startswith("live-"):  # producto del «catálogo vivo» (descubierto en tiendas)
        from .. import discover
        p = discover.find(product_id)
        if p:
            return p, "accessory"
    return None


def aliexpress_keys(cfg: dict[str, Any]) -> tuple[str, str, str] | None:
    k, s = cfg.get("aliexpress_app_key"), cfg.get("aliexpress_app_secret")
    return (k, s, cfg.get("aliexpress_tracking_id") or "") if k and s else None


def _snapshot_hook(folder: Path):
    folder.mkdir(parents=True, exist_ok=True)

    async def hook(resp: httpx.Response) -> None:
        await resp.aread()
        engine = resp.url.params.get("engine")
        name = re.sub(r"[^a-zA-Z0-9]+", "_", f"{resp.url.host}{resp.url.path}" + (f"_{engine}" if engine else ""))[:80]
        (folder / f"{name}_{resp.status_code}.html").write_text(resp.text, encoding="utf-8", errors="ignore")
    return hook


async def _run_watched(client: httpx.AsyncClient, product_id: str) -> list[dict[str, Any]]:
    offers = [o for o in storage.read_user("offers", [])
              if o["product_id"] == product_id and o.get("url") and not str(o.get("source", "")).startswith("auto")]
    out = []
    for o in offers:
        try:
            resp = await client.get(o["url"])
            resp.raise_for_status()
            data = live.extract_price(resp.text)
        except Exception:
            continue
        if data.get("price"):
            out.append({"title": data.get("title") or "", "price": data["price"], "url": o["url"],
                        "store_id": o["store"], "in_stock": data.get("in_stock"), "trusted": True,
                        "shipping": o.get("shipping")})
    return out


async def _timed(name: str, coro) -> tuple[str, list[dict[str, Any]], dict[str, Any]]:
    t0 = time.perf_counter()
    try:
        res = await coro
        extra = {}
        if isinstance(res, tuple):  # stores devuelve (items, estado por tienda)
            res, extra = res
        if extra and all(not str(v).endswith("resultados") for v in extra.values()):
            return name, res, {"ok": False, "raw": 0, "detail": extra, "error": "ninguna tienda respondió",
                               "ms": round((time.perf_counter() - t0) * 1000)}
        return name, res, {"ok": True, "raw": len(res), "detail": extra,
                           "ms": round((time.perf_counter() - t0) * 1000)}
    except Exception as exc:
        return name, [], {"ok": False, "raw": 0, "error": f"{type(exc).__name__}: {exc}",
                          "ms": round((time.perf_counter() - t0) * 1000)}


async def collect(product: dict[str, Any], cfg: dict[str, Any], snapshot_dir: Path | None = None,
                  only: list[str] | None = None) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Lanza las fuentes y devuelve (listados en bruto con 'provider', estado por fuente)."""
    query = product["search_query"]
    enabled = {k for k, v in cfg["providers"].items() if v}
    if only:
        enabled &= set(only)
    hooks = {"response": [_snapshot_hook(snapshot_dir)]} if snapshot_dir else None
    status: dict[str, Any] = {}
    async with new_client() as client:
        if hooks:
            client.event_hooks = hooks
        tasks = []
        if cfg.get("serpapi_key") and serpapi.usage().get("quota_out") and not serpapi.fresh_only.get():
            # el plan está agotado: no se gasta tiempo en pedir; las tiendas directas y Chollometro siguen
            for pid in ("serpapi", "serpapi_amazon", "serpapi_ebay", "serpapi_idealo"):
                if pid in enabled:
                    status[pid] = {"ok": False, "raw": 0, "skipped": True, "error": "Sin búsquedas de SerpApi este mes: "
                                   "se usan las tiendas directas (pulsa «Buscar precio ahora» para reintentar)"}
            enabled -= {"serpapi", "serpapi_amazon", "serpapi_ebay", "serpapi_idealo"}
        if "serpapi" in enabled and cfg.get("serpapi_key"):
            tasks.append(_timed("serpapi", serpapi.search(client, query, cfg["serpapi_key"])))
        for pid, fn in (("serpapi_amazon", serpapi.search_amazon), ("serpapi_ebay", serpapi.search_ebay),
                        ("serpapi_idealo", serpapi.search_idealo)):
            if pid in enabled and cfg.get("serpapi_key"):
                tasks.append(_timed(pid, fn(client, query, cfg["serpapi_key"])))
        if not cfg.get("serpapi_key"):
            for pid in ("serpapi", "serpapi_amazon", "serpapi_ebay", "serpapi_idealo"):
                if pid in enabled:
                    status[pid] = {"ok": False, "raw": 0, "error": "Falta la API key (Ajustes)", "skipped": True}
        if "chollometro" in enabled:
            tasks.append(_timed("chollometro", chollometro.search(client, query)))
        if "idealo" in enabled:
            tasks.append(_timed("idealo", idealo.search(client, query)))
        if "stores" in enabled:
            tasks.append(_timed("stores", stores.search(client, query)))
        if "watched" in enabled:
            tasks.append(_timed("watched", _run_watched(client, product["id"])))
        if "aliexpress" in enabled:
            keys = aliexpress_keys(cfg)
            if keys:
                tasks.append(_timed("aliexpress", aliexpress.search(client, query, *keys)))
            else:
                status["aliexpress"] = {"ok": False, "raw": 0, "skipped": True,
                                        "error": "Sin claves de AliExpress (opcional, en Ajustes)"}
        results = await asyncio.gather(*tasks)
    listings = []
    for name, items, st in results:
        status[name] = st
        for it in items:
            listings.append({**it, "provider": name})
    return listings, status


def filter_listings(product: dict[str, Any], category: str, listings: list[dict[str, Any]],
                    status: dict[str, Any]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    check = matcher(product, reject_accessories=category == "monitor")
    lo, hi = price_band(product, category)
    accepted, rejected = [], []
    for it in listings:
        reason = ""
        if not it.get("price") or not it.get("url"):
            reason = "sin precio o enlace"
        elif not it.get("trusted"):
            ok, why = check(it.get("title", ""))
            if not ok:
                reason = why
            elif category == "console" and NOT_CONSOLE.search(norm(it.get("title", ""))):
                reason = "no es una consola (tele, monitor o similar que la menciona)"
            elif category == "console" and CONSOLE_ACCESSORY_START.search(norm(it.get("title", "")).strip()):
                reason = "accesorio para la consola, no la consola"
            elif it.get("reference"):
                # Precio de referencia (Idealo): se muestra aunque esté por encima de lo normal, porque
                # eso también es información (p. ej. sólo quedan vendedores de marketplace caros)
                slug = (urlparse(it["url"]).path or "").replace("-", " ")
                if category == "console" and (is_bundle(slug) or re.search(r"\b(bundle|controller|edition limited|fc \d\d)\b", slug)):
                    reason = "referencia de un pack, no de la consola sola"
            elif it["price"] < lo:
                reason = f"demasiado barato para ser el producto ({it['price']:.0f} €)"
            elif it["price"] > hi * INFLATED_MAX:
                reason = f"precio fuera de lo razonable ({it['price']:.0f} €)"
            elif it["price"] > hi:
                # Por encima de lo normal pero posible (escasez, reventa): se enseña marcado como inflado
                it = {**it, "inflated": round(it["price"] / float(product.get("msrp") or product["ref_price"]), 2)}
        if reason:
            rejected.append({**it, "reason": reason})
            continue
        sid = it.get("store_id")
        name = it.get("store_name")
        if not sid:
            sid, name = resolve_store(it.get("store_name"), it.get("url"))
        second_hand = is_second_hand_site(it.get("store_name"), it.get("url"))
        accepted.append({**it, "store": sid, "store_name": name or sid, "match_conf": match_confidence(product, it.get("title", "")),
                         "bundle": category == "console" and is_bundle(it.get("title", "")),
                         # un lector propio sabe si vende la tienda o un tercero (Rebuy vende él mismo)
                         "marketplace": it["marketplace"] if it.get("direct") and "marketplace" in it
                         else (it.get("marketplace") or second_hand),
                         "condition": "used" if second_hand else it.get("condition") or condition_of(it.get("title", ""))})
    for name, st in status.items():
        st["accepted"] = sum(1 for a in accepted if a["provider"] == name)
    return accepted, rejected


def match_confidence(product: dict[str, Any], title: str) -> int:
    """0-100: cuántas palabras clave del producto (búsqueda + códigos) aparecen en el título."""
    t = norm(title)
    words = [w for w in norm(product.get("search_query", "")).split() if len(w) >= 2]
    hits = sum(1 for w in words if re.search(rf"\b{re.escape(w)}\b", t))
    score = 100 * hits / len(words) if words else 60
    if any(c.lower() in t.replace(" ", "") for c in product.get("codes", [])):
        score = max(score, 95)
    return int(round(score))


def _price_all(product: dict[str, Any], category: str, accepted: list[dict[str, Any]]) -> list[dict[str, Any]]:
    from ..search import stores_by_id, user_promos
    prod = {**product, "category": category}
    sb, promos = stores_by_id(), user_promos()
    priced = [price_offer({**a, "product_id": product["id"]}, prod, sb, promos) for a in accepted]
    priced.sort(key=sort_key)
    return priced


def sort_key(o: dict[str, Any]) -> tuple:
    return (o.get("in_stock") is False, o["condition"] == "used", bool(o.get("suspicious")), o["final_price"])


def save(product_id: str, priced: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Guarda la mejor oferta por tienda (nueva) y reemplaza las automáticas anteriores."""
    now = datetime.now().isoformat(timespec="seconds")
    best: dict[tuple[str, str], dict[str, Any]] = {}
    for o in priced:
        key = (o["store"], o["condition"])
        if key not in best or o["final_price"] < best[key]["final_price"]:
            best[key] = o
    offers = storage.read_user("offers", [])
    watched_urls = {o["url"] for o in priced if o.get("trusted")}
    kept = []
    for o in offers:
        if o["product_id"] != product_id:
            kept.append(o)
        elif str(o.get("source", "")).startswith("auto"):
            continue  # se sustituyen por los resultados nuevos
        elif o.get("url") in watched_urls:
            fresh = next(p for p in priced if p.get("url") == o["url"])
            kept.append({**o, "price": fresh["price"], "in_stock": fresh.get("in_stock") is not False,
                         "checked_at": now, "source": "live"})
        else:
            kept.append(o)
    new = []
    for o in best.values():
        if o.get("trusted"):
            continue
        new.append({"id": uuid.uuid4().hex[:8], "product_id": product_id, "store": o["store"],
                    "store_name": o["store_name"], "price": o["price"], "shipping": o.get("shipping"),
                    "url": o["url"], "in_stock": o.get("in_stock") is not False, "condition": o["condition"],
                    "title": o.get("title"), "code": o.get("code"), "deal_url": o.get("deal_url"),
                    "source": f"auto:{o['provider']}", "checked_at": now,
                    "verified": (o.get("verification") or {}).get("status"), "confidence": o.get("confidence"),
                    "warnings": o.get("warnings", []), "seen_in": o.get("seen_in", []),
                    "suspicious": o.get("suspicious", False), "bundle": o.get("bundle", False),
                    "old_price": o.get("old_price"), "dead_link": o.get("dead_link", False),
                    "image": media.safe_url(o.get("image"))})
    storage.write_user("offers", kept + new)
    hist = storage.read_user("price_history", [])
    for o in best.values():
        if o["condition"] == "new" and o.get("in_stock") is not False and not o.get("suspicious"):
            hist.append({"product_id": product_id, "store": o["store"], "price": o["price"], "date": now})
    storage.write_user("price_history", hist[-5000:])
    return new


async def resolve_direct_links(product: dict[str, Any], category: str, accepted: list[dict[str, Any]],
                               rejected: list[dict[str, Any]], status: dict[str, Any],
                               cfg: dict[str, Any]) -> list[dict[str, Any]]:
    """Cambia los enlaces de Google Shopping por la ficha del producto en cada tienda.

    Google Shopping a veces sólo da su propia página (o una que acaba en la portada de la tienda).
    Para los productos más baratos se abre su ficha en Google (1 búsqueda de SerpApi cada uno),
    que lista las tiendas con el enlace directo, el precio y el precio anterior.
    """
    n = int(cfg.get("resolve_links", 0) or 0)
    key = cfg.get("serpapi_key")
    if n <= 0 or not key:
        return accepted
    ref = float(product.get("msrp") or product.get("ref_price") or 0)

    def likely_fake(a: dict[str, Any]) -> bool:
        # Tienda desconocida muy por debajo del precio oficial: casi siempre una tienda falsa.
        # No gastamos búsquedas del plan en abrir su ficha; ya la juzgará el detector.
        return a["store"].startswith("x-") and bool(ref) and a["price"] < 0.75 * ref
    cands = sorted((a for a in accepted if a["provider"] == "serpapi" and a.get("immersive_token")
                    and a["condition"] == "new"), key=lambda a: (likely_fake(a), a["price"]))
    tokens: list[tuple[str, str]] = []
    for a in cands:
        if a["immersive_token"] not in {t for t, _ in tokens}:
            tokens.append((a["immersive_token"], a.get("title", "")))
        if len(tokens) >= n:
            break
    if not tokens:
        return accepted
    async with new_client() as client:
        results = await asyncio.gather(*(serpapi.resolve(client, t, key, title) for t, title in tokens),
                                       return_exceptions=True)
    raw, done, errors = [], set(), []
    for (token, _), res in zip(tokens, results):
        if isinstance(res, Exception):
            errors.append(f"{type(res).__name__}: {res}")
            continue
        if res:
            done.add(token)
            raw += [{**x, "provider": "serpapi"} for x in res]
    new_ok, new_bad = filter_listings(product, category, raw, {})
    rejected += new_bad
    kept = [a for a in accepted if a.get("immersive_token") not in done]
    st = status.setdefault("serpapi", {"ok": True, "raw": 0})
    st["resolved"] = len(done)
    st["direct_links"] = len(new_ok)
    if errors:
        st["resolve_errors"] = errors[:3]
    out = kept + new_ok
    st["accepted"] = sum(1 for a in out if a["provider"] == "serpapi")
    return out


async def live_search(product_id: str, force: bool = False, dry_run: bool = False,
                      snapshot_dir: Path | None = None, only: list[str] | None = None) -> dict[str, Any]:
    found = find_product(product_id)
    if not found:
        raise KeyError(product_id)
    product, category = found
    cached = _cache.get(product_id)
    if cached and not force and not dry_run and time.time() - cached[0] < CACHE_SECONDS:
        return {**cached[1], "cached": True}
    cfg = settings_mod.get()
    token = serpapi.fresh_only.set(force)
    try:
        listings, status = await collect(product, cfg, snapshot_dir, only)
    finally:
        serpapi.fresh_only.reset(token)
    accepted, rejected = filter_listings(product, category, listings, status)
    # Índice propio: tiendas que hoy no han respondido → su último precio conocido (con fecha)
    if not only or "index" in only:
        fresh_stores = {a["store"] for a in accepted if not a.get("reference")}
        if not dry_run:
            price_index.remember(product_id, accepted)
            media.remember(product_id, [a for a in accepted if not a.get("from_index")])
        failed = {k for k, v in status.items() if not v.get("ok")}
        old = [{**o, "seen_by": o.get("provider"), "provider": "index"}
               for o in price_index.recall(product_id, fresh_stores, failed)]
        old_ok, _ = filter_listings(product, category, old, {})
        status["index"] = {"ok": bool(old_ok), "raw": len(old), "accepted": len(old_ok),
                           "note": "últimos precios vistos (no comprobados ahora)"}
        accepted += old_ok
    references = [a for a in accepted if a.get("reference")]
    accepted = [a for a in accepted if not a.get("reference")]
    accepted = await resolve_direct_links(product, category, accepted, rejected, status, cfg)
    merged = verify.merge_duplicates(accepted)
    merged.sort(key=lambda o: (o["condition"] == "used", o["price"]))
    if cfg.get("verify_top", 0) > 0 and merged:
        async with new_client(timeout=12) as client:
            await verify.verify_top(client, merged, int(cfg["verify_top"]))
    priced = _price_all(product, category, merged)
    verify.assess(priced, ref=product.get("msrp") or product.get("ref_price"), product_name=product.get("name", ""))
    priced.sort(key=sort_key)
    if not dry_run:
        save(product_id, priced)
    target = cfg.get("targets", {}).get(product_id)
    new_ok = [o for o in priced if o["condition"] == "new" and o.get("in_stock") is not False]
    clean = [o for o in new_ok if not o["suspicious"]]
    # Un precio recordado nunca es «el mejor» si hay alguno visto ahora mismo
    if any(not o.get("from_index") for o in clean):
        clean = [o for o in clean if not o.get("from_index")]
    confirmed = [o for o in clean if (o.get("verification") or {}).get("status") in ("verified", "price_changed")]
    # Mejor precio = el más barato COMPROBADO ahora en la tienda; si no se pudo comprobar ninguno, el más barato
    best_new = confirmed[0] if confirmed else (clean[0] if clean else None)
    cheaper_unconfirmed = clean[0] if confirmed and clean and clean[0] is not best_new \
        and clean[0]["final_price"] < best_new["final_price"] else None
    cheapest = min(new_ok, key=lambda o: o["final_price"], default=None)
    ok_sources = [k for k, v in status.items() if v.get("ok")]
    coverage = {
        "sources_ok": len(ok_sources), "sources_total": len(status),
        "sources": ok_sources,
        "stores": len({o["store"] for o in new_ok}),
        "verified": sum(1 for o in priced if (o.get("verification") or {}).get("status") == "verified"),
        "level": "alta" if len(ok_sources) >= 3 and len(new_ok) >= 4 else "media" if new_ok and len(ok_sources) >= 2 else "baja",
    }
    result = {
        "coverage": coverage,
        "cheapest_suspicious": cheapest if cheapest and cheapest is not best_new and cheapest["suspicious"] else None,
        "best_confirmed": bool(confirmed), "cheaper_unconfirmed": cheaper_unconfirmed,
        "dead_links": sum(1 for o in priced if o.get("dead_link")),
        "references": [{"source": r["store_name"], "title": r.get("title"), "price": r["price"], "url": r["url"]}
                       for r in sorted(references, key=lambda r: r["price"])[:3]],
        "product_id": product_id, "query": product["search_query"],
        "searched_at": datetime.now().isoformat(timespec="seconds"),
        "listings": priced, "rejected": rejected[:40], "rejected_count": len(rejected),
        "providers": status, "best": best_new,
        "alert": bool(target and best_new and best_new["final_price"] <= float(target)),
        "target": target, "cached": False,
    }
    if not dry_run:
        _cache[product_id] = (time.time(), result)
    return result

