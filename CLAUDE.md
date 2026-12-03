# FindGnga — contexto para Claude

Buscador local de gangas tecnológicas en España (v1.1). Foco actual: **PS5, monitores y accesorios**
para Black Friday, adaptados al escritorio del usuario. El usuario aprende el ecosistema Claude: añadir "ficha" breve al usar
una herramienta por primera vez en el proyecto (ver preferencias del usuario).

## Stack y arranque
- Python ≥3.10 + FastAPI (`findgnga/`), web sin build (`web/`: index.html, app.js, desk-view.js, panel.js, desk3d.js, styles.css).
- 3D: Three.js r160 copiado en `web/vendor/three/` (import map en index.html; sin npm ni CDN).
- `./run.sh` (macOS/Linux) · `run.bat` (Windows) → http://127.0.0.1:8000
- Tests: `.venv/bin/python -m pytest -q` (139 tests). CI: `.github/workflows/tests.yml`.
- CLI: `python -m findgnga.cli refresh|diagnose|doctor|export|import|checkshop|demo`.

## Mapa del código
- `scoring/monitors.py` calidad + compatibilidad (Mac: ppi/USB-C/W; PS5: HDMI 2.1/4K120/VRR).
- `search.py` ranking (índice calidad/precio = (fit-50)²/precio) y búsqueda PS5 vs PVP.
- `providers/engine.py` búsqueda automática multi-fuente → filtra modelo/accesorios/precio,
  une duplicados, `verify.py` comprueba precio/stock en la tienda y puntúa fiabilidad.
  Fuentes: serpapi (Google Shopping, Amazon, eBay, Idealo vía Google = solo referencia; requiere key), chollometro,
  idealo (403), stores, watched. `resolve_direct_links` cambia enlaces de Google por la ficha de la tienda
  (google_immersive_product, `resolve_links` búsquedas/clic); `verify` marca enlaces caducados (`gone`).
- Sin SerpApi: `serpapi._get` guarda respuestas en `data/user/serpapi_cache.json` (12 h; con force 1 h; sin api_key),
  cuenta consumo del mes (`serpapi_usage`) y si el plan se agota (`QuotaError`) salta SerpApi hasta el mes siguiente
  (force reintenta). `providers/pccomponentes.py` lee su JSON `/api/articles/search` (stock, envío, vendedor/marketplace).
  Amazon da desafío antirobots (en SKIP, no se salta); Fnac/ECI/Worten 403. Teclados con distribución extranjera se rechazan.
- `shopcheck.py` detector de tiendas falsas (dominio, precio, pago, IBAN, RDAP); lo usa `verify.assess` y la pestaña 🛡️.
- `desk.py` Mi escritorio: `identify` (modelo → puertos/chip/pulgadas), `sync_profile` (el escritorio
  alimenta los dispositivos del perfil, ids `desk-*`), `recommend` (accesorios de `data/accessories.json`,
  monitores que caben según pantallas externas admitidas, mejoras y «buen precio» ≤ 90 % de ref_price).
  Los accesorios son productos buscables (`engine.find_product` categoría `accessory`, banda 0,35–2,2×ref).
  Web: pestañas 🪑 Mi escritorio (3D) y 🧩 Accesorios. «Mi setup» se quitó (duplicaba el escritorio): usos y presupuestos se editan en ⚙️ Ajustes → 🎯 Tus gustos. ref_price de accesorios = ORIENTATIVO.
- `devices.py` catálogo de modelos (Macs generados por tabla + `data/devices.json` + monitores + accesorios colocables)
  con `suggest` (autocompletado por tokens; «exact» sólo si no hay empate) e `identify` (ficha completa, RAM/almacenamiento/
  color del texto; si no está en el catálogo, `parse` deduce la ficha, p. ej. «macbook m6 pro 32 gb»). `quality` = orientativa.
- `desk.py` v0.5: compatibilidad puntuada por tipo (`compat_*` → 0-100 + a favor/en contra) con TODOS los dispositivos;
  «Lo que te falta» = mejor opción (½ compat + ½ calidad − sobreprecio vs mediana) + la más barata que cumple;
  «Mejoras que compensan» = +8 de calidad o +20 de compatibilidad y precio ≤ lo pagado (`paid`) o ≤ ref_price (orientativo).
  El escritorio guarda `paid`, `color`, `pos` por objeto y `style` (mesa, luz, decoración…) para el 3D.
- `predict.py` + `data/events.json` predicción de bajadas y plan de ahorro.
- `pricing/core.py` precio final = precio + envío − cupón; ofertas caducan (3 días).
- Datos de usuario en `data/user/` (gitignored): profile, settings (API key), offers, price_history, promos, desk.

## Estado / pendiente
- Desde el contenedor cloud NO hay red a tiendas: los lectores beta (chollometro/idealo/stores)
  no se han probado con HTML real. Pedir al usuario `cli diagnose` y sus snapshots para afinarlos.
- Probado en el Mac (26 nov 2026) con HTML real (fixtures `tests/fixtures/real_*`): Google Shopping ya no da `link`
  (hay que resolver con immersive); Game/Carrefour sólo buscan con JS (en SKIP); Fnac/ECI/Worten/Idealo dan 403.
  Precio real PS5 Slim ≈1.080–1.230 € (marketplaces), fuera de la banda 0,55–1,6×PVP. Tiendas falsas vistas:
  homegeares.es, garantie2ans.com, laserie50.com (el detector las marca 🚩 y nunca son la "mejor").
- PVP PS5 España (abr 2026): Digital 599,99 · Standard 649,99 · Pro 899,99.

