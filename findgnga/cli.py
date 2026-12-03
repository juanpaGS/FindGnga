"""Línea de comandos.

    python -m findgnga.cli refresh            # busca precios de PS5 + tus monitores top y avisa de alertas
    python -m findgnga.cli refresh ps5-pro    # sólo esos productos
    python -m findgnga.cli diagnose           # prueba cada fuente y guarda el HTML en data/user/snapshots
    python -m findgnga.cli doctor             # ¿funciona la instalación en este ordenador?
    python -m findgnga.cli checkshop URL [--price 349.99] [--product ps5-slim-digital] [--name "Tienda"] [--text pago.txt] [--offline]
                                              # ¿es fiable esta tienda?
    python -m findgnga.cli export copia.json  # copia de seguridad de tus datos (añade --with-key para incluir la API key)
    python -m findgnga.cli import copia.json  # restaurar en otro ordenador
    python -m findgnga.cli demo [--port 8001] # demo pública con datos de ejemplo (no toca tus datos ni gasta claves)

Para tenerlo vigilado, prográmalo (p. ej. con cron cada 6 h):
    0 */6 * * * cd /ruta/FindGnga && .venv/bin/python -m findgnga.cli refresh >> data/user/refresh.log 2>&1
"""

from __future__ import annotations

import asyncio
import sys

from . import search, storage
from .providers import engine


def _default_products() -> list[str]:
    ids = [c["id"] for c in storage.load_catalog("consoles")]
    profile = storage.read_user("profile", {"devices": []})
    ranked = search.search_monitors(profile)
    ids += [it["product"]["id"] for it in ranked["results"][:5]]
    return ids


def _eur(x: float | None) -> str:
    return "—" if x is None else f"{x:,.2f} €".replace(",", "X").replace(".", ",").replace("X", ".")


async def refresh(ids: list[str]) -> int:
    alerts = 0
    for pid in ids:
        r = await engine.live_search(pid, force=True)
        best = r["best"]
        ok = [f"{k}:{v.get('accepted', 0)}" for k, v in r["providers"].items() if v.get("ok")]
        line = f"{pid:28} " + (f"{_eur(best['final_price'])} en {best['store_name']}  {best['url']}" if best else "sin resultados")
        print(line + f"   [{', '.join(ok) or 'ninguna fuente respondió'}]")
        if r["alert"]:
            alerts += 1
            print(f"   🔔 ALERTA: por debajo de tu objetivo ({_eur(r['target'])})")
    return alerts


async def diagnose(pid: str) -> None:
    folder = storage.user_dir() / "snapshots"
    r = await engine.live_search(pid, dry_run=True, snapshot_dir=folder)
    print(f"Diagnóstico para «{r['query']}»\n")
    for name, st in r["providers"].items():
        if st.get("ok"):
            print(f"  ✅ {name:12} {st['raw']:3} resultados en bruto, {st.get('accepted', 0)} válidos ({st['ms']} ms)")
            for store, detail in (st.get("detail") or {}).items():
                print(f"       · {store}: {detail}")
        else:
            print(f"  ❌ {name:12} {st.get('error')}")
    print(f"\nVálidos: {len(r['listings'])} · descartados: {r['rejected_count']}")
    for o in r["listings"][:10]:
        print(f"  {_eur(o['final_price']):>12}  {o['store_name']:20} {o['title'][:60]}")
    print(f"\nHTML guardado en {folder} (compártelo si quieres afinar un lector).")


async def doctor() -> int:
    from . import doctor as doc
    r = await doc.run()
    icons = {"ok": "✅", "warn": "⚠️ ", "error": "❌"}
    for c in r["checks"]:
        print(f"{icons[c['status']]} {c['name']:42} {c['detail']}")
        if c["fix"]:
            print(f"     → {c['fix']}")
    print(f"\n{r['summary']}")
    return 1 if r["errors"] else 0


def _opt(argv: list[str], name: str) -> str | None:
    return argv[argv.index(name) + 1] if name in argv and argv.index(name) + 1 < len(argv) else None


async def checkshop(argv: list[str]) -> int:
    from . import shopcheck
    text = ""
    if _opt(argv, "--text"):
        with open(_opt(argv, "--text"), encoding="utf-8") as fh:
            text = fh.read()
    price = _opt(argv, "--price")
    r = await shopcheck.check(argv[0], _opt(argv, "--name"), float(price.replace(",", ".")) if price else None,
                              _opt(argv, "--product"), text, online="--offline" not in argv)
    icons = {"danger": "🚩", "warn": "⚠️ ", "info": "ℹ️ ", "ok": "✅"}
    print(f"{r['label']}  (riesgo {r['risk']}/100) · {r['domain']}\n")
    for s in r["signals"]:
        print(f"  {icons[s['level']]} {s['title']}" + (f"\n       {s['detail']}" if s["detail"] else ""))
    for n in r.get("notes", []):
        print(f"  · No comprobado: {n}")
    print("\nQué hacer:")
    for a in r["advice"]:
        print(f"  → {a}")
    return 2 if r["verdict"] == "scam" else 1 if r["verdict"] == "doubtful" else 0


def main(argv: list[str]) -> None:
    cmd = argv[0] if argv else "refresh"
    if cmd == "refresh":
        asyncio.run(refresh(argv[1:] or _default_products()))
    elif cmd == "doctor":
        sys.exit(asyncio.run(doctor()))
    elif cmd == "export" and len(argv) > 1:
        import json
        from . import backup
        data = backup.export(include_key="--with-key" in argv)
        with open(argv[1], "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=2)
        print(f"Copia guardada en {argv[1]} ({', '.join(data['data'])})")
    elif cmd == "import" and len(argv) > 1:
        import json
        from . import backup
        with open(argv[1], encoding="utf-8") as fh:
            print("Restaurado:", ", ".join(backup.restore(json.load(fh))))
    elif cmd == "checkshop" and len(argv) > 1:
        sys.exit(asyncio.run(checkshop(argv[1:])))
    elif cmd == "demo":
        import os
        import uvicorn
        from . import demo
        from . import desk as desk_mod
        path = demo.seed()
        os.environ["FINDGNGA_USER_DIR"], os.environ["FINDGNGA_DEMO"] = str(path), "1"
        desk_mod.sync_profile(desk_mod.read_desk())
        port = int(_opt(argv, "--port") or 8001)
        print(f"Demo con datos de ejemplo en http://127.0.0.1:{port} (precios INVENTADOS; tus datos no se tocan)")
        uvicorn.run("findgnga.main:app", host=_opt(argv, "--host") or "127.0.0.1", port=port)
    elif cmd == "diagnose":
        asyncio.run(diagnose(argv[1] if len(argv) > 1 else "ps5-slim-digital"))
    else:
        print(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
