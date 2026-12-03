"""Panel personal (v1.0): alertas de precio, historial por producto, preferencias aprendidas y métricas.

Todo se calcula con los datos que FindGnga ya guarda en ``data/user/`` (ofertas, historial, índice de precios).
No se inventa ningún precio: si un producto no tiene historial, se dice.
"""
from __future__ import annotations

import asyncio
import re
from collections import defaultdict
from datetime import date, datetime, timedelta
from typing import Any

from . import media, search, storage
from . import settings as settings_mod
from .providers import engine, price_index, serpapi

NEAR = 1.05  # «casi»: a menos de un 5 % del objetivo
PART_RE = re.compile(r"^\s*(for|para|compatible|repuesto|funda|replacement)\b", re.I)   # «For Logitech G435…» = recambio


# ------------------------------------------------------------------ historial

def _bad_stores() -> set[str]:
    """Tiendas marcadas como sospechosas (tienda falsa o precio imposible) en tus ofertas."""
    out = set()
    for o in storage.read_user("offers", []):
        if o.get("suspicious") or (o.get("verify") or {}).get("risk") == "high":
            out |= {str(x).lower() for x in (o.get("store"), o.get("store_name")) if x}
    return out


def _sane(pid: str) -> tuple[float, float]:
    """Banda de precios creíbles para un producto (fuera = accesorio, tienda falsa o error)."""
    found = engine.find_product(pid)
    ref = float(found[0].get("ref_price") or 0) if found else 0
    if not ref:
        return 0.0, 1e12
    lo, hi = (0.35, 2.2) if found and found[1] == "accessory" else (0.55, 1.6)
    return ref * lo, ref * hi


def trusted_points(pid: str, since: str = "") -> list[dict[str, Any]]:
    """Precios vistos de un producto, sin tiendas sospechosas, segunda mano ni precios imposibles."""
    bad, (lo, hi) = _bad_stores(), _sane(pid)
    pts = []
    for h in storage.read_user("price_history", []):
        if h["product_id"] == pid and h.get("date", "") >= since and h.get("price"):
            pts.append({"date": h["date"], "price": float(h["price"]), "store": h.get("store", "")})
    for e in storage.read_user(price_index.FILE, {}).get(pid, []):
        if e.get("seen_at", "") >= since and e.get("price") and e.get("condition", "new") == "new" \
                and not PART_RE.match(e.get("title", "")):
            pts.append({"date": e["seen_at"], "price": float(e["price"]), "store": e.get("store_name") or e.get("store_id") or ""})
    return [p for p in pts if lo <= p["price"] <= hi and str(p["store"]).lower() not in bad]

def history(product_id: str, days: int = 90) -> dict[str, Any]:
    """Precio mínimo visto por día (de tu historial y del índice propio)."""
    since = (datetime.now() - timedelta(days=days)).isoformat()
    by_day: dict[str, dict[str, Any]] = {}

    def add(day: str, price: float, store: str) -> None:
        if day not in by_day or price < by_day[day]["price"]:
            by_day[day] = {"date": day, "price": round(float(price), 2), "store": store}

    for pt in trusted_points(product_id, since):
        add(pt["date"][:10], pt["price"], pt["store"])
    points = sorted(by_day.values(), key=lambda p: p["date"])
    out: dict[str, Any] = {"product_id": product_id, "points": points}
    if points:
        prices = [p["price"] for p in points]
        out.update(min=min(prices), max=max(prices), last=prices[-1],
                   trend="down" if len(prices) >= 2 and prices[-1] < prices[0] else
                   "up" if len(prices) >= 2 and prices[-1] > prices[0] else "flat")
    return out


# ------------------------------------------------------------------ alertas

def _alert_row(pid: str, target: float, log: dict[str, Any]) -> dict[str, Any] | None:
    found = engine.find_product(pid)
    if not found:
        return None
    product, category = found
    pricing = search._priced(product, category, None)
    current = None if pricing["estimated"] else pricing["final_price"]
    if current is None:
        status = "unknown"
    elif current <= target:
        status = "hit"
    elif current <= target * NEAR:
        status = "near"
    else:
        status = "waiting"
    name = product.get("name") or f"{product.get('brand', '')} {product.get('model', '')}".strip()
    best = pricing.get("best") or {}
    return {"product_id": pid, "name": name, "icon": product.get("icon", "🖥️" if category == "monitor" else "🎮"
                                                                    if category == "console" else "🧩"),
            "category": category, "target": target, "current": current, "ref_price": product.get("ref_price"),
            "status": status, "gap": round(current - target, 2) if current is not None else None,
            "media": media.thumb(pid, product=product), "kind": product.get("kind"),
            "store": best.get("store_name"), "url": best.get("url"), "checked_at": best.get("checked_at"),
            "last_hit": log.get(pid), "history": history(pid)}


