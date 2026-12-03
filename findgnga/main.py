"""API web de FindGnga. Arranque: ``uvicorn findgnga.main:app --reload``."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any, Literal

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import backup as backup_mod
from . import doctor as doctor_mod
from . import predict as predict_mod
from . import desk as desk_mod
import asyncio
import base64
import binascii
from contextlib import asynccontextmanager

from fastapi import Request
from fastapi.responses import JSONResponse

from . import bundle, demo, discover, finder, insights, search, shopcheck, storage, vision
from . import settings as settings_mod
from .pricing import deals, live
from .providers import engine, serpapi

@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Al arrancar: comprobador de alertas en segundo plano (cada `alerts_auto_hours`; 0 = apagado)."""
    task = asyncio.create_task(insights.alert_loop())
    try:
        yield
    finally:
        task.cancel()


app = FastAPI(title="FindGnga", description="Buscador de gangas de tecnología en España", lifespan=lifespan)
WEB_DIR = storage.ROOT / "web"


@app.middleware("http")
async def demo_guard(request: Request, call_next):
    """Modo demo: no se guardan claves ni se busca en tiendas (ni SerpApi ni Anthropic)."""
    if demo.blocked(request.method, request.url.path):
        return JSONResponse({"detail": "Modo demo: esta acción está desactivada. Instala FindGnga en tu ordenador para usarla."},
                            status_code=403)
    return await call_next(request)


# ---------------------------------------------------------------- modelos

class Device(BaseModel):
    id: str = Field(default_factory=lambda: uuid.uuid4().hex[:8])
    kind: Literal["mac_laptop", "mac_desktop", "windows_laptop", "desktop_pc", "ps5", "xbox", "switch"]
    label: str | None = None
    model_line: str | None = None  # mac: "pro" | "air" | "mini" | "studio" | "imac"
    screen_in: float | None = None
    chip_gen: int | None = None
    chip_tier: str | None = "base"
    ram_gb: int | None = None
    gpu_tier: str | None = None  # "integrated" | "mid" | "high"
    usb_c_dp: bool | None = None
    usb_c_charging: bool | None = None
    edition: str | None = None  # ps5: "digital" | "standard" | "pro"


class Profile(BaseModel):
    name: str | None = None
    devices: list[Device] = []
    uses: list[str] = []
    budget_monitor: float | None = None
    budget_console: float | None = None
    size_pref: str | None = None
    priority: float = Field(0.5, ge=0, le=1)
    wants: list[str] = []  # ps5 | monitor


class MonitorQuery(BaseModel):
    device_ids: list[str] | None = None
    uses: list[str] | None = None
    budget: float | None = None
    priority: float | None = Field(None, ge=0, le=1)


class Offer(BaseModel):
    product_id: str
    store: str
    price: float = Field(gt=0)
    shipping: float | None = None
    url: str | None = None
    in_stock: bool = True
    note: str | None = None


class LiveCheck(BaseModel):
    product_id: str
    store: str
    url: str


class Promo(BaseModel):
    store: str | None = None
    code: str
    type: Literal["percent", "fixed"] = "percent"
    value: float = Field(gt=0)
    min_spend: float | None = None
    max_discount: float | None = None
    expires: date | None = None
    categories: list[str] = []
    product_ids: list[str] = []
    note: str | None = None
    active: bool = True


# ---------------------------------------------------------------- helpers

def get_profile() -> dict[str, Any]:
    return storage.read_user("profile", {"devices": [], "uses": [], "priority": 0.5})


def _product_exists(pid: str) -> bool:
    return any(p["id"] == pid for name in ("monitors", "consoles", "accessories") for p in storage.load_catalog(name))


