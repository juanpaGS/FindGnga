"""Buscador propio del catálogo (v0.9): entiende frases en español y recomienda productos relacionados.

«ratón bluetooth para mac menos de 60 €» → tipo = ratón, rasgos = Bluetooth + Mac, precio ≤ 60.
Todo se calcula en local con el catálogo: no gasta consultas de SerpApi. Los precios sin buscar son ORIENTATIVOS.
"""
from __future__ import annotations

import re
from datetime import date
from typing import Any, Callable

from . import desk as desk_mod
from . import insights, media, storage
from .providers.base import norm

# --- tipos: palabras (sin tildes) → kind del catálogo
KIND_WORDS: dict[str, list[str]] = {
    "keyboard": ["teclado", "teclados", "keyboard"],
    "mouse": ["raton", "ratones", "mouse"],
    "headset": ["cascos", "casco", "auriculares", "auricular", "headset", "headphones"],
    "light": ["lampara", "lamparas", "luz", "screenbar", "iluminacion"],
    "webcam": ["webcam", "webcams", "camara", "camaras"],
    "hub": ["hub", "hubs", "dock", "docking", "adaptador", "ladron"],
    "charger": ["cargador", "cargadores", "carga"],
    "cable": ["cable", "cables"],
    "arm": ["brazo", "brazos"],
    "stand": ["elevador"],
    "mousepad": ["alfombrilla", "alfombrillas", "deskmat", "tapete"],
    "speakers": ["altavoz", "altavoces", "speakers"],
    "storage": ["ssd", "disco", "almacenamiento", "memoria"],
    "phone_acc": ["movil", "iphone", "magsafe"],
    "ps5_acc": ["mando", "dualsense", "lector"],
    "monitor": ["monitor", "monitores", "pantalla", "pantallas"],
}
# --- usos: «para videollamadas» → varios tipos a la vez
USE_WORDS: dict[str, tuple[str, list[str]]] = {
    "videollamadas": ("Videollamadas", ["webcam", "light", "headset"]),
    "videollamada": ("Videollamadas", ["webcam", "light", "headset"]),
    "reuniones": ("Videollamadas", ["webcam", "light", "headset"]),
    "teletrabajo": ("Teletrabajo", ["hub", "keyboard", "mouse", "webcam", "arm"]),
    "streaming": ("Streaming", ["webcam", "light", "headset"]),
    "ergonomia": ("Ergonomía", ["arm", "stand", "mouse", "keyboard"]),
    "postura": ("Ergonomía", ["arm", "stand", "mouse", "keyboard"]),
    "orden": ("Mesa ordenada", ["hub", "arm", "mousepad", "charger"]),
    "cables": ("Mesa ordenada", ["hub", "charger", "cable"]),
}
STOP = {"de", "del", "para", "con", "sin", "y", "o", "el", "la", "los", "las", "un", "una", "que", "me", "mi", "mis",
        "busco", "quiero", "algo", "bueno", "buena", "barato", "barata", "mejor", "por", "en", "a", "al", "euros", "eur"}

Pred = Callable[[dict[str, Any], dict[str, Any]], bool]   # (producto, specs) → cumple


def _s(p: dict[str, Any]) -> dict[str, Any]:
    return p.get("specs") or {}


