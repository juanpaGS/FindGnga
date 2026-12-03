/* FindGnga v1.0 · 📊 Mi panel: alertas de precio con su gráfica, métricas del proyecto y avisos del navegador.
   Diseño (skill ui-ux-pro-max): rejilla «bento» de tarjetas legibles (el cristal queda para la navegación),
   estados con icono + texto (nunca sólo color), gráfica de línea con área al 20 % y resumen en texto,
   objetivos táctiles ≥ 44 px y región viva para lectores de pantalla. */
"use strict";

const ALERT_STATUS = {
  hit: ["✅", "Alcanzada", "st-hit"], near: ["🔥", "Casi (≤ 5 %)", "st-near"],
  waiting: ["⏳", "Esperando", "st-wait"], unknown: ["❔", "Sin precio comprobado", "st-unk"],
};
const fmtDate = (iso) => (iso ? new Date(iso).toLocaleString("es-ES", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }) : "nunca");
const fmtDay = (d) => new Date(d + "T12:00:00").toLocaleDateString("es-ES", { day: "numeric", month: "short" });

/** Gráfica de precio (SVG, sin librerías). `hist` = /api/history; `target` dibuja la línea de tu alerta.
    Devuelve la gráfica + un resumen en texto (accesible y útil también sin mirar el dibujo). */
function sparkline(hist, { target = null, w = 280, h = 64, label = "Evolución del precio" } = {}) {
  const pts = hist?.points || [];
  if (pts.length < 2) {
    return `<p class="small muted spark-empty">${pts.length === 1 ? `Un solo precio visto: <b>${eur(pts[0].price)}</b> (${fmtDay(pts[0].date)}). La gráfica aparece con 2 días o más.`
      : "Aún no hay precios guardados. Pulsa «Buscar precio ahora» para empezar el historial."}</p>`;
  }
  const prices = pts.map((p) => p.price), lo = Math.min(...prices, target ?? Infinity), hi = Math.max(...prices, target ?? -Infinity);
  const pad = 6, span = hi - lo || 1;
  const t0 = new Date(pts[0].date).getTime(), t1 = new Date(pts.at(-1).date).getTime(), tspan = t1 - t0 || 1;
  const X = (d) => pad + ((new Date(d).getTime() - t0) / tspan) * (w - 2 * pad);
  const Y = (v) => pad + (1 - (v - lo) / span) * (h - 2 * pad);
  const line = pts.map((p, i) => `${i ? "L" : "M"}${X(p.date).toFixed(1)},${Y(p.price).toFixed(1)}`).join(" ");
  const area = `${line} L${X(pts.at(-1).date).toFixed(1)},${h - pad} L${X(pts[0].date).toFixed(1)},${h - pad} Z`;
  const minP = pts.reduce((a, b) => (b.price < a.price ? b : a));
  const trend = { down: "📉 bajando", up: "📈 subiendo", flat: "➡️ estable" }[hist.trend] || "";
  const desc = `${label}: ${pts.length} días, mínimo ${eur(hist.min)} el ${fmtDay(minP.date)} en ${minP.store || "—"}, máximo ${eur(hist.max)}, último ${eur(hist.last)}${target ? `, tu alerta ${eur(target)}` : ""}.`;
  return `<figure class="spark">
    <svg viewBox="0 0 ${w} ${h}" width="100%" height="${h}" preserveAspectRatio="none" role="img" aria-label="${esc(desc)}">
      <path d="${area}" class="spark-area"/><path d="${line}" class="spark-line" vector-effect="non-scaling-stroke"/>
      ${target ? `<line x1="${pad}" x2="${w - pad}" y1="${Y(target).toFixed(1)}" y2="${Y(target).toFixed(1)}" class="spark-target" vector-effect="non-scaling-stroke"/>` : ""}
      <circle cx="${X(minP.date).toFixed(1)}" cy="${Y(minP.price).toFixed(1)}" r="3" class="spark-min"/>
      <circle cx="${X(pts.at(-1).date).toFixed(1)}" cy="${Y(pts.at(-1).price).toFixed(1)}" r="3" class="spark-last"/>
    </svg>
    <figcaption class="small spark-cap"><span>Mín. <b>${eur(hist.min)}</b></span><span>Máx. ${eur(hist.max)}</span>
      <span>Último <b>${eur(hist.last)}</b></span><span>${trend}</span>${target ? `<span class="spark-key">┄ tu alerta ${eur(target)}</span>` : ""}</figcaption>
  </figure>`;
}