def _save_offer(data: dict[str, Any], source: str) -> dict[str, Any]:
    if not _product_exists(data["product_id"]):
        raise HTTPException(404, "Producto desconocido")
    offers = search.user_offers()
    # Una oferta por producto+tienda: la nueva sustituye a la anterior
    offers = [o for o in offers if not (o["product_id"] == data["product_id"] and o["store"] == data["store"])]
    now = datetime.now().isoformat(timespec="seconds")
    offer = {**data, "id": uuid.uuid4().hex[:8], "source": source, "checked_at": now}
    offers.append(offer)
    storage.write_user("offers", offers)
    hist = storage.read_user("price_history", [])
    hist.append({"product_id": data["product_id"], "store": data["store"], "price": data["price"], "date": now})
    storage.write_user("price_history", hist[-2000:])
    return offer


# ---------------------------------------------------------------- rutas

@app.get("/api/catalog")
def catalog() -> dict[str, Any]:
    return {
        "monitors": storage.load_catalog("monitors"),
        "consoles": storage.load_catalog("consoles"),
        "accessories": storage.load_catalog("accessories"),
        "stores": storage.load_catalog("stores"),
    }


@app.get("/api/profile")
def read_profile() -> dict[str, Any]:
    return get_profile()


@app.put("/api/profile")
def write_profile(profile: Profile) -> dict[str, Any]:
    data = profile.model_dump(mode="json")
    storage.write_user("profile", data)
    return data


@app.post("/api/search/monitors")
def api_search_monitors(q: MonitorQuery) -> dict[str, Any]:
    return search.search_monitors(get_profile(), q.device_ids, q.uses, q.budget, q.priority)


@app.get("/api/search/ps5")
def api_search_ps5(include_devices: bool = True) -> dict[str, Any]:
    return search.search_ps5(get_profile(), include_devices)


@app.get("/api/offers")
def list_offers() -> list[dict[str, Any]]:
    return search.user_offers()


@app.post("/api/offers")
def add_offer(offer: Offer) -> dict[str, Any]:
    return _save_offer(offer.model_dump(), "manual")


@app.delete("/api/offers/{offer_id}")
def delete_offer(offer_id: str) -> dict[str, bool]:
    offers = search.user_offers()
    storage.write_user("offers", [o for o in offers if o["id"] != offer_id])
    return {"ok": True}


@app.post("/api/offers/check")
async def check_offer(req: LiveCheck) -> dict[str, Any]:
    if not req.url.startswith(("http://", "https://")):
        raise HTTPException(400, "URL no válida")
    try:
        data = await live.fetch_price(req.url)
    except Exception as exc:
        raise HTTPException(502, f"No se pudo comprobar: {exc}") from exc
    offer = _save_offer({"product_id": req.product_id, "store": req.store, "price": data["price"],
                         "url": req.url, "in_stock": data["in_stock"] is not False,
                         "note": data.get("title")}, "live")
    return {"offer": offer, "extracted": data}


@app.get("/api/promos")
def list_promos() -> list[dict[str, Any]]:
    return search.user_promos()


@app.post("/api/promos")
def add_promo(promo: Promo) -> dict[str, Any]:
    promos = storage.read_user("promos", [])
    item = {**promo.model_dump(mode="json"), "id": uuid.uuid4().hex[:8]}
    promos.append(item)
    storage.write_user("promos", promos)
    return item


@app.delete("/api/promos/{promo_id}")
def delete_promo(promo_id: str) -> dict[str, bool]:
    promos = storage.read_user("promos", [])
    storage.write_user("promos", [p for p in promos if p.get("id") != promo_id])
    return {"ok": True}


@app.get("/api/deals")
async def api_deals(q: str) -> dict[str, Any]:
    return await deals.fetch_deals(q)


@app.get("/api/links")
def api_links(q: str) -> list[dict[str, str]]:
    return search.store_links(q)


