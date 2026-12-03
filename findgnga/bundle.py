"""Packs con presupuesto (v1.0): «tengo 200 € para mejorar mi escritorio» → la mejor combinación que cabe.

Mochila (knapsack) por tipos: como mucho un producto de cada tipo, maximizando utilidad =
compatibilidad + calidad, ponderadas por lo que te hace más falta. Precios sin buscar = ORIENTATIVOS.
"""
from __future__ import annotations

from datetime import date
from typing import Any

from . import desk as desk_mod
from . import finder, insights, media

PRIO_WEIGHT = {1: 1.6, 2: 1.2, 3: 0.9}
NEUTRAL_COMPAT = 70
GOALS = {"auto": "Lo que más le falta a tu escritorio"} | {k: v[0] for k, v in finder.USE_WORDS.items()
                                                        if k in ("videollamadas", "teletrabajo", "streaming", "ergonomia", "orden")}


def _kinds(goal: str, desk: dict[str, Any], today: date | None) -> dict[str, int]:
    """Tipos candidatos → prioridad (1 = imprescindible)."""
    if goal in finder.USE_WORDS:
        return {k: 1 if i < 2 else 2 for i, k in enumerate(finder.USE_WORDS[goal][1])}
    rec = desk_mod.recommend(desk, today)
    kinds: dict[str, int] = {}
    for sec in rec["sections"]:
        for r in sec["items"]:
            k = r["product"]["kind"]
            if k in desk_mod.KIND_LABELS and k not in ("ps5_acc",):
                kinds[k] = min(kinds.get(k, 9), r["priority"] + (1 if sec["id"] == "upgrades" else 0))
    return kinds


def build(budget: float, goal: str = "auto", desk: dict[str, Any] | None = None, today: date | None = None) -> dict[str, Any]:
    desk = desk if desk is not None else desk_mod.read_desk()
    budget = max(0.0, float(budget))
    R = desk_mod.Recs(desk_mod.Ctx(desk), today)
    aff = insights.affinity()
    owned = {i.get("catalog_id") for i in R.ctx.items}
    owned_kinds = {i.get("type") for i in R.ctx.items}
    kinds = _kinds(goal, desk, today)
    # sin ordenador en el escritorio no hay con qué comprobar compatibilidad: se da por neutra (y se avisa)
    blind = not R.ctx.computers
    groups: list[list[dict[str, Any]]] = []
    for kind, prio in sorted(kinds.items(), key=lambda kv: kv[1]):
        if goal == "auto" and kind in owned_kinds and prio > 1:
            continue
        cands = R.ranked(kind) if kind in desk_mod.COMPAT else finder._plain(R, kind)
        opts = []
        for c in cands:
            p = c["p"]
            compat = NEUTRAL_COMPAT if blind else c["compat"][0]
            if p["id"] in owned or p["id"] in aff["hide"] or compat < 60:
                continue
            extra, why = insights.boost(p, aff)
            util = (0.5 * compat + 0.5 * (p.get("quality") or 60) + extra) * PRIO_WEIGHT.get(prio, 0.8)
            opts.append({"id": p["id"], "kind": kind, "icon": p.get("icon", "🧩"), "name": p["name"], "price": round(c["price"], 2),
                         "quality": p.get("quality"), "compat": None if blind else round(compat), "util": util, "prio": prio,
                         "kind_label": desk_mod.KIND_LABELS.get(kind, ("", kind))[1], "liked": why,
                         "estimated": R.pricing(p)["estimated"], "media": media.thumb(p["id"], R.media, p)})
        if opts:
            groups.append(sorted(opts, key=lambda o: -o["util"])[:6])

    def knap(limit: float, only_prio: int | None = None) -> list[dict[str, Any]]:
        cap = int(limit)
        best: dict[int, tuple[float, list[dict[str, Any]]]] = {0: (0.0, [])}   # coste → (utilidad, elegidos)
        for g in groups:
            if only_prio and g[0]["prio"] > only_prio:
                continue
            nxt = dict(best)
            for cost, (u, chosen) in best.items():
                for o in g:
                    c2 = cost + int(round(o["price"]))
                    if c2 <= cap and (c2 not in nxt or nxt[c2][0] < u + o["util"]):
                        nxt[c2] = (u + o["util"], chosen + [o])
            best = nxt
        return max(best.values(), key=lambda v: (v[0], -sum(o["price"] for o in v[1])))[1]

    packs = []
    seen: set[tuple[str, ...]] = set()
    for key, title, desc, limit, prio in (
        ("max", "🏆 Lo máximo con tu presupuesto", "La combinación con más compatibilidad y calidad que cabe.", budget, None),
        ("save", "💶 Pack ahorro", "Lo importante gastando como mucho el 60 %.", budget * 0.6, None),
        ("essential", "🎯 Solo lo imprescindible", "Únicamente lo que más le falta a tu escritorio.", budget, 1),
    ):
        items = sorted(knap(limit, prio), key=lambda o: o["prio"])
        sig = tuple(sorted(o["id"] for o in items))
        if not items or sig in seen:
            continue
        seen.add(sig)
        total = round(sum(o["price"] for o in items), 2)
        packs.append({"id": key, "title": title, "desc": desc, "items": items, "total": total,
                      "left": round(budget - total, 2), "estimated": any(o["estimated"] for o in items)})
    cheapest = min((g[-1]["price"] for g in groups), default=None) if groups else None
    return {"budget": budget, "goal": goal,
            "note": "Añade tu ordenador en 🪑 Mi escritorio para comprobar la compatibilidad." if blind else None, "goal_label": GOALS.get(goal, goal), "goals": GOALS, "packs": packs,
            "kinds": [desk_mod.KIND_LABELS.get(g[0]["kind"], ("", g[0]["kind"]))[1] for g in groups],
            "cheapest": min((o["price"] for g in groups for o in g), default=cheapest)}