# --- rasgos: palabra → (etiqueta, comprobación)
FEATURES: dict[str, tuple[str, Pred]] = {
    "bluetooth": ("Bluetooth", lambda p, s: bool(s.get("bt"))),
    "inalambrico": ("Inalámbrico", lambda p, s: bool(s.get("wireless") or s.get("bt"))),
    "inalambricos": ("Inalámbrico", lambda p, s: bool(s.get("wireless") or s.get("bt"))),
    "wireless": ("Inalámbrico", lambda p, s: bool(s.get("wireless") or s.get("bt"))),
    "mecanico": ("Mecánico", lambda p, s: bool(s.get("mechanical"))),
    "ergonomico": ("Ergonómico", lambda p, s: bool(s.get("ergonomic"))),
    "vertical": ("Vertical", lambda p, s: bool(s.get("vertical")) or "vertical" in norm(p["name"])),
    "gaming": ("Gaming", lambda p, s: bool(s.get("gaming")) or (p.get("refresh_hz") or 0) >= 144),
    "gamer": ("Gaming", lambda p, s: bool(s.get("gaming")) or (p.get("refresh_hz") or 0) >= 144),
    "jugar": ("Gaming", lambda p, s: bool(s.get("gaming")) or (p.get("refresh_hz") or 0) >= 144),
    "anc": ("Cancelación de ruido", lambda p, s: bool(s.get("anc"))),
    "cancelacion": ("Cancelación de ruido", lambda p, s: bool(s.get("anc"))),
    "retroiluminado": ("Retroiluminado", lambda p, s: bool(s.get("backlit"))),
    "mac": ("Para Mac", lambda p, s: bool(p.get("usb_c_video")) if "brand" in p else s.get("layout") != "win"),
    "macbook": ("Para Mac", lambda p, s: bool(p.get("usb_c_video")) if "brand" in p else s.get("layout") != "win"),
    "windows": ("Para Windows", lambda p, s: s.get("layout") in ("win", "both", None)),
    "ps5": ("PS5", lambda p, s: bool(s.get("ps5_wireless") or s.get("ps5_wired")) or p.get("kind") == "ps5_acc" or
            bool(p.get("hdmi_21"))),
    "usbc": ("USB-C", lambda p, s: bool(s.get("usb_c")) or s.get("usb") == "usb_c" or bool(p.get("usb_c_video"))),
    "4k": ("4K", lambda p, s: (p.get("res_w") or 0) >= 3840 or bool(s.get("hdmi_4k60"))),
    "5k": ("5K", lambda p, s: (p.get("res_w") or 0) >= 5120),
    "144hz": ("144 Hz o más", lambda p, s: (p.get("refresh_hz") or 0) >= 144),
    "oled": ("OLED", lambda p, s: p.get("panel") in ("oled", "qd-oled", "woled")),
    "curvo": ("Curvo", lambda p, s: bool(p.get("curved"))),
    "thunderbolt": ("Thunderbolt", lambda p, s: bool(s.get("thunderbolt") or p.get("thunderbolt"))),
    "compacto": ("Compacto", lambda p, s: s.get("size") in ("compact", "75", "60")),
    "blanco": ("Blanco", lambda p, s: s.get("color") == "white" or "blanc" in norm(p.get("name", ""))),
}
ALIASES = {"usb c": "usbc", "usb-c": "usbc", "tipo c": "usbc", "4 k": "4k", "144 hz": "144hz", "165hz": "144hz",
           "180hz": "144hz", "240hz": "144hz", "playstation": "ps5", "ps 5": "ps5", "sin cables": "inalambrico",
           "noise cancelling": "anc"}
PRICE_RE = re.compile(r"(?:menos de|hasta|max(?:imo)?|por debajo de|<|<=|no mas de)\s*(\d{1,4})(?:[.,]\d+)?\s*(?:€|e\b|eur|euros)?")
PRICE_ANY_RE = re.compile(r"\b(\d{2,4})\s*(?:€|euros|eur)\b")


def parse(q: str) -> dict[str, Any]:
    """Frase → {kinds, features, max_price, words}."""
    raw = (q or "").lower()
    t = norm(raw.replace("€", " euros "))
    for a, b in ALIASES.items():
        t = re.sub(rf"\b{re.escape(norm(a))}\b", b, t)
    max_price = None
    m = PRICE_RE.search(norm(raw).replace(" e ", " euros ")) or PRICE_RE.search(raw) or PRICE_ANY_RE.search(raw)
    if m:
        max_price = float(m.group(1))
        t = t.replace(m.group(1), " ")
    kinds, feats, words, uses = [], [], [], []
    tokens = t.split()
    for w in tokens:
        if w in USE_WORDS and USE_WORDS[w][0] not in uses:
            uses.append(USE_WORDS[w][0])
            kinds += [k for k in USE_WORDS[w][1] if k not in kinds]
    tokens = [w for w in tokens if w not in USE_WORDS]
    # «soporte portátil» = stand; «soporte monitor» = brazo
    if "soporte" in tokens:
        kinds.append("stand" if {"portatil", "laptop", "macbook"} & set(tokens) else "arm")
    for w in tokens:
        k = next((k for k, ws in KIND_WORDS.items() if w in ws), None)
        if k:
            if k not in kinds:
                kinds.append(k)
            continue
        if w in FEATURES:
            if w not in feats:
                feats.append(w)
            continue
        if w in STOP or w.isdigit() or w in ("soporte", "portatil", "menos", "hasta", "maximo", "max", "debajo", "mas", "no"):
            continue
        words.append(w)
    return {"kinds": kinds, "features": feats, "max_price": max_price, "words": words, "uses": uses}


