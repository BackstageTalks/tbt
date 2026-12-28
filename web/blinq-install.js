(() => {
  'use strict';
  // Android draws its own startup screen from the 512 px icon and the launcher icon from a smaller one.
  // Only there the largest icon is the BlinQ logo; computers would show it as the app icon.
  // With "Desktop site" on, an Android phone reports plain Linux, but still has a small touch screen.
  const android = /\bAndroid\b/.test(navigator.userAgent) || (/\bLinux\b/.test(navigator.userAgent) && navigator.maxTouchPoints > 0 &&
      Math.min(screen.width, screen.height) < 700);
  if (android) {
    document.querySelector('link[rel="manifest"]')?.setAttribute('href', '/manifest-android.webmanifest');
  }

  if ('serviceWorker' in navigator) {
    navigator.serviceWorker.register('/blinq-sw.js', {scope: '/', updateViaCache: 'none'})
      .catch(() => console.warn('BlinQ offline screen unavailable'));
  }

  // One place that offers BlinQ as an app: a choice by device under the sign-in window and in Profile.
  const APK = '/assets/app/BlinQ-1.0.2.apk';
  const SITE = 'blinq.is-cool.dev';
  const texts = {
    sk: {title: 'BlinQ ako appka', computer: 'Počítač', here: 'toto zariadenie',
      apk: 'Stiahnuť BlinQ app', android: ['Stiahni a otvor súbor BlinQ.apk.', 'Ak sa Android opýta, povoľ inštaláciu z tohto zdroja.', 'Otvor BlinQ, prihlás sa a povoľ upozornenia.'],
      androidNote: 'Appka potrebuje v telefóne Chrome.',
      ios: ['Otvor BlinQ v prehliadači Safari.', 'Klepni na Zdieľať → Pridať na plochu.', 'Otvor BlinQ z plochy a povoľ upozornenia.'], iosNote: 'Upozornenia fungujú od iOS 16.4.',
      install: 'Nainštalovať BlinQ', pc: ['Otvor BlinQ v Chrome alebo Edge.', 'V riadku s adresou klikni na ikonu inštalácie.'],
      scan: 'Naskenuj telefónom a pokračuj v ňom.', onPc: 'Na počítači otvor'},
    cz: {title: 'BlinQ jako aplikace', computer: 'Počítač', here: 'toto zařízení',
      apk: 'Stáhnout BlinQ app', android: ['Stáhni a otevři soubor BlinQ.apk.', 'Pokud se Android zeptá, povol instalaci z tohoto zdroje.', 'Otevři BlinQ, přihlas se a povol upozornění.'],
      androidNote: 'Aplikace potřebuje v telefonu Chrome.',
      ios: ['Otevři BlinQ v prohlížeči Safari.', 'Klepni na Sdílet → Přidat na plochu.', 'Otevři BlinQ z plochy a povol upozornění.'], iosNote: 'Upozornění fungují od iOS 16.4.',
      install: 'Nainstalovat BlinQ', pc: ['Otevři BlinQ v Chrome nebo Edge.', 'V řádku s adresou klikni na ikonu instalace.'],
      scan: 'Naskenuj telefonem a pokračuj v něm.', onPc: 'Na počítači otevři'},
    en: {title: 'BlinQ as an app', computer: 'Computer', here: 'this device',
      apk: 'Download BlinQ app', android: ['Download and open the file BlinQ.apk.', 'If Android asks, allow installs from this source.', 'Open BlinQ, sign in and allow notifications.'],
      androidNote: 'The app needs Chrome on the phone.',
      ios: ['Open BlinQ in Safari.', 'Tap Share → Add to Home Screen.', 'Open BlinQ from the Home Screen and allow notifications.'], iosNote: 'Notifications work from iOS 16.4.',
      install: 'Install BlinQ', pc: ['Open BlinQ in Chrome or Edge.', 'Click the install icon in the address bar.'],
      scan: 'Scan with your phone and continue there.', onPc: 'On a computer open'},
    de: {title: 'BlinQ als App', computer: 'Computer', here: 'dieses Gerät',
      apk: 'BlinQ-App laden', android: ['Datei BlinQ.apk laden und öffnen.', 'Falls Android fragt, die Installation aus dieser Quelle erlauben.', 'BlinQ öffnen, anmelden und Mitteilungen erlauben.'],
      androidNote: 'Die App benötigt Chrome auf dem Handy.',
      ios: ['BlinQ in Safari öffnen.', 'Teilen → Zum Home-Bildschirm wählen.', 'BlinQ vom Home-Bildschirm öffnen und Mitteilungen erlauben.'], iosNote: 'Mitteilungen funktionieren ab iOS 16.4.',
      install: 'BlinQ installieren', pc: ['BlinQ in Chrome oder Edge öffnen.', 'In der Adresszeile auf das Installationssymbol klicken.'],
      scan: 'Mit dem Handy scannen und dort fortfahren.', onPc: 'Am Computer öffnen'},
    pl: {title: 'BlinQ jako aplikacja', computer: 'Komputer', here: 'to urządzenie',
      apk: 'Pobierz aplikację BlinQ', android: ['Pobierz i otwórz plik BlinQ.apk.', 'Jeśli Android zapyta, zezwól na instalację z tego źródła.', 'Otwórz BlinQ, zaloguj się i zezwól na powiadomienia.'],
      androidNote: 'Aplikacja wymaga Chrome w telefonie.',
      ios: ['Otwórz BlinQ w Safari.', 'Wybierz Udostępnij → Do ekranu początkowego.', 'Otwórz BlinQ z ekranu początkowego i zezwól na powiadomienia.'], iosNote: 'Powiadomienia działają od iOS 16.4.',
      install: 'Zainstaluj BlinQ', pc: ['Otwórz BlinQ w Chrome lub Edge.', 'Kliknij ikonę instalacji w pasku adresu.'],
      scan: 'Zeskanuj telefonem i kontynuuj na nim.', onPc: 'Na komputerze otwórz'},
    hu: {title: 'BlinQ alkalmazásként', computer: 'Számítógép', here: 'ez az eszköz',
      apk: 'BlinQ app letöltése', android: ['Töltsd le és nyisd meg a BlinQ.apk fájlt.', 'Ha az Android kéri, engedélyezd a telepítést ebből a forrásból.', 'Nyisd meg a BlinQ-et, jelentkezz be, és engedélyezd az értesítéseket.'],
      androidNote: 'Az alkalmazáshoz Chrome kell a telefonon.',
      ios: ['Nyisd meg a BlinQ-et Safariban.', 'Koppints: Megosztás → Főképernyőhöz adás.', 'Nyisd meg a BlinQ-et a főképernyőről, és engedélyezd az értesítéseket.'], iosNote: 'Az értesítések iOS 16.4-től működnek.',
      install: 'BlinQ telepítése', pc: ['Nyisd meg a BlinQ-et Chrome-ban vagy Edge-ben.', 'Kattints a telepítés ikonra a címsorban.'],
      scan: 'Olvasd be a telefonoddal, és folytasd ott.', onPc: 'Számítógépen nyisd meg'}
  };
  const locale = new URLSearchParams(location.search).get('lang')?.toLowerCase();
  const copy = Object.hasOwn(texts, locale) ? texts[locale] : texts.sk;
  const installedMode = window.matchMedia('(display-mode: standalone)');
  const isStandalone = () => installedMode.matches || navigator.standalone === true;
  const ios = /iPhone|iPad|iPod/.test(navigator.userAgent) ||
    (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1);
  const device = android ? 'android' : ios ? 'ios' : 'computer';
  const icons = {
    android: '<path d="M6 10v7h12v-7a6 6 0 0 0-12 0ZM8.2 5.4 7 3.5M15.8 5.4 17 3.5M9 17v3.5M15 17v3.5M3.5 11v4M20.5 11v4M9.6 8.8v.1M14.4 8.8v.1"/>',
    ios: '<rect x="7" y="2.8" width="10" height="18.4" rx="2.4"/><path d="M10.6 5.4h2.8M11 18.4h2"/>',
    computer: '<rect x="3.2" y="4.5" width="17.6" height="11.5" rx="1.8"/><path d="M9 20h6M12 16v4"/>'
  };
  const el = (tag, className, text) => {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text) node.textContent = text;
    return node;
  };
  const steps = list => {
    const node = el('ol', 'blinq-app-steps');
    list.forEach(text => node.append(el('li', '', text)));
    return node;
  };

  let installEvent = null;
  let installed = false;
  let hosts = [];

  function guide(choice) {
    if (choice !== device && choice !== 'computer') {    // a phone picked on another device
      const row = el('div', 'blinq-app-scan');
      const code = el('img');
      Object.assign(code, {src: '/assets/app/qr.svg', alt: SITE, width: 116, height: 116});
      const side = el('div');
      side.append(el('strong', '', copy.scan), el('span', '', SITE));
      row.append(code, side);
      return [row];
    }
    if (choice === 'android') {
      const link = el('a', 'blinq-app-action', copy.apk);
      link.href = APK;
      link.download = 'BlinQ.apk';
      return [link, steps(copy.android), el('small', '', copy.androidNote)];
    }
    if (choice === 'ios') return [steps(copy.ios), el('small', '', copy.iosNote)];
    if (device !== 'computer') return [el('p', '', `${copy.onPc} ${SITE}`)];
    if (!installEvent) return [steps(copy.pc)];
    const button = el('button', 'blinq-app-action', copy.install);
    button.type = 'button';
    button.addEventListener('click', async () => {
      const event = installEvent;
      if (!event) return;
      installEvent = null; // A browser prompt may be used only once.
      button.disabled = true;
      try {
        await event.prompt(); // Called directly from the user's click.
      } catch {
        // The browser menu remains available if the native prompt cannot open.
      } finally {
        refresh();
      }
    });
    return [button];
  }

  function paint(host) {
    const choice = host.dataset.choice || '';
    host.querySelectorAll('[data-app-device]').forEach(button =>
      button.setAttribute('aria-expanded', String(button.dataset.appDevice === choice)));
    const body = host.querySelector('.blinq-app-guide');
    body.hidden = !choice;
    body.replaceChildren(...(choice ? guide(choice) : []));
  }

  function refresh() {
    const hide = installed || isStandalone();
    document.querySelectorAll('[data-blinq-install]').forEach(button => { button.hidden = hide; });
    hosts = hosts.filter(host => host.isConnected);
    hosts.forEach(host => {
      host.hidden = hide;
      paint(host);
    });
  }

  function mount(root) {
    root?.querySelectorAll('[data-blinq-app]').forEach(host => {
      if (hosts.includes(host)) return;
      const row = el('div', 'blinq-app-devices');
      for (const [id, name] of [['android', 'Android'], ['ios', 'iPhone'], ['computer', copy.computer]]) {
        const button = el('button', id === device ? 'is-here' : '');
        button.type = 'button';
        button.dataset.appDevice = id;
        if (id === device) button.setAttribute('aria-label', `${name} · ${copy.here}`);
        button.innerHTML = `<svg viewBox="0 0 24 24" aria-hidden="true" focusable="false">${icons[id]}</svg>`;
        button.append(el('span', '', name));
        button.addEventListener('click', () => {
          host.dataset.choice = host.dataset.choice === id ? '' : id;
          paint(host);
          host.querySelector('.blinq-app-guide').scrollIntoView({block: 'nearest'});
        });
        row.append(button);
      }
      const body = el('div', 'blinq-app-guide');
      host.replaceChildren(el('h3', '', copy.title), row, body);
      hosts.push(host);
    });
    refresh();
  }

  window.addEventListener('beforeinstallprompt', event => {
    if (installed || isStandalone() || typeof event.prompt !== 'function') return;
    event.preventDefault();
    installEvent = event;
    refresh();
  });
  window.addEventListener('appinstalled', () => {
    installed = true;
    installEvent = null;
    refresh();
  });
  installedMode.addEventListener?.('change', refresh);
  document.querySelectorAll('[data-blinq-install]').forEach(button => {
    (button.querySelector('[data-blinq-install-label]') || button).textContent = copy.title;
  });
  window.BlinqApp = {mount, device};
  mount(document);
})();