/* ------------------------------------------------------------------ avisos del navegador */

const SEEN_KEY = "findgnga-alert-seen";
function notifyHits(rows) {
  let seen = {};
  try { seen = JSON.parse(localStorage.getItem(SEEN_KEY) || "{}"); } catch (e) { /* vacío */ }
  const fresh = rows.filter((r) => r.status === "hit" && seen[r.product_id] !== r.current);
  fresh.forEach((r) => {
    seen[r.product_id] = r.current;
    const body = `${eur(r.current)}${r.store ? " en " + r.store : ""} (tu alerta: ${eur(r.target)})`;
    if ("Notification" in window && Notification.permission === "granted") {
      const n = new Notification(`🔔 ${r.name} ha bajado`, { body, tag: "fg-" + r.product_id });
      n.onclick = () => { window.focus(); go("panel"); };
    }
    toast(`🔔 ${r.name}: ${body}`, { type: "ok" });
  });
  try { localStorage.setItem(SEEN_KEY, JSON.stringify(seen)); } catch (e) { /* sin almacenamiento */ }
  return fresh.length;
}

function setNavBadge(n) {
  const a = document.querySelector('#tabs a[data-view="panel"]');
  if (!a) return;
  let b = a.querySelector(".nav-badge");
  if (!n) { b?.remove(); a.removeAttribute("aria-description"); return; }
  if (!b) { b = document.createElement("span"); b.className = "nav-badge"; a.append(b); }
  b.textContent = n;
  a.setAttribute("aria-description", `${n} alerta${n === 1 ? "" : "s"} alcanzada${n === 1 ? "" : "s"}`);
}

/** Cada 10 min mientras la web está abierta mira si el comprobador del servidor encontró bajadas. */
async function pollAlerts() {
  try { const r = await api("/api/alerts"); setNavBadge(r.hits); notifyHits(r.items); } catch (e) { /* servidor parado */ }
}
setTimeout(pollAlerts, 4000);
setInterval(() => { if (!document.hidden) pollAlerts(); }, 600000);

/* ------------------------------------------------------------------ vista */

function alertRow(r) {
  const [ic, txt, cls] = ALERT_STATUS[r.status] || ALERT_STATUS.unknown;
  const id = esc(r.product_id);
  return `<li class="alert-row ${cls}">
    <div class="alert-head">
      <span class="alert-name">${FG.prodImg(r.media, r.kind || (r.category === "monitor" ? "monitor" : r.category === "console" ? "console" : "other"), { size: "sm" })} <b>${esc(r.name)}</b></span>
      <span class="status-badge ${cls}"><span aria-hidden="true">${ic}</span> ${txt}</span>
    </div>
    <div class="alert-nums">
      <div><span class="small muted">Tu alerta</span><b class="big-num">${eur(r.target)}</b></div>
      <div><span class="small muted">Mejor precio fiable</span><b class="big-num">${r.current != null ? eur(r.current) : "—"}</b>
        ${r.store ? `<span class="small">${r.url ? `<a href="${esc(r.url)}" target="_blank" rel="noopener">${esc(r.store)} ↗</a>` : esc(r.store)}</span>` : ""}</div>
      <div><span class="small muted">${r.gap == null ? "" : r.gap <= 0 ? "Por debajo" : "Falta"}</span>
        <b class="big-num">${r.gap == null ? "" : eur(Math.abs(r.gap))}</b>${r.ref_price ? `<span class="small muted">PVP ref. ${eur(r.ref_price)}</span>` : ""}</div>
    </div>
    ${sparkline(r.history, { target: r.target, label: `Precio de ${r.name}` })}
    <form class="alert-edit" data-alert="${id}">
      <label>Avisarme por debajo de <input type="number" min="1" step="0.01" inputmode="decimal" value="${r.target}" aria-label="Precio objetivo de ${esc(r.name)} en euros"> €</label>
      <button class="secondary small" type="submit">Guardar</button>
      <button class="ghost small" type="button" data-live="${id}">🔎 Buscar precio ahora</button>
      <button class="ghost small danger" type="button" data-unalert="${id}">Quitar alerta</button>
    </form>
    <div data-live-out="${id}"></div>
    <p class="small muted">Comprobado: ${fmtDate(r.checked_at)}${r.last_hit ? ` · última vez alcanzada: ${fmtDate(r.last_hit.date)} a ${eur(r.last_hit.price)}` : ""}</p>
  </li>`;
}