def _docs(R: desk_mod.Recs) -> list[dict[str, Any]]:
    docs = []
    for p in R.acc + R.live:  # catálogo fijo + productos descubiertos en tiendas
        r = R.rec(p, p.get("notes", ""))
        docs.append({"kind": p["kind"], "p": p, "rec": r, "text": norm(f"{p['name']} {p.get('notes', '')} {p.get('search_query', '')}"),
                     "price": r["pricing"]["final_price"] or p["ref_price"], "quality": p.get("quality") or 50,
                     "compat": r["compat"]["score"] if r["compat"] else None})
    for m in storage.load_catalog("monitors"):
        name = f"Monitor {m['brand']} {m['model']} {m['size_in']}\""
        p = {**m, "name": name, "icon": "🖥️", "kind_label": "monitor"}
        docs.append({"kind": "monitor", "p": p, "rec": None, "price": m["ref_price"], "quality": None, "compat": None,
                     "text": norm(f"{name} {m.get('notes', '')} {' '.join(m.get('codes', []))} {m.get('panel', '')}")})
    return docs


def _label(kind: str) -> str:
    return "🖥️ Monitores" if kind == "monitor" else " ".join(desk_mod.KIND_LABELS.get(kind, ("", kind)))


def _card(d: dict[str, Any], why: list[str]) -> dict[str, Any]:
    p = d["p"]
    return {"id": p["id"], "kind": d["kind"], "kind_label": _label(d["kind"]), "icon": p.get("icon", "🧩"), "name": p["name"],
            "notes": p.get("notes", ""), "price": d["price"], "price_checked": bool(d["rec"] and d["rec"]["pricing"]["final_price"]
                                                                                       and not d["rec"]["pricing"].get("estimated")),
            "quality": d["quality"], "compat": d["rec"]["compat"] if d["rec"] else None, "why": why,
            "placeable": bool(d["rec"] and d["rec"]["placeable"]), "is_monitor": d["kind"] == "monitor",
            "media": (d["rec"] or {}).get("media") or media.thumb(p["id"]), "discovered": bool(p.get("discovered"))}


