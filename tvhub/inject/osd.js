// Indicador de volumen sobre cualquier página de la TV: window.__tvosd(porcentaje, silenciado).
(() => {
  if (window.__tvosd) return;
  let box = null;
  let timer = 0;

  const build = () => {
    box = document.createElement('div');
    box.style.cssText = 'position:fixed;z-index:2147483647;pointer-events:none;left:50%;top:5vh;transform:translateX(-50%);' +
      'display:flex;align-items:center;gap:1.2vw;padding:1.2vw 1.6vw;border-radius:1vw;' +
      'background:rgba(12,14,20,.82);color:#fff;font:600 1.5vw/1 system-ui,sans-serif;' +
      'box-shadow:0 1vw 3vw rgba(0,0,0,.5);transition:opacity .25s;opacity:0';
    box.innerHTML = '<span data-i style="font-size:2vw;width:2.4vw;text-align:center"></span>' +
      '<div style="width:16vw;height:.6vw;border-radius:.3vw;background:rgba(255,255,255,.25);overflow:hidden">' +
      '<div data-b style="height:100%;background:#fff;transition:width .15s"></div></div>' +
      '<span data-p style="min-width:3.6vw;text-align:right;font-variant-numeric:tabular-nums"></span>';
    (document.body || document.documentElement).appendChild(box);
  };

  window.__tvosd = (percent, muted) => {
    if (!box || !box.isConnected) build();
    const p = Math.max(0, Math.min(100, Number(percent) || 0));
    box.querySelector('[data-i]').textContent = muted || p === 0 ? '🔇' : p < 50 ? '🔉' : '🔊';
    const bar = box.querySelector('[data-b]');
    bar.style.width = `${p}%`;
    bar.style.background = muted ? 'rgba(255,255,255,.4)' : '#fff';
    box.querySelector('[data-p]').textContent = muted ? 'Silencio' : `${p}%`;
    box.style.opacity = '1';
    clearTimeout(timer);
    timer = setTimeout(() => { box.style.opacity = '0'; }, 2000);
  };
})();
