(() => {
  'use strict';
  // Android draws its own startup screen from the 512 px icon and the launcher icon from a smaller one.
  // Only there the largest icon is the BlinQ logo; computers would show it as the app icon.
  // With "Desktop site" on, an Android phone reports plain Linux, but still has a small touch screen.
  if (/\bAndroid\b/.test(navigator.userAgent) || (/\bLinux\b/.test(navigator.userAgent) && navigator.maxTouchPoints > 0 &&
      Math.min(screen.width, screen.height) < 700)) {
    document.querySelector('link[rel="manifest"]')?.setAttribute('href', '/manifest-android.webmanifest');
  }

  const buttons = [...document.querySelectorAll('[data-blinq-install]')];
  if (!buttons.length) return;

  const copy = {
    sk: 'Nainštalovať BlinQ',
    cz: 'Nainstalovat BlinQ',
    en: 'Install BlinQ',
    de: 'BlinQ installieren',
    pl: 'Zainstaluj BlinQ',
    hu: 'BlinQ telepítése'
  };
  const locale = new URLSearchParams(location.search).get('lang')?.toLowerCase();
  const installedMode = window.matchMedia('(display-mode: standalone)');
  const isStandalone = () => installedMode.matches || navigator.standalone === true;
  let installEvent = null;
  let busy = false;
  let installed = false;

  function updateButtons() {
    for (const button of buttons) {
      button.hidden = installed || isStandalone() || !installEvent;
      button.disabled = busy;
    }
  }

  window.addEventListener('beforeinstallprompt', event => {
    if (installed || isStandalone() || typeof event.prompt !== 'function') return;
    event.preventDefault();
    installEvent = event;
    updateButtons();
  });

  window.addEventListener('appinstalled', () => {
    installed = true;
    installEvent = null;
    updateButtons();
  });

  installedMode.addEventListener?.('change', updateButtons);
  for (const button of buttons) {
    const label = button.querySelector('[data-blinq-install-label]') || button;
    label.textContent = Object.hasOwn(copy, locale) ? copy[locale] : copy.sk;
    button.addEventListener('click', async () => {
      if (!installEvent || busy || installed || isStandalone()) return;
      const event = installEvent;
      installEvent = null; // A browser prompt may be used only once.
      busy = true;
      updateButtons();
      try {
        await event.prompt(); // Called directly from the user's click.
      } catch {
        // The browser menu remains available if the native prompt cannot open.
      } finally {
        busy = false;
        updateButtons();
      }
    });
  }
})();