def find(q: str, desk: dict[str, Any] | None = None, today: date | None = None, limit: int = 30,
         show_hidden: bool = False) -> dict[str, Any]:
    """Busca en todo el catálogo. Si los filtros no dejan nada, los relaja y lo dice."""
    desk = desk if desk is not None else desk_mod.read_desk()
    R = desk_mod.Recs(desk_mod.Ctx(desk), today)
    P = parse(q)
    docs = _docs(R)
    aff = insights.affinity()
    hidden = [d for d in docs if d["p"]["id"] in aff["hide"]]
    if not show_hidden:
        docs = [d for d in docs if d["p"]["id"] not in aff["hide"]]

    def run(strict: bool) -> list[tuple[float, dict[str, Any], list[str]]]:
        out = []
        for d in docs:
            if P["kinds"] and d["kind"] not in P["kinds"]:
                continue
            spec = _s(d["p"])
            why, score = [], 0.0
            ok_feats = [f for f in P["features"] if FEATURES[f][1](d["p"], spec)]
            if strict and len(ok_feats) < len(P["features"]):
                continue
            score += 25 * len(ok_feats)
            if "ps5" in P["features"] and spec.get("ps5_wireless"):
                score += 15   # en PS5, mejor sin cable
            why += [FEATURES[f][0] for f in ok_feats]
            if P["max_price"] is not None and d["price"] > P["max_price"] * (1.0 if strict else 1.25):
                continue
            hits = sum(1 for w in P["words"] if re.search(rf"\b{re.escape(w)}", d["text"]))
            if P["words"] and not hits and not P["kinds"] and not ok_feats:
                continue
            if strict and P["words"] and not hits and not (P["kinds"] or P["features"]):
                continue
            score += 30 * hits
            if d["compat"] is not None:
                score += 0.35 * d["compat"]
                if d["compat"] < 60:
                    score -= 25
            score += 0.25 * (d["quality"] or 65)
            extra, liked = insights.boost(d["p"], aff)   # aprende de lo que marcas con 👍
            if extra:
                score += extra
                why = why + [liked]
            if P["max_price"]:
                score += 10 * (1 - d["price"] / max(P["max_price"], 1))   # dentro del presupuesto, mejor si sobra
            out.append((score, d, why))
        return sorted(out, key=lambda x: -x[0])

    res = run(True)
    relaxed = False
    if not res and (P["features"] or P["max_price"] or P["words"]):
        res, relaxed = run(False), True
    understood = P["uses"] + [_label(k) for k in P["kinds"] if not P["uses"]] + [FEATURES[f][0] for f in P["features"]]
    if P["max_price"]:
        understood.append(f"≤ {P['max_price']:g} €")
    understood += [f"«{w}»" for w in P["words"]]
    if P["uses"]:   # varios tipos: los 3 mejores de cada uno, intercalados
        per: dict[str, list[Any]] = {}
        for x in res:
            if x[1]["compat"] is not None and x[1]["compat"] < 60:
                continue   # en un uso general, sólo lo que encaja con tu escritorio
            per.setdefault(x[1]["kind"], []).append(x)
        res = [x for i in range(3) for k in P["kinds"] for x in per.get(k, [])[i:i + 1]]
    items = [_card(d, why) for _, d, why in res[:limit]]
    for it in items:
        it["feedback"] = "like" if it["id"] in aff["like"] else "hide" if it["id"] in aff["hide"] else None
    # anuncios reales ya vistos en tiendas que contienen lo que has escrito (catálogo que crece solo)
    seen = insights.seen_listings(P["words"] or [w for w in norm(q).split() if len(w) > 2 and w not in STOP][:3])
    return {"query": q, "understood": understood, "relaxed": relaxed, "count": len(res), "items": items, "seen": seen,
            "hidden": len(hidden),
            "related": related(items[0]["id"], desk, today, R=R)["groups"] if items and not items[0]["is_monitor"] else []}


# --- productos relacionados: lo que se suele comprar junto (y por qué)
COMPLEMENTS: dict[str, list[tuple[str, str]]] = {
    "keyboard": [("mouse", "Ratón a juego (mismo receptor o Bluetooth)"), ("mousepad", "Alfombrilla para teclado y ratón"),
                 ("light", "Luz para ver las teclas de noche")],
    "mouse": [("keyboard", "Teclado que cambia de equipo igual que el ratón"), ("mousepad", "Mejor deslizamiento")],
    "headset": [("ps5_acc", "Para jugar en la PS5"), ("speakers", "Para cuando no quieras llevar cascos")],
    "light": [("arm", "Monitor a la altura de los ojos"), ("mousepad", "Mesa más limpia y cálida")],
    "webcam": [("light", "Buena luz = mejor imagen en videollamadas"), ("headset", "Micrófono y audio sin eco")],
    "hub": [("cable", "Cable certificado para no perder resolución"), ("charger", "Carga el portátil y el móvil"),
            ("stand", "Portátil elevado junto al monitor")],
    "charger": [("cable", "Cable USB-C que aguante la potencia"), ("phone_acc", "Base de carga para el móvil")],
    "cable": [("hub", "Más puertos en el portátil")],
    "arm": [("light", "Lámpara encima del monitor"), ("cable", "Cable más largo para el brazo")],
    "stand": [("hub", "Un solo cable al portátil"), ("keyboard", "Con el portátil elevado necesitas teclado"),
              ("mouse", "…y ratón")],
    "mousepad": [("keyboard", "Teclado"), ("mouse", "Ratón")],
    "speakers": [("headset", "Cascos para la noche")],
    "storage": [("hub", "Puertos USB-C de sobra"), ("cable", "Cable rápido")],
    "phone_acc": [("charger", "Cargador potente para la base"), ("stand", "Soporte de portátil a juego")],
    "ps5_acc": [("headset", "Cascos compatibles con la PS5"), ("ps5_acc", "Más para tu PS5")],
}