class SettingsIn(BaseModel):
    serpapi_key: str | None = None  # None = no cambiar; "" = borrar
    providers: dict[str, bool] | None = None
    max_offer_age_days: float | None = Field(None, gt=0, le=60)
    include_used: bool | None = None
    verify_top: int | None = Field(None, ge=0, le=20)
    resolve_links: int | None = Field(None, ge=0, le=10)
    serpapi_cache_hours: float | None = Field(None, ge=0, le=72)
    alerts_auto_hours: float | None = Field(None, ge=0, le=168)
    anthropic_key: str | None = None  # None = no cambiar; "" = borrar
    aliexpress_app_key: str | None = None
    aliexpress_app_secret: str | None = None
    aliexpress_tracking_id: str | None = None
    discover_days: float | None = Field(None, ge=1, le=60)


class TargetIn(BaseModel):
    price: float | None = Field(None, gt=0)  # None = quitar alerta


@app.get("/api/settings")
def read_settings() -> dict[str, Any]:
    return {**settings_mod.public(settings_mod.get()), "provider_info": engine.PROVIDERS, "serpapi_usage": serpapi.usage(),
            "demo": demo.enabled()}


@app.put("/api/settings")
def write_settings(s: SettingsIn) -> dict[str, Any]:
    changes = {k: v for k, v in s.model_dump().items() if v is not None}
    return {**settings_mod.public(settings_mod.update(changes)), "provider_info": engine.PROVIDERS,
            "serpapi_usage": serpapi.usage()}


@app.put("/api/targets/{product_id}")
def set_target(product_id: str, t: TargetIn) -> dict[str, Any]:
    if not engine.find_product(product_id):
        raise HTTPException(404, "Producto desconocido")
    targets = dict(settings_mod.get().get("targets", {}))
    if t.price is None:
        targets.pop(product_id, None)
    else:
        targets[product_id] = t.price
    settings_mod.update({"targets": targets})
    return {"targets": targets}


@app.post("/api/live/{product_id}")
async def api_live(product_id: str, force: bool = False) -> dict[str, Any]:
    """Busca ahora el precio en todas las fuentes activas y guarda las mejores ofertas."""
    try:
        return await engine.live_search(product_id, force=force)
    except KeyError:
        raise HTTPException(404, "Producto desconocido") from None


@app.get("/api/diagnose")
async def api_diagnose(product_id: str = "ps5-slim-digital", snapshots: bool = False) -> dict[str, Any]:
    """Prueba todas las fuentes sin guardar nada (y opcionalmente guarda el HTML recibido)."""
    folder = storage.user_dir() / "snapshots" if snapshots else None
    try:
        r = await engine.live_search(product_id, dry_run=True, snapshot_dir=folder)
    except KeyError:
        raise HTTPException(404, "Producto desconocido") from None
    r["snapshot_dir"] = str(folder) if folder else None
    return r


@app.get("/api/predict/{product_id}")
def api_predict(product_id: str, saved: float = 0.0) -> dict[str, Any]:
    found = engine.find_product(product_id)
    if not found:
        raise HTTPException(404, "Producto desconocido")
    product, category = found
    pricing = search._priced(product, category, None)
    history = [h for h in storage.read_user("price_history", []) if h["product_id"] == product_id]
    current = None if pricing["estimated"] else pricing["final_price"]
    return predict_mod.predict(product, category, current, history, saved=saved)


@app.get("/api/doctor")
async def api_doctor(network: bool = True) -> dict[str, Any]:
    """Comprueba que la instalación y las fuentes funcionan en este ordenador."""
    return await doctor_mod.run(network)


@app.get("/api/backup")
def api_backup(include_key: bool = False) -> dict[str, Any]:
    return backup_mod.export(include_key)


@app.post("/api/backup")
def api_restore(payload: dict[str, Any]) -> dict[str, Any]:
    try:
        restored = backup_mod.restore(payload)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    engine._cache.clear()
    return {"restored": restored}


class ShopCheckIn(BaseModel):
    url: str = Field(min_length=4, max_length=2000)
    store_name: str | None = Field(None, max_length=120)
    price: float | None = Field(None, gt=0)
    product_id: str | None = None
    text: str = Field("", max_length=50000)  # texto pegado de la página de pago (se analiza en local)
    online: bool = True


