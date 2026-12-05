// Control de reproducción para el celular: window.__tvmedia(acción, número) -> JSON.
// Netflix: API de su reproductor (cambiar video.currentTime a mano da el error M7375).
// Resto (YouTube, HBO Max, Paramount+…): el <video> de la página y sus botones.
// Se redefine en cada orden (es barato): así una versión nueva del hub llega también
// a las páginas que ya estaban abiertas.
(() => {

  const visible = (el) => {
    if (!el || !el.isConnected) return false;
    const r = el.getBoundingClientRect();
    const s = getComputedStyle(el);
    return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none';
  };

  // El video principal: el más largo con imagen (descarta previews y anuncios cortos).
  const video = () => {
    let best = null;
    for (const v of document.querySelectorAll('video')) {
      if (!v.videoWidth && !v.duration) continue;
      if (!best || (v.duration || 0) > (best.duration || 0)) best = v;
    }
    return best;
  };

  const netflix = () => {
    try {
      const vp = window.netflix.appContext.state.playerApp.getAPI().videoPlayer;
      const ids = vp.getAllPlayerSessionIds();
      const id = ids.find((s) => s.startsWith('watch')) || ids[0];
      return id ? vp.getVideoPlayerBySessionId(id) : null;
    } catch (_) {
      return null;
    }
  };

  // Selectores exactos primero (sin exigir que se vean: la barra de Netflix se oculta);
  // luego cualquier botón visible cuyo texto encaje.
  const clickFirst = (selectors, textRe) => {
    for (const sel of selectors) {
      const el = document.querySelector(sel);
      if (el) { el.click(); return true; }
    }
    if (!textRe) return false;
    for (const el of document.querySelectorAll('button, [role="button"], a')) {
      const t = (el.innerText || el.getAttribute('aria-label') || '').trim();
      if (t && t.length < 40 && textRe.test(t) && visible(el)) { el.click(); return true; }
    }
    return false;
  };

  // Reproductor de YouTube (también el de youtube.com/tv) con su API de subtítulos.
  const youtube = () => {
    const p = document.querySelector('.html5-video-player');
    return p && typeof p.isSubtitlesOn === 'function' &&
      typeof p.setOption === 'function' &&
      typeof (p.toggleSubtitlesOn || p.toggleSubtitles) === 'function' ? p : null;
  };

  const nfSubs = (p) => {
    try {
      const list = p.getTimedTextTrackList() || [];
      const cur = p.getTimedTextTrack();
      const isNone = (t) => !t || t.isNoneTrack || /^(off|desactivad|ningun|no )/i.test(t.displayName || '');
      return { list, cur, isNone };
    } catch (_) {
      return null;
    }
  };

  const status = () => {
    const p = netflix();
    if (p) {
      const s = nfSubs(p);
      return {
        present: true, paused: !!p.isPaused(),
        time: (p.getCurrentTime() || 0) / 1000, duration: (p.getDuration() || 0) / 1000,
        subs: s ? !s.isNone(s.cur) : null,
      };
    }
    const v = video();
    if (!v) return { present: false };
    const tracks = [...(v.textTracks || [])].filter((t) => t.kind !== 'metadata');
    const yt = youtube();
    return {
      present: true, paused: v.paused, time: v.currentTime || 0,
      duration: isFinite(v.duration) ? v.duration : 0,
      subs: yt ? !!yt.isSubtitlesOn() : tracks.length ? tracks.some((t) => t.mode === 'showing') : null,
    };
  };

  const toggleSubs = () => {
    const p = netflix();
    if (p) {
      const s = nfSubs(p);
      if (!s || !s.list.length) return 'Este título no tiene subtítulos';
      if (!s.isNone(s.cur)) {
        const off = s.list.find(s.isNone);
        if (!off) return 'No pude quitar los subtítulos';
        p.setTimedTextTrack(off);
      } else {
        const real = s.list.filter((t) => !s.isNone(t));
        const pick = real.find((t) => /^es/i.test(t.bcp47 || '')) || real[0];
        if (!pick) return 'Este título no tiene subtítulos';
        p.setTimedTextTrack(pick);
      }
      return null;
    }
    // YouTube: el reproductor expone su propio interruptor (la tecla «c»).
    const yt = youtube();
    if (yt) {
      // toggleSubtitlesOn solo enciende; para apagar se quita la pista.
      if (yt.isSubtitlesOn()) {
        yt.setOption('captions', 'track', {});
        return yt.isSubtitlesOn() ? 'No pude quitar los subtítulos' : null;
      }
      (yt.toggleSubtitlesOn || yt.toggleSubtitles).call(yt);
      return yt.isSubtitlesOn() ? null : 'Este video no tiene subtítulos';
    }
    const v = video();
    const tracks = v ? [...v.textTracks].filter((t) => t.kind === 'subtitles' || t.kind === 'captions') : [];
    if (tracks.length) {
      const on = tracks.find((t) => t.mode === 'showing');
      tracks.forEach((t) => { t.mode = 'disabled'; });
      if (!on) (tracks.find((t) => /^es/i.test(t.language)) || tracks[0]).mode = 'showing';
      return null;
    }
    if (clickFirst(['[data-testid*="subtitle" i]', '[aria-label*="subtítulos" i]', '[aria-label*="subtitles" i]'], null)) {
      return null;  // abre el menú de subtítulos de la app; se elige con la cruceta
    }
    return 'No encontré los subtítulos de esta app';
  };

  window.__tvmedia = (action, arg) => {
    const p = netflix();
    const v = p ? null : video();
    const none = () => JSON.stringify({ error: 'No hay nada reproduciéndose', state: status() });
    const done = (error, extra) => JSON.stringify({ error: error || null, state: status(), ...(extra || {}) });

    switch (action) {
      case 'status':
        return done(null);
      case 'playpause':
        if (p) { p.isPaused() ? p.play() : p.pause(); return done(null); }
        if (!v) return none();
        if (v.paused) v.play().catch(() => {}); else v.pause();
        return done(null);
      case 'seek':
      case 'seekto': {
        if (!p && !v) return none();
        const cur = p ? p.getCurrentTime() / 1000 : v.currentTime;
        const dur = p ? p.getDuration() / 1000 : (isFinite(v.duration) ? v.duration : cur + Math.abs(arg));
        let to = action === 'seek' ? cur + arg : arg;
        to = Math.max(0, Math.min(to, Math.max(0, dur - 1)));
        if (p) p.seek(Math.round(to * 1000)); else v.currentTime = to;
        return done(null);
      }
      case 'next':
        if (clickFirst([
          '[data-uia="next-episode-seamless-button"]',
          '[data-uia="next-episode-seamless-button-draining"]',
          '[data-uia="control-next"]',
        ], /^(siguiente|próximo|proximo) (episodio|capítulo)|^next episode|^ver siguiente|^up next/i)) return done(null);
        // YouTube y otras: la tecla multimedia «siguiente».
        return done(null, { key: 'next' });
      case 'skip':
        if (clickFirst([
          '[data-uia="player-skip-intro"]',
          '[data-uia="player-skip-recap"]',
          '[data-uia="player-skip-preplay"]',
          '.ytp-ad-skip-button', '.ytp-ad-skip-button-modern', '.ytp-skip-ad-button',
        ], /^(saltar|omitir|skip)\b/i)) return done(null);
        return done('No hay nada que saltar ahora');
      case 'subs':
        return done(toggleSubs());
      default:
        return done('Acción desconocida');
    }
  };
})();