def related(product_id: str, desk: dict[str, Any] | None = None, today: date | None = None,
            R: desk_mod.Recs | None = None) -> dict[str, Any]:
    """Alternativas (más barata / mejor) y complementos que encajan con tu escritorio."""
    if R is None:
        desk = desk if desk is not None else desk_mod.read_desk()
        R = desk_mod.Recs(desk_mod.Ctx(desk), today)
    p = R.by_id.get(product_id)
    if not p:
        return {"product": None, "groups": []}
    kind = p["kind"]
    price = R.pricing(p)["final_price"] or p["ref_price"]
    owned = {i.get("catalog_id") for i in R.ctx.items}
    groups: list[dict[str, Any]] = []

    def mini(c: dict[str, Any], why: str) -> dict[str, Any]:
        q = c["p"]
        return {"id": q["id"], "kind": q["kind"], "icon": q.get("icon", "🧩"), "name": q["name"], "price": c["price"], "quality": q.get("quality"),
                "compat": round(c["compat"][0]) if kind in desk_mod.COMPAT or q["kind"] in desk_mod.COMPAT else None, "why": why,
                "media": media.thumb(q["id"], R.media, q)}

    same = [c for c in (R.ranked(kind) if kind in desk_mod.COMPAT else _plain(R, kind)) if c["p"]["id"] != product_id]
    alts = []
    cheaper = [c for c in same if c["price"] < price * 0.85 and c["compat"][0] >= 60]
    if cheaper:
        c = max(cheaper, key=lambda c: (c["p"].get("quality") or 0))
        alts.append(mini(c, f"💶 Más barata (−{price - c['price']:.0f} € aprox.)"))
    better = [c for c in same if (c["p"].get("quality") or 0) > (p.get("quality") or 0) and c["compat"][0] >= 60
              and c["p"]["id"] not in {a["id"] for a in alts}]
    if better:
        c = min(better, key=lambda c: c["price"])
        alts.append(mini(c, f"⭐ Mejor calidad (+{(c['p'].get('quality') or 0) - (p.get('quality') or 0)})"))
    rest = [c for c in same if c["p"]["id"] not in {a["id"] for a in alts} and c["compat"][0] >= 60][:2]
    alts += [mini(c, "🔁 Alternativa parecida") for c in rest]
    if alts:
        groups.append({"title": "Alternativas", "icon": "🔁", "items": alts})
    comps = []
    for k, why in COMPLEMENTS.get(kind, []):
        cands = [c for c in (R.ranked(k) if k in desk_mod.COMPAT else _plain(R, k))
                 if c["p"]["id"] != product_id and c["p"]["id"] not in owned and c["compat"][0] >= 60]
        if cands:
            comps.append(mini(cands[0], why))
    if comps:
        groups.append({"title": "Combina con", "icon": "🧩", "items": comps})
    return {"product": {"id": p["id"], "name": p["name"]}, "groups": groups}


def _plain(R: desk_mod.Recs, kind: str) -> list[dict[str, Any]]:
    """Tipos sin función de compatibilidad: ordena por calidad/precio."""
    out = []
    for p in R.acc:
        if p["kind"] == kind:
            price = R.pricing(p)["final_price"] or p["ref_price"]
            out.append({"p": p, "compat": (80.0, [], []), "price": price})
    return sorted(out, key=lambda c: -((c["p"].get("quality") or 50) / max(c["price"], 1)))
