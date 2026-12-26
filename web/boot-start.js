(() => {
  'use strict';
  // The installed phone app continues Android's own startup screen. Chrome lays the first frames out shorter
  // than the final window, so a centred logo jumps down. Remember the final height and centre on it at once.
  const KEY = 'blinq.boot.height';
  if (!window.matchMedia('(max-width:760px) and (display-mode:standalone)').matches) return;
  const shape = `${screen.width}x${screen.height}`;
  let known = 0;
  try {
    const saved = JSON.parse(localStorage.getItem(KEY) || 'null');
    if (saved?.shape === shape && saved.height >= innerHeight && saved.height <= screen.height) known = saved.height;
  } catch { /* Without storage the CSS fallback stays. */ }
  if (known) document.documentElement.style.setProperty('--boot-center', `${known / 2}px`);
  window.addEventListener('load', () => setTimeout(() => {
    // An open keyboard shortens the window; it is not its final height.
    if (/^(INPUT|TEXTAREA|SELECT)$/.test(document.activeElement?.tagName || '')) return;
    try { localStorage.setItem(KEY, JSON.stringify({shape, height: innerHeight})); } catch { /* optional */ }
  }, 2500), {once: true});
})();
