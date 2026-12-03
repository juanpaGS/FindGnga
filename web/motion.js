/* FindGnga – paquete de animación B «Llamativo» (v1.1), con GSAP 3 + Flip copiados en web/vendor/gsap.
   Pocos momentos y muy marcados (regla de la skill ui-ux-pro-max: 1-2 elementos animados por pantalla):
   1. «Vuela a tu mesa»: la foto del producto sale en arco de la tarjeta hasta la pestaña 🪑 Mi escritorio.
   2. «El precio cae»: el precio orientativo aparece tachado y el real cuenta hacia abajo; destello verde SOLO si
      de verdad es una ganga (alerta cumplida o buen precio).
   3. «La tarjeta se convierte en ficha»: al abrir un producto, su miniatura crece hasta la foto grande.
   4. Resultados que se reordenan deslizándose (filtros y orden) en vez de saltar.
   5. Cristal con reflejo: SOLO la tarjeta destacada se inclina en 3D y el brillo sigue al cursor.
   6. Botón principal magnético (1-2 por pantalla). 7. Panel vivo: cifras que cuentan, gráficas que se dibujan.
   Todo se desactiva con «reducir movimiento», con la pestaña oculta o si GSAP no está (la web funciona igual).
   Salir siempre es más rápido que entrar. */
"use strict";

