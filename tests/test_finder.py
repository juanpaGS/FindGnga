from findgnga import finder

DESK = {"items": [{"id": "a", "type": "laptop", "model": "MacBook Air M3",
                   "specs": {"platform": "mac", "bt": True, "ports": {"usb_c": True}, "camera": True}}]}


def test_parse_understands_spanish():
    p = finder.parse("Ratón Bluetooth para Mac menos de 60 €")
    assert p["kinds"] == ["mouse"] and set(p["features"]) == {"bluetooth", "mac"} and p["max_price"] == 60
    assert finder.parse("soporte portátil")["kinds"] == ["stand"]
    assert finder.parse("algo para videollamadas")["uses"] == ["Videollamadas"]


def test_find_filters_and_ranks():
    r = finder.find("ratón bluetooth menos de 60 €", DESK)
    assert r["items"] and not r["relaxed"]
    assert all(i["kind"] == "mouse" and i["price"] <= 60 for i in r["items"])
    r = finder.find("cascos ps5", DESK)
    assert r["items"][0]["kind"] == "headset"


def test_find_relaxes_when_nothing_matches():
    r = finder.find("cascos anc hasta 30 euros", DESK)
    assert r["relaxed"] is True


def test_related_alternatives_and_complements():
    r = finder.related("acc-logitech-mx-keys-s", DESK)
    titles = [g["title"] for g in r["groups"]]
    assert titles == ["Alternativas", "Combina con"]
    comp = r["groups"][1]["items"]
    assert any("Ratón" in i["name"] for i in comp)