def alerts() -> dict[str, Any]:
    targets = settings_mod.get().get("targets", {})
    log = storage.read_user("alert_log", {})
    rows = [r for pid, t in targets.items() if (r := _alert_row(pid, float(t), log))]
    order = {"hit": 0, "near": 1, "waiting": 2, "unknown": 3}
    rows.sort(key=lambda r: (order[r["status"]], r["gap"] if r["gap"] is not None else 1e9))
    cfg = settings_mod.get()
    return {"items": rows, "hits": sum(r["status"] == "hit" for r in rows), "auto_hours": cfg.get("alerts_auto_hours", 12),
            "last_check": storage.read_user("alert_state", {}).get("last_check"),
            "new_hits": storage.read_user("alert_state", {}).get("new_hits", [])}


async def check_alerts(live: bool = True, force: bool = False) -> dict[str, Any]:
    """Busca el precio de hoy de cada producto con alerta y devuelve las que se han cumplido por primera vez."""
    targets = settings_mod.get().get("targets", {})
    errors: dict[str, str] = {}
    if live:
        for pid in targets:
            try:
                await engine.live_search(pid, force=force)
            except Exception as e:   # una fuente caída no para las demás alertas
                errors[pid] = str(e)[:160]
    out = alerts()
    log = storage.read_user("alert_log", {})
    new_hits = []
    for r in out["items"]:
        if r["status"] == "hit":
            prev = log.get(r["product_id"])
            if not prev or prev.get("price") != r["current"]:
                new_hits.append(r)
                log[r["product_id"]] = {"price": r["current"], "date": datetime.now().isoformat(timespec="seconds")}
    storage.write_user("alert_log", log)
    state = {"last_check": datetime.now().isoformat(timespec="seconds"), "new_hits": [h["product_id"] for h in new_hits]}
    storage.write_user("alert_state", state)
    return {**out, "new_hits": new_hits, "errors": errors, "last_check": state["last_check"]}


async def alert_loop() -> None:
    """Comprueba las alertas solo cada N horas mientras la app está abierta (0 = desactivado)."""
    await asyncio.sleep(30)
    while True:
        hours = float(settings_mod.get().get("alerts_auto_hours", 12) or 0)
        last = storage.read_user("alert_state", {}).get("last_check")
        due = hours > 0 and settings_mod.get().get("targets") and \
            (not last or datetime.fromisoformat(last) < datetime.now() - timedelta(hours=hours))
        if due:
            try:
                await check_alerts(live=True)
            except Exception:   # noqa: BLE001 - el bucle no debe morir
                pass
        await asyncio.sleep(600)


# ------------------------------------------------------------------ preferencias aprendidas

def feedback() -> dict[str, list[str]]:
    f = storage.read_user("feedback", {})
    return {"like": list(f.get("like", [])), "hide": list(f.get("hide", []))}


def set_feedback(product_id: str, action: str) -> dict[str, list[str]]:
    """action: like | hide | clear."""
    f = feedback()
    for k in ("like", "hide"):
        if product_id in f[k]:
            f[k].remove(product_id)
    if action in ("like", "hide"):
        f[action].append(product_id)
    storage.write_user("feedback", f)
    return f


def affinity() -> dict[str, Any]:
    """Lo que te gusta → puntos extra por producto, tipo y marca (lo ocultado se quita de las listas)."""
    f = feedback()
    acc = {a["id"]: a for a in storage.load_catalog("accessories")}
    kinds: dict[str, int] = defaultdict(int)
    brands: dict[str, int] = defaultdict(int)
    for pid in f["like"]:
        a = acc.get(pid)
        if a:
            kinds[a["kind"]] += 1
            words = a["name"].split()
            brand = next((w for w in words[1:4] if w[:1].isupper() and w.lower() not in ("de", "para")), None)
            if brand:
                brands[brand.lower()] += 1
    return {"like": set(f["like"]), "hide": set(f["hide"]), "kinds": dict(kinds), "brands": dict(brands)}