(() => {
  const G = window.gsap, Flip = window.Flip;
  if (G && Flip) G.registerPlugin(Flip);
  const finePointer = matchMedia("(hover: hover) and (pointer: fine)");
  const off = () => !G || FG.reducedMotion() || document.hidden;
  const EASE = { in: "expo.inOut", out: "expo.out", exit: "power2.in" };

  /* 4 — reordenar/filtrar con Flip. `mutate` cambia el DOM; los que entran aparecen, los que salen se desvanecen. */
  function flip(root, selector, mutate) {
    const els = root ? [...root.querySelectorAll(selector)] : [];
    if (off() || !Flip || !els.length || els.length > 260) { mutate(); return; }
    const state = Flip.getState(els);
    mutate();
    Flip.from(state, {
      duration: 0.55, ease: EASE.in, stagger: 0.012, nested: true, prune: true, simple: true,
      onEnter: (e) => G.fromTo(e, { opacity: 0, y: 10 }, { opacity: 1, y: 0, duration: 0.35, ease: EASE.out, stagger: 0.015 }),
      onLeave: (e) => G.to(e, { opacity: 0, duration: 0.15, ease: EASE.exit }),
    });
  }

  /* 3 — la miniatura (data-flip-id) crece hasta la foto grande del mismo producto */
  function grow(thumb, big) {
    // Sólo transform (nunca position/size): si la animación se corta, la foto se queda en su sitio igualmente.
    if (off() || !thumb || !big) return;
    const a = thumb.getBoundingClientRect(), b = big.getBoundingClientRect();
    if (!a.width || !b.width) return;
    G.fromTo(big, { x: a.left - b.left, y: a.top - b.top, scaleX: a.width / b.width, scaleY: a.height / b.height,
      transformOrigin: "0 0", opacity: 0.5 },
    { x: 0, y: 0, scaleX: 1, scaleY: 1, opacity: 1, duration: 0.55, ease: EASE.out,
      clearProps: "transform,opacity,transformOrigin", onInterrupt: () => G.set(big, { clearProps: "all" }) });
  }

  /* 2 — el precio cae: tacha el orientativo y destaca si es una ganga de verdad */
  function priceDrop(card, from) {
    const fin = card?.querySelector(".price .final");
    if (!fin) return;
    const to = (() => { const m = fin.textContent.replace(/\s/g, "").match(/-?\d[\d.]*(,\d+)?/); return m ? parseFloat(m[0].replace(/\./g, "").replace(",", ".")) : null; })();
    if (from == null || to == null) return;
    const deal = !!card.querySelector(".price .badge.b-rec, .badge.b-cheap");
    if (to < from - 0.5 && !card.querySelector(".price .was")) {
      fin.insertAdjacentHTML("beforebegin", `<s class="was" aria-label="Antes, precio orientativo ${eur(from)}">${eur(from)}</s>`);
    }
    if (off()) { if (deal) card.classList.add("deal-hit-static"); return; }
    const was = card.querySelector(".price .was");
    if (was) G.fromTo(was, { "--strike": 0, opacity: 0, y: 6 }, { "--strike": 1, opacity: 1, y: 0, duration: 0.5, ease: EASE.out });
    if (deal) {
      const tl = G.timeline();
      tl.fromTo(fin, { scale: 1 }, { scale: 1.14, duration: 0.18, ease: "power2.out" })
        .to(fin, { scale: 1, duration: 0.5, ease: "elastic.out(1, 0.45)" });
      card.classList.remove("deal-flash"); void card.offsetWidth; card.classList.add("deal-flash");
      burst(fin);
      if (navigator.vibrate && matchMedia("(pointer: coarse)").matches) navigator.vibrate(18);
    }
  }
  function burst(el) {  // chispas verdes alrededor del precio (decorativas)
    const r = el.getBoundingClientRect(), host = document.body;
    for (let i = 0; i < 10; i++) {
      const s = document.createElement("span");
      s.className = "spark-dot"; s.setAttribute("aria-hidden", "true");
      s.style.left = `${r.left + r.width / 2}px`; s.style.top = `${r.top + r.height / 2}px`;
      host.append(s);
      const a = (i / 10) * Math.PI * 2, d = 34 + Math.random() * 26;
      G.fromTo(s, { x: 0, y: 0, scale: 1, opacity: 1 }, { x: Math.cos(a) * d, y: Math.sin(a) * d, scale: 0.2, opacity: 0,
        duration: 0.7, ease: "power3.out", onComplete: () => s.remove() });
    }
  }

  /* 1 — vuela a tu mesa: copia de la foto en arco hasta la pestaña Mi escritorio. Devuelve una promesa. */
  function flyToDesk(fromEl) {
    const tab = document.querySelector('#tabs a[data-view="desk"]');
    const src = fromEl?.closest("article, li, .br-row, .pack-card")?.querySelector(".pimg") || fromEl;
    if (off() || !tab || !src) return Promise.resolve();
    const a = src.getBoundingClientRect(), b = tab.getBoundingClientRect();
    const ghost = src.cloneNode(true);
    ghost.classList.add("fly-ghost"); ghost.setAttribute("aria-hidden", "true");
    ghost.querySelector("figcaption")?.remove();
    Object.assign(ghost.style, { left: `${a.left}px`, top: `${a.top}px`, width: `${a.width}px`, height: `${a.height}px` });
    document.body.append(ghost);
    const dx = b.left + b.width / 2 - (a.left + a.width / 2), dy = b.top + b.height / 2 - (a.top + a.height / 2);
    const lift = Math.min(160, Math.abs(dy) * 0.35 + 60);
    return new Promise((done) => {
      G.timeline({ onComplete: () => { ghost.remove(); done(); } })
        .to(ghost, { scale: 1.08, boxShadow: "0 24px 60px rgba(0,0,0,.35)", duration: 0.16, ease: "power2.out" })
        .to(ghost, { keyframes: [
          { x: dx * 0.45, y: dy * 0.45 - lift, scale: 0.75, rotation: -10, duration: 0.38, ease: "power2.out" },
          { x: dx, y: dy, scale: 0.12, rotation: 12, opacity: 0.6, duration: 0.42, ease: "power3.in" }] })
        .add(() => tab.classList.add("tab-catch"))
        .fromTo(tab, { scale: 1 }, { scale: 1.16, duration: 0.14, yoyo: true, repeat: 1, ease: "power2.out",
          onComplete: () => setTimeout(() => tab.classList.remove("tab-catch"), 500) });
    });
  }

  /* 5 — inclinación 3D con reflejo (sólo ratón/trackpad y sólo la tarjeta destacada) */
  function tilt(el) {
    if (!el || !G || !finePointer.matches || el._tilt) return;
    el._tilt = true; el.classList.add("tilt");
    const rx = G.quickTo(el, "rotationX", { duration: 0.45, ease: "power3.out" });
    const ry = G.quickTo(el, "rotationY", { duration: 0.45, ease: "power3.out" });
    G.set(el, { transformPerspective: 1000 });
    el.addEventListener("pointermove", (e) => {
      if (off()) return;
      const r = el.getBoundingClientRect(), x = (e.clientX - r.left) / r.width, y = (e.clientY - r.top) / r.height;
      rx((0.5 - y) * 5); ry((x - 0.5) * 7);
      el.style.setProperty("--gx", `${(x * 100).toFixed(1)}%`); el.style.setProperty("--gy", `${(y * 100).toFixed(1)}%`);
    });
    el.addEventListener("pointerleave", () => { rx(0); ry(0); });
  }

  /* 6 — botón magnético: se acerca un poco al cursor (máx. ~6 px) */
  function magnetic(btn) {
    if (!btn || !G || !finePointer.matches || btn._mag) return;
    btn._mag = true; btn.classList.add("magnetic");
    const mx = G.quickTo(btn, "x", { duration: 0.35, ease: "power3.out" }), my = G.quickTo(btn, "y", { duration: 0.35, ease: "power3.out" });
    btn.addEventListener("pointermove", (e) => {
      if (off()) return;
      const r = btn.getBoundingClientRect();
      mx(Math.max(-6, Math.min(6, (e.clientX - r.left - r.width / 2) * 0.22)));
      my(Math.max(-5, Math.min(5, (e.clientY - r.top - r.height / 2) * 0.3)));
    });
    btn.addEventListener("pointerleave", () => { mx(0); my(0); });
  }

  /* 7 — panel vivo: tarjetas en cascada, cifras que cuentan y gráficas que se dibujan */
  function livePanel(root) {
    if (off() || !root) return;
    const tiles = root.querySelectorAll(".bento .tile");
    G.from(tiles, { opacity: 0, y: 16, scale: 0.98, duration: 0.5, ease: EASE.out, stagger: 0.05, clearProps: "all" });
    tiles.forEach((t) => {
      const v = t.querySelector(".tile-value"), node = v && [...v.childNodes].find((n) => n.nodeType === 3 && /\d/.test(n.data));
      if (!node) return;
      const m = node.data.match(/(\d[\d.]*)(,\d+)?/); if (!m) return;
      const final = node.data, target = parseFloat(m[0].replace(/\./g, "").replace(",", ".")), dec = m[2] ? m[2].length - 1 : 0;
      const o = { n: 0 };
      G.to(o, { n: target, duration: 0.9, ease: "power3.out", delay: 0.1,
        onUpdate: () => { node.data = final.replace(m[0], o.n.toLocaleString("es-ES", { minimumFractionDigits: dec, maximumFractionDigits: dec })); },
        onComplete: () => { node.data = final; } });
    });
    root.querySelectorAll(".spark-line").forEach((p, i) => {
      const len = p.getTotalLength?.(); if (!len) return;
      G.fromTo(p, { strokeDasharray: len, strokeDashoffset: len }, { strokeDashoffset: 0, duration: 1.1, delay: 0.15 + i * 0.08,
        ease: "power2.inOut", clearProps: "strokeDasharray,strokeDashoffset" });
    });
    root.querySelectorAll(".spark-area").forEach((p) => G.from(p, { opacity: 0, duration: 0.8, delay: 0.6 }));
  }

  /* Entrada de tarjetas con foto en las listas nuevas (una vez) */
  function cards(els) {
    if (off() || !els?.length) return;
    G.from(els, { opacity: 0, y: 14, duration: 0.45, ease: EASE.out, stagger: 0.04, clearProps: "opacity,transform" });
  }

  FG.fx = { flip, grow, priceDrop, flyToDesk, tilt, magnetic, livePanel, cards, enabled: () => !off() };
})();
