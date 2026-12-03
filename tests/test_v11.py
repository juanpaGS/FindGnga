"""v1.1: fotos por enlace (sin descargar), catálogo vivo y AliExpress (sin red)."""
import json
from datetime import datetime
from pathlib import Path

from fastapi.testclient import TestClient

from findgnga import desk, discover, media, settings, storage
from findgnga.main import app
from findgnga.providers import aliexpress, engine, pccomponentes, verify

client = TestClient(app)
FIX = Path(__file__).parent / "fixtures"


# ---------- fotos ----------

def test_safe_url_only_https_public():
    assert media.safe_url("https://img.pccomponentes.com/a.jpg")
    for bad in ("http://x.com/a.jpg", "javascript:alert(1)", "data:image/png;base64,AA", "https://localhost/a.jpg",
                "https://127.0.0.1/a.jpg", "https://nas.local/a.jpg", None, 42, "https://x.com/" + "a" * 2000):
        assert media.safe_url(bad) is None, bad


def test_pick_prefers_pccomponentes_photo_and_most_reviews():
    rows = [
        {"store_id": "serpapi", "image": "https://g.com/t.jpg", "rating": 4.8, "reviews": 9000, "store_name": "Google"},
        {"store_id": "pccomponentes", "image": "https://pcc.com/big.jpg", "rating": 4.6, "reviews": 120, "store_name": "PcComponentes"},
        {"store_id": "x", "image": "https://bad.com/i.jpg", "suspicious": True, "rating": 5, "reviews": 99999},
    ]
    m = media.pick(rows)
    assert m["image"] == "https://pcc.com/big.jpg" and m["image_source"] == "PcComponentes"
    assert m["reviews"] == 9000 and m["rating_source"] == "Google"


def test_remember_stores_only_the_link_and_never_lowers_reviews(user_dir):
    media.remember("p1", [{"store_id": "pccomponentes", "image": "https://pcc.com/a.jpg", "rating": 4.7, "reviews": 500}])
    media.remember("p1", [{"store_id": "pccomponentes", "image": "https://pcc.com/b.jpg", "rating": 3.0, "reviews": 2}])
    m = media.get("p1")
    assert m["image"] == "https://pcc.com/b.jpg" and m["reviews"] == 500
    assert not any(p.suffix in (".jpg", ".png", ".webp") for p in Path(user_dir).rglob("*"))  # ninguna imagen en disco


# ---------- catálogo vivo ----------

def _pcc_raw():
    data = json.loads((FIX / "real_pccomponentes_search.json").read_text())
    return [{**r, "source": "pccomponentes"} for r in pccomponentes.parse(data)]


def test_qualifies_rules():
    base = {"source": "pccomponentes", "title": "Ratón X", "rating": 4.7, "reviews": 80}
    assert discover.qualifies(base)[0]
    assert not discover.qualifies({**base, "rating": 4.2})[0]
    assert not discover.qualifies({**base, "reviews": 3})[0]
    ali = {"source": "aliexpress", "title": "Logitech MX Master 3S", "rating": 4.9, "sales": 5000, "seller": "Shop123"}
    ok, why = discover.qualifies(ali)
    assert not ok and "imitación" in why
    assert discover.qualifies({**ali, "seller": "Logitech Official Store"})[0]
    assert discover.qualifies({**ali, "title": "Soporte de aluminio para portátil"})[0]


def test_combo_packs_are_not_single_products():
    assert discover.COMBO.search("hyperx alloy + pulsefire haste")
    assert discover.COMBO.search("pack teclado y raton")
    assert not discover.COMBO.search("logitech mx master 3s")


def test_build_kind_from_real_pccomponentes():
    raw = _pcc_raw()
    assert raw
    kind = next(k for k in discover.KINDS if any(discover.classify(k, r["title"]) for r in raw))
    catalog = storage.load_catalog("accessories")
    new, known, why = discover.build_kind(kind, raw, catalog, datetime(2026, 12, 3))
    for p in new:
        assert p["id"].startswith("live-") and p["kind"] == kind and p["quality"] is None
        assert p["discovered"]["rating"] >= discover.RULES["pccomponentes"][0]
        assert "orientativo" in p["notes"]
    assert len({p["id"] for p in new}) == len(new)
    assert set(known) <= {p["id"] for p in catalog}