// A running tab keeps its original deployment stamp until the user reloads.
(() => {
  const script = document.currentScript;
  const current = script?.src && new URL(script.src).searchParams.get('deploy');
  if (!/^[a-f0-9]{12}$/.test(current)) return;

  const labels = {
    sk: ['Nová verzia BlinQ', 'Aktualizovať', 'Neskôr', 'Obnovenie trvá len chvíľu'],
    cz: ['Nová verze BlinQ', 'Aktualizovat', 'Později', 'Obnovení trvá jen chvíli'],
    en: ['New BlinQ version', 'Update', 'Later', 'Refreshing takes just a moment'],
    de: ['Neue BlinQ-Version', 'Aktualisieren', 'Später', 'Das Neuladen dauert nur kurz'],
    pl: ['Nowa wersja BlinQ', 'Aktualizuj', 'Później', 'Odświeżenie potrwa chwilę'],
    hu: ['Új BlinQ-verzió', 'Frissítés', 'Később', 'A frissítés csak egy pillanat']
  };
  const locale = new URLSearchParams(location.search).get('lang')?.toLowerCase();
  const [title, update, later, detail] = Object.hasOwn(labels, locale) ? labels[locale] : labels.sk;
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
      const icon = document.createElement('span');
      icon.className = 'blinq-update-icon';
      icon.setAttribute('aria-hidden', 'true');
      icon.innerHTML = '<svg viewBox="0 0 24 24" focusable="false"><path d="M20 11a8 8 0 0 0-14.3-4L4 9M4 4v5h5M4 13a8 8 0 0 0 14.3 4L20 15M20 20v-5h-5"/></svg>';
      const copy = document.createElement('span');
      copy.className = 'blinq-update-copy';
      const heading = document.createElement('strong');
      heading.textContent = title;
      const note = document.createElement('small');
      note.textContent = detail;
      copy.append(heading, note);
      const action = document.createElement('button');
      action.type = 'button';
      action.textContent = update;
      action.addEventListener('click', () => {
        if (!navigator.onLine) return;
        bar.classList.add('is-updating');
        location.reload();
      });
      const close = document.createElement('button');
      close.type = 'button';
      close.innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="m7 7 10 10M17 7 7 17"/></svg>';
      close.setAttribute('aria-label', later);
      close.addEventListener('click', () => {
        dismissed = version;
        document.querySelectorAll('.blinq-update').forEach(el => el.remove());
      });
      bar.append(icon, copy, action, close);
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
