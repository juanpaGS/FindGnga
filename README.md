# 🎯 FindGnga — buscador de gangas tecnológicas (España)

Proyecto personal: una web **local** (FastAPI + HTML/JS sin build) que no busca «el más barato» a secas,
sino **el mejor equilibrio calidad/precio para lo que ya tienes en tu escritorio**, y te avisa cuando baja.

**Qué hace (v1.1)**

| | |
|---|---|
| 🪑 **Mi escritorio 3D** | Montas tu mesa real (medidas en cm) con tus dispositivos; FindGnga sabe qué puertos, pulgadas y chip tienes. |
| 📷 **Reconocer por foto** | Subes una foto de tu mesa y Claude (visión) propone los dispositivos; tú eliges cuáles añadir. Opcional, con tu clave de Anthropic. |
| 🔎 **Buscador en lenguaje natural** | «webcam para videollamadas de menos de 80 €» → productos compatibles con tu escritorio, alternativas y complementos. |
| 💶 **Packs con presupuesto** | «Tengo 200 €»: la mejor combinación (mochila por tipos) con compatibilidad y calidad. |
| 🔔 **Alertas de precio** | Precio objetivo por producto, comprobación automática cada N horas y aviso del navegador. |
| 📈 **Gráfica de precio** | Mínimo diario visto (sin tiendas sospechosas ni precios imposibles) con tu objetivo marcado. |
| 👍 / 🙈 **Aprende de ti** | Lo que te gusta sube en las recomendaciones; lo que ocultas desaparece. |
| 🏬 **Visto en tiendas** | Índice propio de anuncios: si una fuente falla hoy, se usa su último precio (marcado). |
| 🛡️ **¿Es fiable?** | Detector de tiendas falsas (dominio, precio, pago, IBAN, RDAP). |
| 📊 **Mi panel** | Ahorro encontrado, alertas, fuentes que más ahorran y consumo de SerpApi. |
| 🖼️ **Fotos de producto** | La foto se carga directamente desde la tienda (PcComponentes, Google Shopping, AliExpress): FindGnga sólo guarda el **enlace**, nunca descarga imágenes. Si falla, sale una ilustración propia del tipo. |
| ✨ **Catálogo vivo** | «Descubrir más productos» añade a 🧩 Accesorios lo más vendido y mejor valorado de cada tipo (≥ 4,5★ con muchas opiniones). Marcados «✨ Nuevo» y «¿compat.?» (sin ficha técnica). |
| 🌏 **AliExpress (beta)** | Sólo por su API oficial de afiliados (claves en ⚙️ Ajustes). ≥ 92 % positivas y ≥ 500 ventas; una marca fuera de su tienda oficial es «⚠️ Posible imitación» y nunca el mejor precio. |
| 🎬 **Animaciones** | GSAP + Flip: la foto vuela a tu mesa, el precio cae con destello si es ganga, listas que se reordenan deslizándose, ficha que crece, panel que cuenta. Todo se apaga con *reducir movimiento*. |
| 🧪 **Modo demo** | `python -m findgnga.cli demo` enseña la app con datos de ejemplo sin tocar los tuyos. |

Los precios de referencia del catálogo de accesorios son **orientativos**; los de la demo son **inventados** y
están marcados como tales.

## Arquitectura