@app.post("/api/shopcheck")
async def api_shopcheck(req: ShopCheckIn) -> dict[str, Any]:
    """¿Es fiable esta tienda? Suma señales de dirección, precio, forma de pago y antigüedad del dominio."""
    return await shopcheck.check(req.url.strip(), (req.store_name or "").strip() or None, req.price,
                                 req.product_id, req.text, req.online)


class DeskPos(BaseModel):
    x: float = Field(0, ge=-5, le=5)
    z: float = Field(0, ge=-5, le=5)
    rot: float = Field(0, ge=-7, le=7)


class DeskDims(BaseModel):
    w: float | None = Field(None, ge=0.3, le=320)
    h: float | None = Field(None, ge=0.3, le=320)
    d: float | None = Field(None, ge=0.3, le=320)


class DeskItem(BaseModel):
    id: str = Field(default_factory=lambda: uuid.uuid4().hex[:8], max_length=40)
    type: Literal[desk_mod.ITEM_TYPES]  # type: ignore[valid-type]
    model: str | None = Field(None, max_length=120)
    catalog_id: str | None = Field(None, max_length=80)
    specs: dict[str, Any] = {}
    paid: float | None = Field(None, ge=0, le=20000)          # lo que pagaste: las mejoras tienen que costar menos
    color: str | None = Field(None, pattern=r"^#[0-9a-fA-F]{6}$")
    pos: DeskPos | None = None                                # posición en el escritorio 3D (metros)
    dims: DeskDims | None = None                              # medidas corregidas a mano (cm)
    orient: Literal["vertical", "horizontal"] | None = None   # PS5 de pie o tumbada


class DeskTable(BaseModel):
    """La mesa con sus medidas reales (cm). Los límites son los de mesas reales (de 60 a 300 cm de ancho…)."""
    preset: str = Field("custom", max_length=60)
    width_cm: float = Field(160, ge=desk_mod.TABLE_LIMITS["width_cm"][0], le=desk_mod.TABLE_LIMITS["width_cm"][1])
    depth_cm: float = Field(70, ge=desk_mod.TABLE_LIMITS["depth_cm"][0], le=desk_mod.TABLE_LIMITS["depth_cm"][1])
    height_cm: float = Field(74, ge=desk_mod.TABLE_LIMITS["height_cm"][0], le=desk_mod.TABLE_LIMITS["height_cm"][1])
    top_cm: float = Field(2.5, ge=desk_mod.TABLE_LIMITS["top_cm"][0], le=desk_mod.TABLE_LIMITS["top_cm"][1])
    shape: Literal[desk_mod.TABLE_SHAPES] = "rect"  # type: ignore[valid-type]
    corner_cm: float = Field(0, ge=desk_mod.TABLE_LIMITS["corner_cm"][0], le=desk_mod.TABLE_LIMITS["corner_cm"][1])
    return_w_cm: float = Field(60, ge=desk_mod.TABLE_LIMITS["return_w_cm"][0], le=desk_mod.TABLE_LIMITS["return_w_cm"][1])
    return_d_cm: float = Field(120, ge=desk_mod.TABLE_LIMITS["return_d_cm"][0], le=desk_mod.TABLE_LIMITS["return_d_cm"][1])
    legs: Literal[desk_mod.TABLE_LEGS] = "four"  # type: ignore[valid-type]
    material: Literal[desk_mod.TABLE_MATERIALS] = "oak"  # type: ignore[valid-type]
    leg_color: Literal[desk_mod.LEG_COLORS] = "black"  # type: ignore[valid-type]


class Desk(BaseModel):
    items: list[DeskItem] = Field([], max_length=40)
    style: dict[str, str | float | bool | list[str]] = {}    # luz, suelo, pared, fondo de pantalla, decoración…
    table: DeskTable | None = None                            # la mesa (medidas reales)


