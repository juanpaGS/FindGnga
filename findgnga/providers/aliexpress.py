"""AliExpress a través de su API OFICIAL de afiliados (AliExpress Open Platform, método
``aliexpress.affiliate.product.query``). No se lee la web de AliExpress: tiene protección antirobots
y FindGnga nunca la salta.

Necesita una App Key y un App Secret (alta gratuita en el portal de afiliados de AliExpress), que se
guardan en ⚙️ Ajustes. Devuelve precio con IVA para España, foto, % de valoraciones positivas, ventas
y el vendedor. BETA: probado con respuestas de ejemplo de la documentación, no con datos reales;
si algo no cuadra, ``python -m findgnga.cli diagnose`` guarda la respuesta para afinarlo.

Reglas propias (``review``): AliExpress es ideal para accesorios sin marca (soportes, cables, hubs,
alfombrillas, luces). Un producto DE MARCA (Logitech, Sony, Apple…) sólo se acepta si lo vende la
tienda oficial de esa marca; si no, se marca «posible imitación» y nunca puede ser «el mejor precio».
"""

from __future__ import annotations

import hashlib
import hmac
import re
import time
from typing import Any

import httpx

from .base import norm

ENDPOINT = "https://api-sg.aliexpress.com/sync"
METHOD = "aliexpress.affiliate.product.query"
STORE_ID = "aliexpress"
# Marcas que en AliExpress se imitan a menudo: sólo valen si las vende su tienda oficial
BRANDS = ("logitech", "apple", "airpods", "sony", "playstation", "dualsense", "samsung", "razer", "hyperx", "corsair",
          "steelseries", "bose", "jbl", "dell", "lg", "benq", "keychron", "elgato", "anker", "ugreen", "baseus",
          "sennheiser", "beats", "nintendo", "microsoft", "xbox", "asus", "msi", "philips", "xiaomi", "belkin", "satechi")
MIN_POSITIVE = 92.0   # % de valoraciones positivas
MIN_SALES = 500       # ventas recientes que declara AliExpress
DELIVERY_NOTE = ("🌏 AliExpress: la entrega suele tardar 7–15 días (orientativo) salvo «Choice» o almacén en España. "
                 "IVA incluido al pagar. Revisa devolución y garantía del vendedor.")


def sign(params: dict[str, Any], secret: str) -> str:
    """Firma HMAC-SHA256 del gateway de AliExpress: claves ordenadas, «clavevalor» seguidos, en mayúsculas."""
    base = "".join(f"{k}{params[k]}" for k in sorted(params) if params[k] is not None and k != "sign")
    return hmac.new(secret.encode(), base.encode(), hashlib.sha256).hexdigest().upper()


def _num(v: Any) -> float | None:
    if v is None:
        return None
    try:
        return float(str(v).replace("%", "").replace(",", ".").strip())
    except ValueError:
        return None


def _products(data: dict[str, Any]) -> list[dict[str, Any]]:
    resp = data.get("aliexpress_affiliate_product_query_response") or data
    result = (resp.get("resp_result") or {}).get("result") or resp.get("result") or {}
    prods = (result.get("products") or {})
    return prods.get("product") or prods.get("traffic_product_d_t_o") or (prods if isinstance(prods, list) else [])


def parse(data: dict[str, Any]) -> list[dict[str, Any]]:
    out = []
    for p in _products(data):
        price = _num(p.get("target_sale_price") or p.get("sale_price"))
        url = p.get("promotion_link") or p.get("product_detail_url")
        if not price or not url:
            continue
        old = _num(p.get("target_original_price") or p.get("original_price"))
        positive = _num(p.get("evaluate_rate"))
        out.append({
            "title": p.get("product_title") or "",
            "price": price,
            "old_price": old if old and old > price else None,
            "url": url,
            "store_name": "AliExpress",
            "store_id": STORE_ID,
            "marketplace": True,
            "direct": True,
            "in_stock": None,
            "condition": "new",
            "image": p.get("product_main_image_url"),
            "positive": positive,                                 # % de valoraciones positivas
            "rating": round(positive / 20, 1) if positive else None,  # equivalente aproximado en estrellas
            "sales": int(_num(p.get("lastest_volume")) or 0),
            "seller": p.get("shop_name") or "",
            "aliexpress": True,
        })
    return out


async def search(client: httpx.AsyncClient, query: str, app_key: str, app_secret: str,
                 tracking_id: str = "", size: int = 20) -> list[dict[str, Any]]:
    params: dict[str, Any] = {
        "app_key": app_key, "method": METHOD, "sign_method": "sha256",
        "timestamp": str(int(time.time() * 1000)), "keywords": query, "sort": "LAST_VOLUME_DESC",
        "page_size": str(size), "target_currency": "EUR", "target_language": "ES", "ship_to_country": "ES",
    }
    if tracking_id:
        params["tracking_id"] = tracking_id
    params["sign"] = sign(params, app_secret)
    resp = await client.get(ENDPOINT, params=params)
    if resp.status_code in (401, 403):
        raise PermissionError("claves de AliExpress no válidas")
    resp.raise_for_status()
    data = resp.json()
    err = data.get("error_response") or {}
    if err:
        raise RuntimeError(f"AliExpress: {err.get('msg') or err.get('code')}")
    return parse(data)


def is_aliexpress(o: dict[str, Any]) -> bool:
    return o.get("store") == STORE_ID or o.get("store_id") == STORE_ID or "aliexpress" in (
        f"{o.get('store_name') or ''} {o.get('url') or ''}").lower()


def brand_of(text: str) -> str | None:
    t = norm(text)
    return next((b for b in BRANDS if re.search(rf"\b{b}\b", t)), None)


def review(o: dict[str, Any], product_name: str = "") -> tuple[list[str], bool, int]:
    """Avisos, ¿no puede ser «el mejor»? y ajuste de fiabilidad para un anuncio de AliExpress."""
    warns, block, delta = [DELIVERY_NOTE], False, 0
    brand = brand_of(product_name) or brand_of(o.get("title", ""))
    seller = norm(o.get("seller") or "")
    if brand:
        official = bool(seller) and brand in seller and re.search(r"\b(official|oficial|store|flagship)\b", seller)
        if not official:
            who = f"lo vende «{o['seller']}»" if o.get("seller") else "no se sabe quién lo vende"
            warns.insert(0, f"⚠️ Posible imitación: {who}, no la tienda oficial de {brand.capitalize()}.")
            block, delta = True, -25
    pos, sales = o.get("positive"), o.get("sales")
    if pos is not None and pos < MIN_POSITIVE:
        warns.append(f"Pocas valoraciones buenas ({pos:.0f} % positivas).")
        delta -= 10
    if sales is not None and sales < MIN_SALES:
        warns.append(f"Pocas ventas ({sales}).")
        delta -= 5
    return warns, block, delta