```mermaid
flowchart LR
  subgraph Web["web/ (sin build)"]
    UI["index.html · app.js<br/>desk-view.js · panel.js<br/>media.js · motion.js (GSAP)"]
    D3["desk3d.js (Three.js)"]
  end
  subgraph API["findgnga/main.py (FastAPI)"]
    direction TB
    F["finder.py<br/>lenguaje natural"]
    B["bundle.py<br/>packs (mochila)"]
    DK["desk.py · devices.py<br/>escritorio y compatibilidad"]
    I["insights.py<br/>alertas · historial · 👍/🙈 · métricas"]
    V["vision.py<br/>foto → dispositivos"]
    S["search.py · scoring/<br/>ranking monitores y PS5"]
    E["providers/engine.py<br/>búsqueda multi-fuente"]
    VR["verify.py · shopcheck.py<br/>precio real y fiabilidad"]
    PI["price_index.py<br/>índice propio"]
    DS["discover.py · media.py<br/>catálogo vivo · enlaces de fotos"]
  end
  subgraph Fuentes
    SA["SerpApi<br/>(Google Shopping, Amazon, eBay)"]
    PC["PcComponentes · Chollometro<br/>Rebuy · tiendas"]
    AN["API de Anthropic<br/>(Claude, visión)"]
    AE["API de afiliados<br/>de AliExpress"]
  end
  DATA[("data/*.json catálogo<br/>data/user/ tus datos")]
  UI -->|fetch /api| API
  D3 --- UI
  E --> SA & PC & AE
  DS --> PC & SA & AE
  E --> VR --> PI
  V --> AN
  F & B & DK & I & S --> DATA
  E & PI --> DATA
```

- **Sin base de datos ni build**: todo son JSON en `data/` (catálogo, versionado) y `data/user/` (tuyo, en `.gitignore`).
- **Honestidad de precios**: los precios no comprobados se marcan «orientativo»; los anuncios de tiendas sospechosas
  nunca son «el mejor»; si una fuente falla se muestra el último precio con su fecha.
- **Fotos sin descargar**: `data/user/media.json` sólo guarda el enlace de la foto y la valoración; el navegador la pide a la tienda
  con `referrerpolicy="no-referrer"` y carga diferida.
- **Claves**: SerpApi, Anthropic y AliExpress se guardan sólo en `data/user/settings.json` desde ⚙️ Ajustes (o por variables de
  entorno `SERPAPI_KEY` / `ANTHROPIC_API_KEY`). La foto sólo sale del ordenador al pulsar «Analizar» y no se guarda.

## Diseño de la interfaz

Hecho siguiendo las pautas de la skill **ui-ux-pro-max** (accesibilidad primero, estado con icono + texto + color,
objetivos táctiles ≥ 44 px, movimiento que respeta *reduced motion*, gráficas con resumen para lector de pantalla).
En ⚙️ Ajustes → 🎨 *Estilo visual* hay tres variantes:

- 🫧 **Cristal** (por defecto): fondo aurora y paneles translúcidos (*liquid glass*).
- 🍱 **Bento sólido**: tarjetas opacas y redondeadas, sin desenfoque; más legible y ligero en ordenadores modestos.
- 🌑 **OLED nocturno**: negro puro con acento verde «ahorro».

Si el sistema pide *reducir transparencia*, el cristal pasa a superficies sólidas automáticamente.

### Probar la demo

```bash
.venv/bin/python -m findgnga.cli demo        # http://127.0.0.1:8001
```

Crea `data/demo/` con un escritorio de ejemplo, historial de precios inventado y dos alertas. En demo no se guardan
claves ni se busca en tiendas.

## Cómo funciona

1. **Tu escritorio** (pestaña *🪑 Mi escritorio*): los dispositivos que tienes (MacBook con su chip y RAM, PC,
   PS5, monitor, periféricos…) alimentan tu perfil. Usos y presupuestos se ajustan en *⚙️ Ajustes → 🎯 Tus gustos*.
   Se guarda en `data/user/desk.json` y `data/user/profile.json`.