class FitItem(DeskItem):
    span: float | None = Field(None, ge=0, le=3)              # altavoces: separación de cada uno al centro (m)


class FitIn(BaseModel):
    items: list[FitItem] = Field([], max_length=40)
    table: DeskTable | None = None
    style: dict[str, str | float | bool | list[str]] = {}


class IdentifyIn(BaseModel):
    type: Literal[desk_mod.ITEM_TYPES]  # type: ignore[valid-type]
    model: str = Field("", max_length=120)
    catalog_id: str | None = Field(None, max_length=80)


@app.get("/api/desk")
def read_desk() -> dict[str, Any]:
    """El escritorio, con la mesa (cm) y las medidas reales de cada objeto (`dims_auto`)."""
    return desk_mod.desk_view(desk_mod.read_desk())


@app.put("/api/desk")
def write_desk(desk: Desk) -> dict[str, Any]:
    """Guarda el escritorio y actualiza los dispositivos del perfil (la búsqueda se adapta a él)."""
    data = desk.model_dump(mode="json")
    data["table"] = desk_mod.normalize_table(data.get("table"), data.get("style"))
    storage.write_user("desk", data)
    profile = desk_mod.sync_profile(data)
    return {**desk_mod.desk_view(data), "profile": profile}


@app.get("/api/desk/presets")
def desk_presets() -> dict[str, Any]:
    """Mesas reales habituales (IKEA, Flexispot…) con sus medidas; las marcadas approx son orientativas."""
    return {"items": desk_mod.presets(), "limits": desk_mod.TABLE_LIMITS, "default": desk_mod.TABLE_DEFAULT}


@app.post("/api/desk/fit")
def desk_fit(req: FitIn) -> dict[str, Any]:
    """¿Cabe todo? Lo que sobresale, se solapa o no cabe, con las posiciones que manda el 3D."""
    return desk_mod.fit_report(req.model_dump(mode="json"))


@app.post("/api/desk/identify")
def identify_item(req: IdentifyIn) -> dict[str, Any]:
    """Del modelo escrito (o elegido de la lista) a su ficha completa: puertos, chip, RAM, color…"""
    return desk_mod.identify(req.type, req.model, req.catalog_id)


@app.get("/api/desk/suggest")
def suggest_items(type: Literal[desk_mod.ITEM_TYPES], q: str = Query("", max_length=120)) -> dict[str, Any]:  # type: ignore[valid-type]
    """Autocompletado: modelos del catálogo que encajan con lo escrito (y una ficha deducida si no está)."""
    return {"items": desk_mod.suggest(type, q)}


@app.get("/api/find")
def api_find(q: str = Query("", max_length=160), show_hidden: bool = False) -> dict[str, Any]:
    """Buscador del catálogo en lenguaje natural (local, sin gastar consultas)."""
    return finder.find(q, show_hidden=show_hidden)


# ---------------------------------------------------------------- v1.0: alertas, historial, gustos, packs, métricas

class FeedbackIn(BaseModel):
    action: Literal["like", "hide", "clear"]


class PhotoIn(BaseModel):
    image: str = Field(..., max_length=8_000_000)   # data URL «data:image/jpeg;base64,…»


@app.get("/api/alerts")
def api_alerts() -> dict[str, Any]:
    """Tus alertas de precio: estado (alcanzada, cerca, esperando), mejor precio fiable y su historial."""
    return insights.alerts()


@app.post("/api/alerts/check")
async def api_alerts_check(live: bool = True, force: bool = False) -> dict[str, Any]:
    """Comprueba ahora todas las alertas (busca precios si `live`)."""
    res = await insights.check_alerts(live=live, force=force)
    return {**insights.alerts(), "check": res}


@app.get("/api/history/{product_id}")
def api_history(product_id: str, days: int = Query(90, ge=7, le=365)) -> dict[str, Any]:
    """Precio mínimo fiable por día (sin tiendas sospechosas ni precios imposibles)."""
    if not engine.find_product(product_id):
        raise HTTPException(404, "Producto desconocido")
    return insights.history(product_id, days)