function tile(icon, label, value, sub = "", cls = "") {
  return `<div class="tile ${cls}"><span class="tile-label"><span aria-hidden="true">${icon}</span> ${label}</span>
    <b class="tile-value">${value}</b>${sub ? `<span class="small muted">${sub}</span>` : ""}</div>`;
}

async function viewPanel() {
  app.innerHTML = `<h1>📊 Mi panel</h1>
    <p class="muted">Tus alertas de precio y lo que FindGnga ha encontrado hasta hoy. Los ahorros comparan con el precio de referencia
      (PVP u <b>orientativo</b>) y sólo cuentan precios fiables: sin tiendas sospechosas ni precios imposibles.</p>
    <div id="panelOut">${skeleton("cards", { n: 3, label: "Cargando tu panel…" })}</div>`;
  const out = $("#panelOut");
  let first = true;
  async function load() {
    try {
      const [al, m] = await Promise.all([api("/api/alerts"), api("/api/metrics")]);
      state.settings = state.settings || await api("/api/settings");
      setNavBadge(al.hits);
      const perm = "Notification" in window ? Notification.permission : "unsupported";
      const u = m.serpapi || {};
      out.innerHTML = `
      <section class="bento" aria-label="Resumen">
        ${tile("💶", "Ahorro encontrado", eur(m.savings_total), `${m.savings_avg_pct} % de media frente al precio de referencia`, "tile-wide tile-accent")}
        ${tile("🔔", "Alertas", `${al.hits}/${al.items.length}`, "alcanzadas / activas")}
        ${tile("📦", "Productos vigilados", m.tracked_products, `${m.history_points} precios guardados`)}
        ${tile("🏬", "Ofertas leídas", m.offers, `${m.price_index.listings} anuncios en el índice propio`)}
        ${tile("🚩", "Tiendas sospechosas", m.suspicious, m.suspicious ? "nunca salen como «mejor precio»" : "ninguna detectada", m.suspicious ? "tile-warn" : "")}
        ${tile("🔑", "SerpApi este mes", u.used ?? 0, `${u.saved ?? 0} ahorradas con la caché${u.quota_out ? " · ⚠️ plan agotado" : ""}`)}
      </section>

      <section class="panel" aria-labelledby="alTitle">
        <div class="panel-head"><h2 id="alTitle">🔔 Alertas de precio</h2>
          <div class="actions">
            ${perm === "default" ? `<button class="ghost small" id="askNotif">🔔 Activar avisos del navegador</button>` : ""}
            <button class="primary" id="checkNow" ${al.items.length ? "" : "disabled"}>🔄 Comprobar ahora</button></div></div>
        <p class="small muted">Última comprobación: <b>${fmtDate(al.last_check)}</b> ·
          ${al.auto_hours ? `automática cada ${al.auto_hours} h mientras FindGnga está abierto` : "comprobación automática apagada"}
          (<a href="#settings" data-go="settings">cambiar</a>)
          ${perm === "denied" ? " · Los avisos del navegador están bloqueados: actívalos en los permisos del sitio." : ""}</p>
        <div id="checkOut" aria-live="polite"></div>
        ${al.items.length ? `<ul class="alert-list">${al.items.map(alertRow).join("")}</ul>`
          : `<div class="empty"><p>No tienes alertas. En cualquier producto pulsa <b>🔔 Alerta de precio</b> y escribe cuánto quieres pagar: aquí verás
              su gráfica y te avisaremos cuando baje.</p><button class="secondary" data-go="accessories">🧩 Ver accesorios</button></div>`}
      </section>

      <div class="bento bento-2">
        <section class="panel" aria-labelledby="svTitle"><h2 id="svTitle">💶 Donde más se ahorra</h2>
          ${m.top_savings.length ? `<table class="data"><caption class="sr-only">Mayores ahorros frente al precio de referencia</caption>
            <thead><tr><th scope="col">Producto</th><th scope="col">Referencia</th><th scope="col">Mejor visto</th><th scope="col">Ahorro</th></tr></thead>
            <tbody>${m.top_savings.map((s) => `<tr><td>${esc(s.name)}</td><td>${eur(s.ref_price)}</td><td><b>${eur(s.best)}</b></td>
              <td class="${s.saving > 0 ? "pos" : "neg"}">${s.saving > 0 ? "−" : "+"}${eur(Math.abs(s.saving))} <span class="small">(${s.pct} %)</span></td></tr>`).join("")}</tbody></table>`
            : `<p class="muted small">Busca precios de algún producto para empezar a medir el ahorro.</p>`}
        </section>
        <section class="panel" aria-labelledby="srcTitle"><h2 id="srcTitle">🔌 Fuentes</h2>
          ${m.sources.length ? `<table class="data"><caption class="sr-only">Ofertas por fuente</caption>
            <thead><tr><th scope="col">Fuente</th><th scope="col">Ofertas</th><th scope="col">Productos</th><th scope="col">Última</th></tr></thead>
            <tbody>${m.sources.map((s) => `<tr><td>${esc(PROVIDER_NAMES?.[s.source] || s.source)}</td><td>${s.offers}</td><td>${s.products}</td>
              <td class="small">${s.last ? fmtDate(s.last) : "—"}</td></tr>`).join("")}</tbody></table>` : `<p class="muted small">Sin datos todavía.</p>`}
          ${m.suspicious_stores.length ? `<h3 class="small">🚩 Tiendas marcadas como sospechosas</h3>
            <div class="chips">${m.suspicious_stores.map((s) => `<span class="chip chip-warn">${esc(s)}</span>`).join("")}</div>` : ""}
          <p class="small muted">Tus gustos: 👍 ${m.feedback.like || 0} · 🙈 ${m.feedback.hide || 0} ocultos — la búsqueda y los packs los tienen en cuenta.</p>
        </section>
      </div>`;
      bindResultActions(out, load);
      if (first) { first = false; FG.fx?.livePanel(out); }
      $("#askNotif") && ($("#askNotif").onclick = async () => {
        const p = await Notification.requestPermission();
        toast(p === "granted" ? "Avisos activados" : "Avisos no activados"); load();
      });
      $("#checkNow") && ($("#checkNow").onclick = async (e) => {
        e.target.disabled = true; e.target.setAttribute("aria-busy", "true");
        $("#checkOut").innerHTML = skeleton("lines", { n: 2, label: "Buscando el precio de hoy de cada alerta…" });
        announce("Comprobando alertas, puede tardar un poco");
        try {
          const r = await api("/api/alerts/check", { method: "POST" });
          const n = notifyHits(r.items);
          const errs = Object.keys(r.check?.errors || {}).length;
          announce(`${r.hits} alertas alcanzadas${n ? `, ${n} nuevas` : ""}`);
          await load();
          $("#checkOut").innerHTML = `<p class="small" role="status">✓ Comprobado: ${r.hits} de ${r.items.length} alcanzadas${n ? ` (${n} nuevas)` : ""}${errs ? ` · ${errs} con error de búsqueda` : ""}.</p>`;
        } catch (err) { $("#checkOut").innerHTML = `<p class="error" role="alert">${esc(err.message)}</p>`; e.target.disabled = false; }
      });
      out.querySelectorAll("form[data-alert]").forEach((f) => f.onsubmit = async (e) => {
        e.preventDefault();
        const price = parseFloat(f.querySelector("input").value);
        if (!(price > 0)) { toast("Escribe un precio válido", { type: "error" }); return; }
        const r = await api(`/api/targets/${f.dataset.alert}`, { method: "PUT", body: { price } });
        state.settings.targets = r.targets; toast(`Alerta: por debajo de ${eur(price)}`); load();
      });
      out.querySelectorAll("[data-unalert]").forEach((b) => b.onclick = async () => {
        const r = await api(`/api/targets/${b.dataset.unalert}`, { method: "PUT", body: { price: null } });
        state.settings.targets = r.targets; toast("Alerta quitada"); load();
      });
    } catch (e) { out.innerHTML = `<p class="error" role="alert">No se pudo cargar el panel: ${esc(e.message)}</p>`; }
  }
  await load();
}

VIEWS.panel = viewPanel;
