"""v1.0: alertas, historial, 👍/🙈, packs, métricas, foto (sin red) y modo demo."""
import asyncio
import base64
import json
from datetime import datetime, timedelta

from fastapi.testclient import TestClient

from findgnga import bundle, demo, insights, storage, vision
from findgnga.main import app

client = TestClient(app)
MOUSE = "acc-logitech-mx-master-3s"   # ref_price orientativo 99 €


def _hist(pid, prices, store="pccomponentes"):
    now = datetime.now()
    storage.write_user("price_history", [
        {"product_id": pid, "store": store, "price": p, "date": (now - timedelta(days=len(prices) - i)).isoformat()}
        for i, p in enumerate(prices)])


def test_history_min_per_day_and_trend():
    _hist(MOUSE, [95.0, 90.0, 85.0])
    h = insights.history(MOUSE)
    assert [p["price"] for p in h["points"]] == [95.0, 90.0, 85.0]
    assert h["min"] == 85.0 and h["trend"] == "down"


def test_history_ignores_impossible_prices_and_bad_stores():
    _hist(MOUSE, [5.0, 90.0, 900.0])   # fuera de la banda 0,35–2,2× del precio orientativo
    assert [p["price"] for p in insights.history(MOUSE)["points"]] == [90.0]


def test_history_endpoint_404():
    assert client.get("/api/history/no-existe").status_code == 404
    assert client.get(f"/api/history/{MOUSE}").json()["product_id"] == MOUSE


def test_alert_hit_and_first_time_only():
    client.put(f"/api/targets/{MOUSE}", json={"price": 90})
    client.post("/api/offers", json={"product_id": MOUSE, "store": "pccomponentes", "price": 85.0})
    r = asyncio.run(insights.check_alerts(live=False))
    row = r["items"][0]
    assert row["status"] == "hit" and row["gap"] == -5.0
    assert [h["product_id"] for h in r["new_hits"]] == [MOUSE]
    assert insights.alerts()["new_hits"] == [MOUSE]
    assert asyncio.run(insights.check_alerts(live=False))["new_hits"] == []   # mismo precio: no se repite


def test_alert_unknown_without_checked_price():
    client.put(f"/api/targets/{MOUSE}", json={"price": 50})
    assert client.get("/api/alerts").json()["items"][0]["status"] == "unknown"


def test_feedback_toggle_and_affinity():
    assert client.post(f"/api/feedback/{MOUSE}", json={"action": "like"}).json()["like"] == [MOUSE]
    f = client.post(f"/api/feedback/{MOUSE}", json={"action": "hide"}).json()
    assert f == {"like": [], "hide": [MOUSE]}
    assert MOUSE in insights.affinity()["hide"]
    assert client.post(f"/api/feedback/{MOUSE}", json={"action": "clear"}).json() == {"like": [], "hide": []}
    assert client.post(f"/api/feedback/{MOUSE}", json={"action": "otra"}).status_code == 422


def test_liked_product_gets_boost():
    insights.set_feedback(MOUSE, "like")
    extra, why = insights.boost({"id": MOUSE, "name": "Ratón Logitech MX Master 3S"}, insights.affinity())
    assert extra > 0 and why


def test_bundle_fits_budget_and_one_per_kind():
    r = bundle.build(150, "videollamadas", desk={"items": [], "style": {}})
    assert r["packs"] and r["note"]   # sin ordenador: compatibilidad neutra y aviso
    for p in r["packs"]:
        assert p["total"] <= 150 + 1
        kinds = [o["kind"] for o in p["items"]]
        assert len(kinds) == len(set(kinds))


def test_bundle_hidden_products_excluded_and_bad_goal():
    first = bundle.build(300, "teletrabajo", desk={"items": [], "style": {}})["packs"][0]["items"][0]["id"]
    insights.set_feedback(first, "hide")
    again = bundle.build(300, "teletrabajo", desk={"items": [], "style": {}})
    assert all(o["id"] != first for p in again["packs"] for o in p["items"])
    assert client.get("/api/bundle?budget=100&goal=nada").status_code == 422


def test_metrics_endpoint():
    _hist(MOUSE, [95.0, 80.0])
    m = client.get("/api/metrics").json()
    assert m["history_points"] == 2 and m["tracked_products"] >= 1


def test_vision_suggestions_map_to_catalog():
    raw = {"items": [{"type": "mouse", "model": "Logitech MX Master 3S", "confidence": 140, "evidence": "forma"},
                     {"type": "tostadora", "model": "x", "confidence": 90, "evidence": ""},
                     {"type": "monitor", "model": "monitor negro", "confidence": 40, "evidence": "pantalla"}],
           "notes": "ok"}
    s = vision.to_suggestions(raw)
    assert [i["type"] for i in s["items"]] == ["mouse", "monitor"]
    assert s["items"][0]["confidence"] == 100 and s["items"][0]["catalog_id"] == MOUSE


def test_photo_endpoint_without_key_and_bad_input(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    img = "data:image/jpeg;base64," + base64.b64encode(b"\xff\xd8fake").decode()
    r = client.post("/api/desk/photo", json={"image": img})
    assert r.status_code == 412 and "Ajustes" in r.json()["detail"]
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")   # con clave, una entrada que no es imagen se rechaza antes de llamar
    assert client.post("/api/desk/photo", json={"image": "no-es-una-foto"}).status_code in (400, 415, 422)


def test_photo_rejects_bad_format(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")
    try:
        vision.analyze(b"abc", "image/bmp")
    except vision.VisionError as e:
        assert e.status == 415
    else:
        raise AssertionError("debía fallar")


def test_demo_seed_and_guard(tmp_path, monkeypatch):
    path = demo.seed(tmp_path / "demo")
    files = {p.stem for p in path.glob("*.json")}
    assert {"desk", "price_history", "settings"} <= files
    hist = json.loads((path / "price_history.json").read_text())
    assert hist and all(h["store"] == demo.STORE for h in hist)
    assert json.loads((path / "settings.json").read_text())["targets"]
    monkeypatch.setenv("FINDGNGA_DEMO", "1")
    assert client.put("/api/settings", json={"serpapi_key": "x"}).status_code == 403
    assert client.post(f"/api/live/{MOUSE}").status_code == 403
    assert client.get("/api/settings").json()["demo"] is True
    monkeypatch.delenv("FINDGNGA_DEMO")
    assert client.get("/api/settings").json()["demo"] is False