def test_live_items_are_findable_and_recommended(user_dir):
    item = {"id": "live-abc", "kind": "mouse", "icon": "🖱️", "name": "Ratón Prueba 4,8★", "ref_price": 30.0, "quality": None,
            "search_query": "raton prueba", "specs": {}, "match": {"all": ["prueba"]}, "notes": "Descubierto (orientativo).",
            "discovered": {"source": "pccomponentes", "store_name": "PcComponentes", "image": "https://pcc.com/r.jpg",
                           "rating": 4.8, "reviews": 300}}
    storage.write_user(discover.FILE, {"updated": {"mouse": "2026-12-03T00:00:00"}, "items": [item], "log": {}})
    assert engine.find_product("live-abc")[0]["name"] == "Ratón Prueba 4,8★"
    assert media.thumb("live-abc", {}, item)["image"] == "https://pcc.com/r.jpg"
    browse = desk.recommend()["browse"]
    mice = next(g for g in browse if g["kind"] == "mouse")
    assert mice["discovered"] == 1
    row = next(r for r in mice["items"] if r["product"]["id"] == "live-abc")
    assert row["discovered"] and row["media"]["image"] == "https://pcc.com/r.jpg"


def test_discover_api_validates_kind_and_demo_blocks(monkeypatch):
    assert client.post("/api/discover", json={"kinds": ["tostadora"]}).status_code == 422
    assert "kinds" in client.get("/api/discover").json()
    monkeypatch.setenv("FINDGNGA_DEMO", "1")
    assert client.post("/api/discover", json={}).status_code == 403


# ---------- AliExpress ----------

ALI_RESP = {"aliexpress_affiliate_product_query_response": {"resp_result": {"result": {"products": {"product": [
    {"product_title": "Soporte portátil aluminio plegable", "target_sale_price": "12.99", "target_original_price": "25.00",
     "promotion_link": "https://s.click.aliexpress.com/e/abc", "product_main_image_url": "https://ae01.alicdn.com/a.jpg",
     "evaluate_rate": "96.5%", "lastest_volume": "2300", "shop_name": "Good Stand Store"},
    {"product_title": "Sin precio", "promotion_link": "https://x"},
]}}}}}


def test_aliexpress_parse():
    rows = aliexpress.parse(ALI_RESP)
    assert len(rows) == 1
    r = rows[0]
    assert r["price"] == 12.99 and r["old_price"] == 25.0 and r["positive"] == 96.5
    assert r["rating"] == 4.8 and r["sales"] == 2300 and r["store_id"] == "aliexpress"


def test_aliexpress_sign_is_stable_hmac():
    a = aliexpress.sign({"b": "2", "a": "1", "sign": "x"}, "secret")
    assert a == aliexpress.sign({"a": "1", "b": "2"}, "secret")
    assert len(a) == 64 and a == a.upper()


def test_aliexpress_review_brand_outside_official_store():
    warns, block, delta = aliexpress.review({"title": "Mando DualSense PS5", "seller": "Cheap Games", "positive": 90, "sales": 50})
    assert block and delta < -25 and "imitación" in warns[0]
    warns, block, _ = aliexpress.review({"title": "Cable USB-C 100W", "seller": "X", "positive": 97, "sales": 9000})
    assert not block and warns == [aliexpress.DELIVERY_NOTE]


def test_verify_assess_marks_aliexpress_imitation():
    offers = [{"store": "aliexpress", "store_name": "AliExpress", "title": "Logitech MX Master 3S", "price": 30.0,
               "url": "https://s.click.aliexpress.com/e/x", "seller": "Mouse World", "positive": 95, "sales": 1000,
               "aliexpress": True, "condition": "new", "in_stock": None}]
    verify.assess(offers, 99.0, product_name="Logitech MX Master 3S")
    o = offers[0]
    assert o.get("suspicious") and o.get("imitation_risk")


def test_settings_public_masks_aliexpress_secrets(user_dir):
    settings.update({"aliexpress_app_key": "123456789", "aliexpress_app_secret": "supersecretvalue"})
    pub = settings.public(settings.get())
    assert pub["aliexpress_app_key"] == "" and pub["aliexpress_app_secret"] == ""
    assert pub["aliexpress_app_secret_set"] and pub["aliexpress_app_secret_hint"] == "…alue"
    assert "supersecretvalue" not in json.dumps(client.get("/api/settings").json())