def boost(p: dict[str, Any], aff: dict[str, Any]) -> tuple[float, str | None]:
    """Puntos extra para un producto según lo que has marcado (y el motivo, para enseñarlo)."""
    if p["id"] in aff["like"]:
        return 25.0, "👍 Te gusta"
    name = p.get("name", "").lower()
    for b, n in aff["brands"].items():
        if n and b in name.split():
            return min(12.0, 6.0 * n), f"Te gustan productos {b.title()}"
    return 0.0, None


# ------------------------------------------------------------------ visto en tiendas (catálogo que crece solo)

def seen_listings(words: list[str], limit: int = 8) -> list[dict[str, Any]]:
    """Anuncios reales que FindGnga ya vio al buscar precios y que contienen las palabras buscadas."""
    from .providers.base import norm
    if not words:
        return []
    idx = storage.read_user(price_index.FILE, {})
    bad = _bad_stores()
    out = []
    for pid, entries in idx.items():
        lo, hi = _sane(pid)
        for e in entries:
            t = norm(e.get("title", ""))
            if e.get("condition", "new") != "new" or PART_RE.match(e.get("title", "")) or not (lo <= float(e.get("price") or 0) <= hi) \
                    or str(e.get("store_name") or e.get("store_id") or "").lower() in bad:
                continue
            if all(w in t for w in words):
                out.append({"product_id": pid, "title": e["title"], "price": e["price"], "store": e.get("store_name") or e.get("store_id"),
                            "url": e.get("url"), "seen_at": e.get("seen_at"), "condition": e.get("condition", "new")})
    out.sort(key=lambda e: (e["price"]))
    seen, uniq = set(), []
    for e in out:   # un anuncio por tienda y producto
        k = (e["product_id"], e["store"])
        if k not in seen:
            seen.add(k)
            uniq.append(e)
    return uniq[:limit]


# ------------------------------------------------------------------ métricas

def metrics() -> dict[str, Any]:
    offers = storage.read_user("offers", [])
    hist = storage.read_user("price_history", [])
    idx_stats = price_index.stats()
    # ahorro: precio de referencia − mejor precio visto (sólo productos con historial)
    best: dict[str, float] = {}
    for pid in {h["product_id"] for h in hist}:
        pts = trusted_points(pid)
        if pts:
            best[pid] = min(p["price"] for p in pts)
    savings = []
    for pid, low in best.items():
        found = engine.find_product(pid)
        if found and found[0].get("ref_price"):
            ref = float(found[0]["ref_price"])
            name = found[0].get("name") or f"{found[0].get('brand', '')} {found[0].get('model', '')}".strip()
            savings.append({"product_id": pid, "name": name, "ref_price": ref, "best": low, "saving": round(ref - low, 2),
                            "pct": round((ref - low) / ref * 100, 1)})
    savings.sort(key=lambda s: -s["saving"])
    suspicious = [o for o in offers if o.get("suspicious") or (o.get("verify") or {}).get("risk") == "high"]
    by_source: dict[str, dict[str, Any]] = defaultdict(lambda: {"offers": 0, "products": set(), "last": ""})
    for o in offers:
        s = by_source[(o.get("source") or "manual").replace("auto:", "")]
        s["offers"] += 1
        s["products"].add(o.get("product_id"))
        s["last"] = max(s["last"], o.get("checked_at") or "")
    sources = sorted(({"source": k, "offers": v["offers"], "products": len(v["products"]), "last": v["last"]}
                      for k, v in by_source.items()), key=lambda s: -s["offers"])
    positive = [s for s in savings if s["saving"] > 0]
    return {
        "tracked_products": len(best), "offers": len(offers), "history_points": len(hist),
        "savings_total": round(sum(s["saving"] for s in positive), 2),
        "savings_avg_pct": round(sum(s["pct"] for s in positive) / len(positive), 1) if positive else 0,
        "top_savings": savings[:8], "suspicious": len(suspicious),
        "suspicious_stores": sorted({o.get("store_name") or o.get("store") for o in suspicious if o.get("store_name") or o.get("store")})[:10],
        "sources": sources, "price_index": idx_stats, "serpapi": serpapi.usage(),
        "alerts": len(settings_mod.get().get("targets", {})), "alerts_hit": len(storage.read_user("alert_log", {})),
        "feedback": {k: len(v) for k, v in feedback().items()}, "generated": date.today().isoformat(),
    }
