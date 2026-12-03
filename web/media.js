/* FindGnga – fotos de producto (v1.1)
   La foto se carga DIRECTAMENTE desde la tienda (PcComponentes, Google Shopping, AliExpress): el servidor sólo
   guarda el enlace, nunca la imagen. Mientras carga hay un hueco del mismo tamaño (sin saltos); si la tienda no
   deja verla o el enlace caduca, se pinta una ilustración propia del tipo de producto en lugar de un icono roto.
   Diseño (skill ui-ux-pro-max): «placa» clara con esquinas redondeadas detrás de la foto (las fotos de tienda
   tienen fondo blanco y sobre el cristal oscuro quedarían como un recorte), aspect-ratio fijo, carga diferida,
   fundido al aparecer y crédito de la tienda. */
"use strict";

const ILLUS = {
  keyboard: `<rect x="5" y="20" width="54" height="26" rx="5"/><path d="M12 28h4M20 28h4M28 28h4M36 28h4M44 28h8M12 34h6M22 34h4M30 34h4M38 34h4M46 34h6M18 40h28"/>`,
  mouse: `<rect x="20" y="8" width="24" height="44" rx="12"/><path d="M32 8v15M20 24h24"/>`,
  headset: `<path d="M13 40v-8a19 19 0 0 1 38 0v8"/><rect x="9" y="36" width="11" height="17" rx="4"/><rect x="44" y="36" width="11" height="17" rx="4"/>`,
  light: `<rect x="10" y="12" width="44" height="7" rx="3.5"/><path d="M32 19v4M18 26l-3 5M32 27v6M46 26l3 5"/><rect x="8" y="36" width="48" height="18" rx="3"/>`,
  webcam: `<circle cx="32" cy="27" r="15"/><circle cx="32" cy="27" r="6"/><path d="M32 42v8M22 52h20"/>`,
  hub: `<rect x="14" y="20" width="40" height="22" rx="7"/><path d="M4 31h10M22 28h6v6h-6zM33 28h5v6h-5zM43 29h5v4h-5z"/>`,
  charger: `<rect x="17" y="18" width="30" height="32" rx="7"/><path d="M26 9v9M38 9v9M34 25l-6 9h8l-6 9"/>`,
  cable: `<path d="M8 50c14 0 10-36 26-36s10 30 22 30"/><rect x="4" y="46" width="9" height="8" rx="2"/><rect x="51" y="40" width="9" height="8" rx="2"/>`,
  arm: `<path d="M14 54h16M22 54V40l12-12 10 4"/><circle cx="22" cy="40" r="2.5"/><circle cx="34" cy="28" r="2.5"/><rect x="40" y="16" width="18" height="26" rx="2" transform="rotate(8 49 29)"/>`,
  stand: `<path d="M10 50l32-14M42 36l10 14M14 48l28-30h10"/><path d="M42 18l-6 18"/>`,
  mousepad: `<rect x="5" y="16" width="54" height="34" rx="7"/><rect x="38" y="24" width="12" height="18" rx="6"/>`,
  speakers: `<rect x="8" y="12" width="18" height="40" rx="4"/><rect x="38" y="12" width="18" height="40" rx="4"/><circle cx="17" cy="38" r="6"/><circle cx="47" cy="38" r="6"/><circle cx="17" cy="21" r="2.5"/><circle cx="47" cy="21" r="2.5"/>`,
  storage: `<rect x="16" y="8" width="32" height="48" rx="6"/><path d="M22 46h20"/><circle cx="40" cy="16" r="2"/>`,
  phone_acc: `<rect x="22" y="6" width="20" height="38" rx="4"/><path d="M14 56h36M32 44v12M29 10h6"/>`,
  ps5_acc: `<path d="M16 24h32a10 10 0 0 1 10 10l2 12a6 6 0 0 1-10 4l-6-6H20l-6 6a6 6 0 0 1-10-4l2-12a10 10 0 0 1 10-10z"/><path d="M18 32v8M14 36h8"/><circle cx="44" cy="33" r="2"/><circle cx="48" cy="38" r="2"/>`,
  monitor: `<rect x="6" y="10" width="52" height="32" rx="3"/><path d="M32 42v8M22 52h20"/>`,
  console: `<path d="M24 6h10l6 46H18z"/><path d="M34 6c8 4 10 30 6 46"/>`,
  other: `<rect x="12" y="16" width="40" height="34" rx="5"/><path d="M12 26h40M28 16v10M36 16v10"/>`,
};
const illus = (kind) => `<svg class="pimg-illus" viewBox="0 0 64 64" fill="none" stroke="currentColor" stroke-width="2.6"
  stroke-linecap="round" stroke-linejoin="round" focusable="false" aria-hidden="true">${ILLUS[kind] || ILLUS.other}</svg>`;

/** Foto de producto. m = { image, image_source } (o null → ilustración). size: sm (miniatura) | md | lg.
 *  `flip`: mismo valor en la miniatura y en la foto grande para que una «crezca» hasta la otra. */
function prodImg(m, kind, { size = "md", name = "", flip = "", credit = size !== "sm" } = {}) {
  const fid = flip ? ` data-flip-id="${esc(flip)}"` : "";
  if (!m?.image) return `<figure class="pimg pimg-${size} is-illus"${fid} aria-hidden="true">${illus(kind)}</figure>`;
  const alt = size === "sm" ? "" : `Foto de ${name}`;  // la miniatura va junto al nombre: decorativa
  return `<figure class="pimg pimg-${size}"${fid}>
    <img src="${esc(m.image)}" alt="${esc(alt)}" loading="lazy" decoding="async" referrerpolicy="no-referrer" draggable="false">
    <span class="pimg-fallback" aria-hidden="true">${illus(kind)}</span>
    ${credit && m.image_source ? `<figcaption>Foto: ${esc(m.image_source)}</figcaption>` : ""}</figure>`;
}

/** «★ 4,7 · 7.801 opiniones» o «96 % positivas · 1.204 ventas» (AliExpress). Vacío si no hay valoración real. */
function ratingLine(m, { short = false } = {}) {
  if (!m?.rating) return "";
  const n = (x) => Number(x).toLocaleString("es-ES");
  const stars = m.positive ? `${Math.round(m.positive)} % positivas` : `★ ${String(m.rating).replace(".", ",")}`;
  const count = m.sales ? `${n(m.sales)} ventas` : m.reviews ? `${n(m.reviews)} opiniones` : "";
  const label = `${m.positive ? "" : "Valoración "}${stars}${count ? `, ${count}` : ""}${m.rating_source ? ` en ${m.rating_source}` : ""}`;
  return `<span class="rating" title="${esc(label)}"><span class="sr-only">${esc(label)}</span><span aria-hidden="true">${esc(stars)}${count && !short ? ` · ${esc(count)}` : ""}</span></span>`;
}

/* Carga y errores de TODAS las fotos (también las que se pintan después): fundido al cargar, ilustración si falla */
document.addEventListener("load", (e) => {
  const img = e.target;
  if (img.tagName === "IMG" && img.parentElement?.classList.contains("pimg")) img.parentElement.classList.add("loaded");
}, true);
document.addEventListener("error", (e) => {
  const img = e.target;
  if (img.tagName !== "IMG" || !img.parentElement?.classList.contains("pimg")) return;
  const fig = img.parentElement;
  fig.classList.add("is-illus", "failed");
  fig.setAttribute("aria-hidden", "true");
  img.remove();  // ni icono roto ni texto alternativo de una foto que no existe
}, true);

window.FG = Object.assign(window.FG || {}, { prodImg, ratingLine, illus });