@app.post("/api/feedback/{product_id}")
def api_feedback(product_id: str, f: FeedbackIn) -> dict[str, Any]:
    """👍 me gusta / 🙈 no me interesa: la búsqueda y los packs aprenden de esto."""
    if not engine.find_product(product_id):
        raise HTTPException(404, "Producto desconocido")
    return insights.set_feedback(product_id, f.action)


@app.get("/api/feedback")
def api_feedback_list() -> dict[str, Any]:
    return insights.feedback()


@app.get("/api/bundle")
def api_bundle(budget: float = Query(..., gt=0, le=20000), goal: str = Query("auto", max_length=40)) -> dict[str, Any]:
    """La mejor combinación de accesorios que cabe en tu presupuesto (precios sin buscar = orientativos)."""
    if goal not in bundle.GOALS:
        raise HTTPException(422, "Objetivo desconocido")
    return bundle.build(budget, goal)


@app.get("/api/metrics")
def api_metrics() -> dict[str, Any]:
    """Cifras del proyecto: ahorro, fuentes, tiendas sospechosas, consumo de SerpApi…"""
    return insights.metrics()


@app.post("/api/desk/photo")
def api_desk_photo(p: PhotoIn) -> dict[str, Any]:
    """Foto del escritorio → objetos que se ven (sugerencias que el usuario confirma). No se guarda la foto."""
    head, _, data = p.image.partition(",")
    media = head.removeprefix("data:").removesuffix(";base64") if head.startswith("data:") else ""
    try:
        raw = base64.b64decode(data, validate=True)
    except (binascii.Error, ValueError):
        raise HTTPException(400, "La imagen no es válida") from None
    try:
        return vision.analyze(raw, media)
    except vision.VisionError as e:
        raise HTTPException(e.status, str(e)) from None


@app.get("/api/related/{product_id}")
def api_related(product_id: str) -> dict[str, Any]:
    """Alternativas y productos que combinan con uno del catálogo."""
    return finder.related(product_id)


class DiscoverIn(BaseModel):
    kinds: list[str] | None = None  # None = todos los tipos
    force: bool = False             # True = aunque se renovara hace poco


@app.get("/api/discover")
def api_discover_status() -> dict[str, Any]:
    """Estado del catálogo vivo: cuántos productos descubiertos hay por tipo y cuándo se renovó."""
    return discover.status()


@app.post("/api/discover")
async def api_discover(d: DiscoverIn) -> dict[str, Any]:
    """Busca en las tiendas lo más vendido y mejor valorado de cada tipo y lo añade al catálogo."""
    bad = [k for k in d.kinds or [] if k not in discover.KINDS]
    if bad:
        raise HTTPException(422, f"Tipo desconocido: {', '.join(bad)}")
    return await discover.run(d.kinds, force=d.force)


@app.get("/api/accessories")
def api_accessories() -> dict[str, Any]:
    """Accesorios, monitores y mejoras compatibles con tu escritorio, con el mejor precio conocido."""
    return desk_mod.recommend()


@app.get("/api/calendar")
def api_calendar() -> dict[str, Any]:
    return storage.load_catalog_raw("events")


@app.middleware("http")
async def no_stale_web(request, call_next):
    """La web cambia a menudo: el navegador debe comprobar cada vez si hay versión nueva (con ETag no se
    vuelve a descargar si no cambió). Sin esto Safari/Chrome seguían usando app.js o desk3d.js antiguos."""
    resp = await call_next(request)
    path = request.url.path
    if path == "/" or (path.startswith("/static/") and not path.startswith("/static/vendor/")):
        resp.headers["Cache-Control"] = "no-cache"
    return resp


app.mount("/static", StaticFiles(directory=WEB_DIR), name="static")


@app.get("/")
def index() -> FileResponse:
    return FileResponse(WEB_DIR / "index.html")
