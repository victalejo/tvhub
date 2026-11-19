// Navegación tipo TV para páginas hechas para mouse (p. ej. Netflix web).
// window.__tvnav(dir) mueve un recuadro de selección entre elementos clicables;
// devuelve false si la página debe recibir la tecla nativa (p. ej. en el reproductor).
(() => {
  if (window.__tvnav) return;

  const SELECTOR = [
    'a[href]', 'button', 'input', 'select', 'textarea', 'summary',
    '[role="button"]', '[role="link"]', '[role="tab"]', '[role="menuitem"]', '[role="option"]',
    '[tabindex]:not([tabindex="-1"])',
  ].join(',');
  const MIN_SIZE = 12;
  let current = null;
  let ring = null;

  const visible = (el) => {
    const r = el.getBoundingClientRect();
    if (r.width < MIN_SIZE || r.height < MIN_SIZE) return false;
    if (r.bottom < -innerHeight || r.top > innerHeight * 2) return false;
    if (r.right < 0 || r.left > innerWidth) return false;
    const st = getComputedStyle(el);
    return st.visibility !== 'hidden' && st.display !== 'none' && Number(st.opacity) > 0.05;
  };

  // Si hay una ventana emergente abierta, solo se navega dentro de ella.
  const scope = () => {
    const dialogs = [...document.querySelectorAll('[role="dialog"], [aria-modal="true"], dialog[open]')]
      .filter(visible);
    return dialogs[dialogs.length - 1] || document;
  };

  // Un clicable dentro de otro clicable cuenta una sola vez (el de afuera).
  const candidates = () => [...scope().querySelectorAll(SELECTOR)]
    .filter((el) => !el.disabled && visible(el))
    .filter((el, _, all) => !all.some((o) => o !== el && o.contains(el)));

  const inScope = (el) => {
    const s = scope();
    return s === document || s.contains(el);
  };

  const center = (r) => ({ x: r.left + r.width / 2, y: r.top + r.height / 2 });

  const playerActive = () => {
    const v = [...document.querySelectorAll('video')].find((x) => {
      const r = x.getBoundingClientRect();
      // Solo un reproductor a pantalla completa; los avances de la portada no cuentan.
      return r.width >= innerWidth * 0.9 && r.height >= innerHeight * 0.9;
    });
    return Boolean(v);
  };

  const drawRing = () => {
    if (!current || !current.isConnected) { if (ring) ring.style.opacity = '0'; return; }
    if (!ring || !ring.isConnected) {
      ring = document.createElement('div');
      ring.style.cssText = 'position:fixed;z-index:2147483646;pointer-events:none;' +
        'border:4px solid #fff;border-radius:8px;box-shadow:0 0 0 3px rgba(0,0,0,.6),0 0 24px rgba(255,255,255,.5);' +
        'transition:all .12s ease';
      (document.body || document.documentElement).appendChild(ring);
    }
    const r = current.getBoundingClientRect();
    Object.assign(ring.style, {
      left: `${r.left - 4}px`, top: `${r.top - 4}px`,
      width: `${r.width + 8}px`, height: `${r.height + 8}px`, opacity: '1',
    });
  };

  const select = (el) => {
    current = el;
    el.scrollIntoView({ block: 'nearest', inline: 'nearest', behavior: 'smooth' });
    try { el.focus({ preventScroll: true }); } catch (_) { /* no enfocable */ }
    drawRing();
    setTimeout(drawRing, 350); // tras el scroll suave
  };

  // Elige el candidato más cercano en la dirección pedida, penalizando el desvío lateral.
  const nearest = (from, dir) => {
    const a = center(from.getBoundingClientRect());
    let best = null;
    let bestScore = Infinity;
    for (const el of candidates()) {
      if (el === from) continue;
      const b = center(el.getBoundingClientRect());
      const dx = b.x - a.x;
      const dy = b.y - a.y;
      const main = { right: dx, left: -dx, down: dy, up: -dy }[dir];
      const side = dir === 'left' || dir === 'right' ? Math.abs(dy) : Math.abs(dx);
      if (main <= 4) continue;
      const score = main + side * 2.5;
      if (score < bestScore) { bestScore = score; best = el; }
    }
    return best;
  };

  // Al entrar a una pantalla o ventana nueva, empezar en "Reproducir" si existe.
  const PRIMARY = /^(reproducir|reanudar|continuar|play|resume|ver ahora|watch now)\b/i;
  const primary = () => candidates().find((el) =>
    PRIMARY.test((el.innerText || el.getAttribute('aria-label') || '').trim()));

  const firstInView = () => primary() || candidates()
    .map((el) => ({ el, r: el.getBoundingClientRect() }))
    .filter(({ r }) => r.top >= 0 && r.top < innerHeight)
    .sort((p, q) => (p.r.top - q.r.top) || (p.r.left - q.r.left))[0]?.el || null;

  const hideInPlayer = () => {
    if (!playerActive()) return false;
    current = null;
    if (ring) ring.style.opacity = '0';
    return true;
  };
  setInterval(hideInPlayer, 1000);

  window.__tvnav = (dir) => {
    if (hideInPlayer()) return false;
    if (!current || !current.isConnected || !visible(current) || !inScope(current)) {
      const el = firstInView();
      if (!el) return false;
      select(el);
      return true;
    }
    if (dir === 'ok') {
      current.click();
      setTimeout(() => { if (!current || !current.isConnected) current = null; drawRing(); }, 600);
      return true;
    }
    const next = nearest(current, dir);
    if (next) select(next);
    return true;
  };

  addEventListener('scroll', () => requestAnimationFrame(drawRing), { passive: true, capture: true });
  addEventListener('resize', drawRing);
})();
