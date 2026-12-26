/* Separate, explicit opt-in beside account notification preferences.
 * The only subscription write is the user's switch; mounting is read-only. */
(() => {
  const marker = '[data-match-reminders]';
  const installed = new WeakSet();
  const copy = {
    sk: ['Nová ponuka', 'Upozorniť raz pri novej ponuke', 'Ranná ponuka a tipy pridané počas dňa.', 'Zmenu sa nepodarilo uložiť.'],
    cs: ['Nová nabídka', 'Upozornit jednou na novou nabídku', 'Ranní nabídka a tipy přidané během dne.', 'Změnu se nepodařilo uložit.'],
    en: ['New offer', 'Notify once about a new offer', 'The morning offer and picks added during the day.', 'Could not save this setting.'],
  };
  const make = (name, text) => {
    const node = document.createElement(name);
    if (text) node.textContent = text;
    return node;
  };
  const decodeKey = key => Uint8Array.from(
    atob(key.replace(/-/g, '+').replace(/_/g, '/').padEnd(Math.ceil(key.length / 4) * 4, '=')),
    char => char.charCodeAt(0),
  );

  async function mount(anchor) {
    if (installed.has(anchor)) return;
    installed.add(anchor);
    const auth = window.BlinqAuth;
    if (!auth || !('serviceWorker' in navigator) || !('PushManager' in window) || !('Notification' in window)) return;
    try {
      const cfg = await auth.pushConfig();
      if (!cfg?.offer_notifications_ready || !anchor.isConnected) return;
      const existing = await navigator.serviceWorker.getRegistration('/');
      let subscription = existing ? await existing.pushManager.getSubscription() : null;
      const prefs = await auth.pushPreferences(subscription?.endpoint || '');
      if (!anchor.isConnected) return;
      const lang = String(document.documentElement.lang || 'en').slice(0, 2).toLowerCase();
      const t = copy[lang === 'cz' ? 'cs' : lang] || copy.en;
      const card = make('article'), description = make('div'), actions = make('div');
      card.className = 'account-push-card account-offer-card';
      card.setAttribute('aria-label', t[0]);
      const sport = make('b', lang === 'en' ? 'Tennis' : 'Tenis');
      sport.className = 'account-notify-sport';
      description.append(sport, make('h2', t[0]), make('p', t[2]));
      actions.className = 'account-push-actions';
      const label = make('label'), toggle = make('input'), status = make('span');
      toggle.type = 'checkbox';
      toggle.setAttribute('role', 'switch');
      toggle.setAttribute('aria-label', t[1]);
      status.setAttribute('role', 'status');
      let on = prefs?.offers === true, busy = false;
      toggle.checked = on;
      label.append(toggle, document.createTextNode(' ' + t[1]));
      actions.append(label, status);
      card.append(description, actions);
      anchor.after(card);
      toggle.addEventListener('change', async () => {
        if (busy) return;
        busy = true;
        toggle.disabled = true;
        status.textContent = '';
        try {
          if (toggle.checked) {
            if (Notification.permission !== 'granted' && await Notification.requestPermission() !== 'granted')
              throw new Error('device_permission');
            const registration = await navigator.serviceWorker.register('/blinq-sw.js', {scope: '/', updateViaCache: 'none'});
            await navigator.serviceWorker.ready;
            subscription = (await registration.pushManager.getSubscription()) ||
              await registration.pushManager.subscribe({userVisibleOnly: true, applicationServerKey: decodeKey(cfg.public_key)});
            await auth.pushSubscribe(subscription.toJSON(), {channel: 'offers'});
            on = true;
          } else {
            if (!subscription?.endpoint) throw new Error('missing_device');
            await auth.pushUnsubscribe(subscription.endpoint, 'offers');
            on = false;
          }
        } catch {
          status.textContent = t[3];
        } finally {
          toggle.checked = on;
          toggle.disabled = false;
          busy = false;
        }
      });
    } catch { /* Leave existing push controls and preferences untouched. */ }
  }

  function discover(node) {
    if (!(node instanceof Element)) return;
    if (node.matches(marker)) void mount(node);
    node.querySelectorAll(marker).forEach(mount);
  }

  discover(document.body);
  new MutationObserver(records => records.forEach(record => record.addedNodes.forEach(discover)))
    .observe(document.body, {subtree: true, childList: true});
})();