2. **Monitores**: cada monitor recibe tres notas (0-100):
   - **Calidad** — nitidez (ppi), color, HDR/contraste, Hz y ergonomía,
     ponderadas según tus usos (programar pesa nitidez; jugar pesa Hz y HDR…).
   - **Compatibilidad** con cada dispositivo que vas a conectar, con motivos:
     - *Mac*: densidad ideal de macOS (~218 ppi = 5K 27"), un solo cable USB-C
       con carga suficiente (W), Thunderbolt, 120 Hz como ProMotion, HDMI 2.0/2.1 según chip.
     - *PS5/Xbox*: HDMI 2.1 para 4K 120 Hz, VRR, HDR real, formato 16:9 (ultrapanorámico = descartado).
     - *PC*: conexión y si tu gráfica aprovecha la resolución/Hz.
     - Varios dispositivos: ¿hay entradas para todos? (USB-C + HDMI, KVM…).
   - **Calidad/precio** — premia la calidad *por encima de un mínimo* dividida
     por el precio final, para que un monitor barato pero mediocre no gane.
   Badges: 🏆 Recomendado · 💎 Mejor calidad · 🔌 Más compatible · 💸 Más barato que merece la pena.
3. **PS5**: precio final de Digital / con lector / Pro contra el **PVP oficial
   en España** (599,99 / 649,99 / 899,99 € desde abril de 2026) con veredicto
   (chollazo, buen precio, rebaja pequeña, reventa) + el **monitor ideal para la
   PS5** que además sirva para tus otros dispositivos.
4. **Precio final = precio + envío − mejor cupón válido** (tienda, gasto
   mínimo, caducidad, categoría). Las reglas de envío están en `data/stores.json`.
5. **🔎 Buscar precio ahora** (búsqueda automática, como Idealo/Chollometro):
   lanza en paralelo varias fuentes, se queda sólo con resultados que son *ese*
   producto (modelo exacto, sin accesorios ni otras versiones, precio razonable;
   en PS5 acepta packs y los marca) y te da cada oferta con **enlace directo**
   a la tienda. Fuentes (activables en *⚙️ Ajustes*):
   | Fuente | Clave | Estado |
   |---|---|---|
   | Google Shopping vía [SerpApi](https://serpapi.com) | API key gratuita | la más fiable y completa |
   | Amazon.es y eBay.es vía SerpApi | la misma key | estable (eBay desactivado por defecto) |
   | Idealo vía Google (SerpApi) | la misma key | precio de referencia "desde X €" (sin enlace de compra) |
   | Chollometro (chollos + códigos) | no | beta |
   | Idealo directo | no | bloqueado (403 anti-bots) |
   | Tiendas directamente (Amazon, PcComponentes, MediaMarkt…) | no | beta (lee datos estructurados) |
   | URLs vigiladas (las que guardaste) | no | estable |

   **Enlaces directos y caducados.** Google Shopping a menudo da un enlace a
   Google o a la *portada* de la tienda. FindGnga abre la ficha del producto en
   Google (`google_immersive_product`, 1 búsqueda de SerpApi por producto; las 3
   ofertas más baratas por defecto, ajustable en *⚙️ Ajustes → Enlaces directos*)
   y saca el **enlace a la ficha de cada tienda**, con su **precio original
   tachado** si está rebajado. Después abre las más baratas y descarta las que
   **ya no existen** (404/410, redirección a la portada, "ya no está
   disponible"); si toda la tanda está caducada, revisa la siguiente. El botón
   **🛒 Comprar ya** sólo aparece si el precio y el stock se han comprobado ahora;
   si no, verás *Ir (sin comprobar)* o *Ver en Google*. Wallapop, Vinted,
   Milanuncios, Back Market… cuentan como **segunda mano** y no entran en el
   mejor precio salvo que lo actives. *Ajustes* muestra cuántas búsquedas de
   SerpApi gasta cada clic.

   Las ofertas automáticas se **reemplazan** en cada búsqueda y los precios
   **caducan** (3 días por defecto): lo agotado o lo que ha subido deja de contar solo.
   Cada búsqueda alimenta el **histórico**.
6. **📈 ¿Comprar ya o esperar?** (pestaña *Cuándo comprar* y en cada producto):
   predice **cuándo y cuánto** bajará combinando el calendario de campañas en
   España (`data/events.json`: Black Friday, rebajas de enero, Days of Play,
   Prime Day…), la tendencia de la categoría (monitores −~1 %/mes; consolas sin
   bajada natural) y tu histórico (precio normal, percentil, tendencia). Da un
   veredicto (comprar / esperar), la próxima bajada probable con su rango de
   precio, una línea temporal y un **plan de ahorro** (€/semana hasta la campaña).
   La confianza sube a medida que acumulas histórico.
7. **🔔 Alertas**: fija un precio objetivo por producto; la app (y el comando
   `refresh`) te avisa cuando una oferta lo cruza.
8. **Precios a mano**: en cada producto, *➕ Precio a mano*:
   - **⚡ Comprobar en vivo**: pega la URL del producto; se lee el precio de los
     datos estructurados (JSON-LD / meta) de la página. Funciona en la mayoría de
     tiendas; si alguna bloquea peticiones automáticas, escríbelo a mano.
   - Se guarda un **histórico** y se muestra el mínimo visto.
9. **🏷️ Cupones**: guarda los códigos que encuentres; se aplican solos.

> ⚠️ Los precios del catálogo (`ref_price`) son **orientativos** y se marcan
> como "sin comprobar". El programa no inventa precios ni códigos: los reales
> entran al comprobarlos en vivo o al añadirlos.

## 🛡️ ¿Es fiable esta tienda? (detector de estafas)

Cada Black Friday aparecen webs con consolas a precios imposibles que piden **transferencia**.
En la pestaña **🛡️ ¿Es fiable?** pega la dirección (y, si quieres, el texto de la página de pago)
y FindGnga suma señales:

| Señal | Ejemplo |
|---|---|
| Dirección web | imita a una marca (`amazon-ofertas.shop`), terminación de riesgo, nombre de la tienda distinto del dominio |
| Precio | 42 % por debajo del precio oficial |
| Forma de pago | sólo transferencia/SEPA, IBAN de otro país, cuenta a nombre de una persona |
| Página | idiomas mezclados, sin CIF ni aviso legal, correo de Gmail, prisas |
| En línea | dominio creado hace pocas semanas (consulta RDAP), idioma declarado de la web |

Resultado: **✅ sin señales / ⚠️ dudosa / 🚩 probable estafa**, con qué hacer en cada caso.
Las tiendas desconocidas que salen en la búsqueda automática pasan por el mismo detector (sin internet):
si parecen falsas se marcan 🚩 y no cuentan como mejor precio. Desde la terminal:

```bash
python -m findgnga.cli checkshop https://tienda.com --price 349.99 --product ps5-slim-digital --name "Nombre"
```

El texto pegado se analiza en tu ordenador; sólo salen a internet el dominio (para su antigüedad) y la visita a la tienda.
Las tiendas fiables extra se añaden en `data/stores.json` → `trusted_domains`.

## Instalar y arrancar (en cualquier ordenador)

Sólo necesitas **Python 3.10 o superior** e internet.

**macOS / Linux**

```bash
git clone https://github.com/juanpaGS/FindGnga.git
cd FindGnga
./run.sh
```

**Windows**: instala Python desde python.org (marca *Add to PATH*), clona o
descarga el repositorio y haz doble clic en `run.bat`.

La primera vez crea su entorno (`.venv`) e instala las dependencias solo; luego
abre <http://127.0.0.1:8000>. Probado con un clon limpio en Python 3.11, 3.12 y
3.13, y GitHub Actions lo prueba en Linux, macOS y Windows (3.10 y 3.13).

**Qué NO viaja con el repositorio** (a propósito, es personal): tu perfil,
API key, precios, histórico y cupones (`data/user/`). Para llevarlos:
*⚙️ Ajustes → Descargar copia* en un ordenador y *Restaurar copia* en el otro
(o `python -m findgnga.cli export copia.json` / `import copia.json`).

**¿Funciona aquí?** *⚙️ Ajustes → Comprobar instalación* o:

```bash
.venv/bin/python -m findgnga.cli doctor
```

revisa Python, dependencias, datos, conexión con cada fuente y la API key, y
dice cómo arreglar lo que falle.

## ¿El precio que veo es el más barato del mercado?

- Si pone **"⚠️ No es un precio encontrado"**, es el precio de referencia
  (en PS5, el PVP oficial 599,99/649,99/899,99 €), **no** una oferta real:
  pulsa *🔎 Buscar precio ahora*.
- Tras buscar, la línea **Cobertura** te dice cuántas fuentes respondieron y
  cuántas tiendas se compararon. Con cobertura baja puede haber precios más
  bajos que no vemos; con SerpApi (Google Shopping + Amazon) la cobertura es
  parecida a la de un comparador.
- Cada oferta lleva **fiabilidad** (0-100): se **verifica en la página de la
  propia tienda** (precio y stock reales), suma si varias fuentes la ven igual y
  resta si la tienda es desconocida, es un marketplace o el precio es
  sospechosamente bajo respecto al resto (no se usa como "mejor precio").

### Activar Google Shopping (recomendado)

1. Crea una cuenta gratuita en <https://serpapi.com> y copia tu API key.
2. En la app: *⚙️ Ajustes → Google Shopping* → pega la key → *Guardar*
   (o exporta `SERPAPI_KEY=...` antes de `./run.sh`).

### Diagnóstico de fuentes

Las fuentes beta dependen del HTML de cada web. Para ver cuáles funcionan desde tu red:

```bash
.venv/bin/python -m findgnga.cli diagnose
```

(o *⚙️ Ajustes → Ejecutar diagnóstico*). Guarda el HTML recibido en
`data/user/snapshots/` para poder afinar los lectores.

### Vigilancia automática

```bash
.venv/bin/python -m findgnga.cli refresh
```

busca las PS5 y tus 5 mejores monitores y avisa de las alertas. Para que lo haga
solo cada 6 horas (cron en macOS/Linux):

```
0 */6 * * * cd /ruta/a/FindGnga && .venv/bin/python -m findgnga.cli refresh >> data/user/refresh.log 2>&1
```

Tests:

```bash
.venv/bin/python -m pytest -q
```

## Estructura

```
findgnga/
  main.py              API FastAPI + web estática (+ guardia del modo demo)
  finder.py            buscador en lenguaje natural y productos relacionados
  bundle.py            packs con presupuesto (mochila por tipos)
  insights.py          alertas, historial de precios, 👍/🙈, métricas
  vision.py            reconocer el escritorio por foto (Claude)
  demo.py              datos de ejemplo y modo demo
  desk.py, devices.py  escritorio, catálogo de modelos y compatibilidad
  search.py            ranking de monitores y PS5
  scoring/monitors.py  notas de calidad y compatibilidad (con motivos)
  discover.py          catálogo vivo (lo más vendido y mejor valorado por tipo)
  media.py             enlaces de fotos y valoraciones (sin descargar imágenes)
  pricing/             precio final (envío, cupones), lectura en la tienda, Chollometro
  providers/           búsqueda multi-fuente: engine, serpapi, pccomponentes, rebuy, aliexpress (API oficial, beta), chollometro, verify…
  price_index.py       índice propio de anuncios
  shopcheck.py         detector de tiendas falsas
  predict.py           predicción de bajadas y plan de ahorro
  settings.py          ajustes (claves, fuentes, alertas)
  cli.py               refresh / diagnose / doctor / export / import / checkshop / demo
data/                  catálogos editables (monitores, consolas, accesorios, tiendas, eventos, mesas)
  user/                tus datos (no se sube a git)
web/                   interfaz: app.js, desk-view.js, panel.js, media.js, motion.js, desk3d.js, styles.css
  vendor/              Three.js r160 y GSAP 3 + Flip copiados (sin CDN ni npm)
tests/                 pytest
```

## Próximos pasos posibles

- Avisos por email/Telegram además de los del navegador.
- Afinar los lectores beta con los HTML guardados por el diagnóstico.
- Más categorías (portátiles, SSD, auriculares…) reutilizando el mismo motor.
- Adaptadores específicos por tienda cuando la lectura genérica no baste.
