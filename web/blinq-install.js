(() => {
  'use strict';
  // Android draws its own startup screen from the 512 px icon and the launcher icon from a smaller one.
  // Only there the largest icon is the BlinQ logo; computers would show it as the app icon.
  // With "Desktop site" on, an Android phone reports plain Linux, but still has a small touch screen.
  if (/\bAndroid\b/.test(navigator.userAgent) || (/\bLinux\b/.test(navigator.userAgent) && navigator.maxTouchPoints > 0 &&
      Math.min(screen.width, screen.height) < 700)) {
    document.querySelector('link[rel="manifest"]')?.setAttribute('href', '/manifest-android.webmanifest');
  }

  if ('serviceWorker' in navigator) {
    navigator.serviceWorker.register('/blinq-sw.js', {scope: '/', updateViaCache: 'none'})
      .catch(() => console.warn('BlinQ offline screen unavailable'));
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
  const ua = navigator.userAgent;
  const ios = /iPhone|iPad|iPod/.test(ua) ||
    (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1);
  const safari = /Version\/.*Safari\//.test(ua) && !/CriOS|FxiOS|EdgiOS|OPiOS|GSA\//.test(ua);
  const hints = [];
  if (ios && safari && !isStandalone()) {
    const translations = {
      sk: ['Zdieľať → Pridať na plochu', 'Zavrieť'],
      cz: ['Sdílet → Přidat na plochu', 'Zavřít'],
      en: ['Share → Add to Home Screen', 'Close'],
      de: ['Teilen → Zum Home-Bildschirm', 'Schließen'],
      pl: ['Udostępnij → Do ekranu początkowego', 'Zamknij'],
      hu: ['Megosztás → Főképernyőhöz adás', 'Bezárás']
    };
    const [message, close] = Object.hasOwn(translations, locale) ? translations[locale] : translations.sk;
    const key = 'blinq.iosHintDismissed';
    let dismissed = false;
    try { dismissed = localStorage.getItem(key) === '1'; } catch {}
    for (const button of buttons) {
      if (dismissed) break;
      const hint = document.createElement('div');
      hint.className = 'ios-install-hint';
      hint.style.cssText = 'text-align:center;font-size:13px;color:#8cebc4;margin:6px auto';
      const dismiss = document.createElement('button');
      dismiss.type = 'button';
      dismiss.className = 'btn btn-ghost';
      dismiss.setAttribute('aria-label', close);
      dismiss.textContent = '×';
      dismiss.style.cssText = 'margin-left:6px;min-width:36px;min-height:36px';
      dismiss.addEventListener('click', () => {
        hints.forEach(node => node.remove());
        try { localStorage.setItem(key, '1'); } catch {}
      });
      hint.append(message, dismiss);
      const footer = button.closest('footer');
      if (footer) footer.before(hint);
      else button.parentElement.after(hint);
      hints.push(hint);
    }
  }

  let installEvent = null;
  let busy = false;
  let installed = false;

  function updateButtons() {
    hints.forEach(node => { node.hidden = installed || isStandalone(); });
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

// A running tab keeps its original deployment stamp until the user reloads.
(() => {
  const script = document.currentScript;
  const current = script?.src && new URL(script.src).searchParams.get('deploy');
  if (!/^[a-f0-9]{12}$/.test(current)) return;

  const labels = {
    sk: ['Nová verzia', 'Aktualizovať', 'Neskôr'],
    cz: ['Nová verze', 'Aktualizovat', 'Později'],
    en: ['New version', 'Update', 'Later'],
    de: ['Neue Version', 'Aktualisieren', 'Später'],
    pl: ['Nowa wersja', 'Aktualizuj', 'Później'],
    hu: ['Új verzió', 'Frissítés', 'Később']
  };
  const locale = new URLSearchParams(location.search).get('lang')?.toLowerCase();
  const [title, update, later] = Object.hasOwn(labels, locale) ? labels[locale] : labels.sk;
  let dismissed;
  let pending = false;
  let lastCheck = 0;
  let offered;

  function show(version) {
    if (version === offered) return;
    offered = version;
    document.querySelectorAll('.blinq-update').forEach(el => el.remove());
    if (version.startsWith(current) || version === dismissed) return;

    // The modal sign-in screen and the signed-in shell are mutually exclusive.
    for (const host of document.querySelectorAll('#appShell, #authDialog .auth-card')) {
      const bar = document.createElement('div');
      bar.className = 'blinq-update';
      bar.setAttribute('role', 'status');
      const action = document.createElement('button');
      action.type = 'button';
      action.textContent = update;
      action.addEventListener('click', () => {
        if (navigator.onLine) location.reload();
      });
      const close = document.createElement('button');
      close.type = 'button';
      close.textContent = '×';
      close.setAttribute('aria-label', later);
      close.addEventListener('click', () => {
        dismissed = version;
        document.querySelectorAll('.blinq-update').forEach(el => el.remove());
      });
      bar.append(title, action, close);
      host.prepend(bar);
    }
  }

  async function check() {
    if (pending || document.hidden || !navigator.onLine || Date.now() - lastCheck < 60000) return;
    lastCheck = Date.now();
    pending = true;
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 8000);
    try {
      const response = await fetch('/deployment.json', {
        cache: 'no-store', credentials: 'omit', signal: controller.signal
      });
      if (!response.ok) return;
      const {git_sha: version} = await response.json();
      if (navigator.onLine && typeof version === 'string' && /^[a-f0-9]{40}$/.test(version)) show(version);
    } catch {
      // A missed check must never interrupt the current screen.
    } finally {
      clearTimeout(timeout);
      pending = false;
    }
  }

  document.addEventListener('visibilitychange', check);
  window.addEventListener('offline', () => {
    document.querySelectorAll('.blinq-update').forEach(el => el.remove());
    offered = undefined;
    lastCheck = 0;
  });
  window.addEventListener('online', check);
  window.addEventListener('pageshow', event => { if (event.persisted) check(); });
  setInterval(check, 15 * 60 * 1000);
})();