## Convenciones
- Responder en español. Rama de trabajo: `claude/ecstatic-mccarthy-loj8uv`.
- No inventar precios ni códigos promocionales; marcar lo orientativo como tal.
- v0.6: precios por encima de la banda (hasta 1,6×) se aceptan como «📈 Inflado ×N» (aviso, −10 fiabilidad) en vez de
  descartarse; en consolas se rechazan teles/monitores que mencionan la PS5 (`NOT_CONSOLE`). UI «liquid glass»
  (capa al final de styles.css: fondo aurora, cristal con backdrop-filter, View Transitions en `go()`, respeta
  reduced-motion); la dirección #vista y atrás/adelante cambian de sección (`hashchange`).
- v0.7 búsqueda: lector `providers/rebuy.py` (reacondicionados, HTML renderizado); `price_index.py` = índice propio
  (`data/user/price_index.json`): guarda cada anuncio aceptado y, si una FUENTE falla hoy, recupera su último precio
  (`from_index`, `seen_at`, nunca «mejor» si hay precio fresco). `match_confidence` (0-100) por anuncio; en consolas se
  rechazan títulos que empiezan por accesorio (`CONSOLE_ACCESSORY_START`). Probadas sin éxito (27 nov): Coolmod, VsGamers,
  Alternate, LDLC, Life Informática, Beep (JS), Neobyte, Aussar, Back Market (403).
- v0.7 escritorio: `desk.table` (medidas en cm, forma rect/L, patas, material; presets en `data/dimensions.json`),
  medidas reales por objeto (`devices.dims`, corregibles con `dims`), `POST /api/desk/fit` (fuera de mesa, solapes).
  desk3d.js a escala real, cámaras 1-4, medidas (M), teclado (flechas/Q/E/N/Enter/Esc).
- v0.7 web: tokens de movimiento (`--dur-*`, `--ease-*`), pestañas = `<nav>` con `aria-current`, píldora animada,
  `toast()/announce()/skeleton()` globales (`window.FG`), tema auto/claro/oscuro (`FG.theme`), contraste AA revisado.
- v0.8 accesorios: catálogo ampliado (69 productos, ref_price ORIENTATIVO); `recommend()["browse"]` = todo el catálogo
  por tipo (`KIND_LABELS`) con compatibilidad con el escritorio; web: «📚 Todos los productos por tipo» (pestañas con
  flechas, filtro, orden, «solo compatibles», buscar precio de los visibles).
- v0.9 buscador propio `finder.py`: `parse` (tipos, rasgos, usos como «videollamadas», «menos de N €») y `find` sobre
  accesorios + monitores (si nada cumple, relaja filtros y lo avisa); `related` = alternativas (más barata / mejor) y
  complementos (`COMPLEMENTS`). API `/api/find?q=`, `/api/related/{id}`; web: «🔎 ¿Qué buscas?» arriba de Accesorios.
- v1.0 `insights.py`: alertas de precio (`settings.targets`, estados hit/near/waiting/unknown, `check_alerts` + bucle
  `alert_loop` cada `alerts_auto_hours` arrancado en `lifespan`, `alert_log`/`alert_state.new_hits`), `history` (mínimo
  diario con `trusted_points`: sin tiendas sospechosas ni fuera de banda), 👍/🙈 (`feedback`, `affinity`, `boost`),
  `seen_listings` («Visto en tiendas» del índice propio), `metrics`. `bundle.py` packs con presupuesto (mochila, uno por
  tipo; sin ordenador en el escritorio compat neutra 70 + `note`). `vision.py` foto → dispositivos con Claude
  (`claude-opus-5-5`, salida JSON con esquema; clave `anthropic_key` en Ajustes o ANTHROPIC_API_KEY; 412 sin clave).
  `demo.py` + `cli demo` (data/demo, historial INVENTADO tienda «demo», `FINDGNGA_DEMO=1` bloquea claves/búsquedas → 403).
- v1.0 web: pestaña 📊 Mi panel (`panel.js`: bento de métricas, alertas con `sparkline()` accesible, avisos del
  navegador, insignia en la pestaña); en Accesorios packs, 👍/🙈, historial al abrir fila; foto en Mi escritorio.
  Diseño según skill ui-ux-pro-max: variantes `data-look` cristal (defecto) / bento / oled en ⚙️ Ajustes → 🎨 Estilo visual
  (localStorage `findgnga-look`), `prefers-reduced-transparency`, objetivos ≥44 px en `pointer: coarse`.
- v1.1 fotos y catálogo vivo: `media.py` guarda SÓLO el enlace de la foto + valoración (`data/user/media.json`, nunca
  imágenes); la web (`media.js`, `FG.prodImg`) la carga de la tienda con `referrerpolicy=no-referrer` y, si falla,
  ilustración SVG por tipo. `discover.py` = catálogo vivo (`data/user/discovered.json`, ids `live-*`, cada `discover_days`):
  PcComponentes sin clave (≥4,5★/25 opiniones), SerpApi (≥4,5★/150), AliExpress (≥92 %/500 ventas); rechaza packs
  (`COMBO`); si coincide con el catálogo fijo sólo aporta foto. Los `live-*` no tienen ficha → compat «¿compat.?»
  (no cuentan en «encajan»). `providers/aliexpress.py` = API oficial de afiliados (firma HMAC-SHA256; BETA, sin probar
  con datos reales); marca fuera de tienda oficial → «Posible imitación», `suspicious`. Claves en ⚙️ Ajustes (enmascaradas).
  `motion.js` (`FG.fx`) con GSAP 3.15 + Flip en `web/vendor/gsap`: flyToDesk, priceDrop, grow (sólo transform), flip de
  listas, tilt, magnetic, livePanel; se apaga con reduced-motion/pestaña oculta. `POST /api/discover` (403 en demo).
