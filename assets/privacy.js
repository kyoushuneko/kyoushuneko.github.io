(() => {
  'use strict';

  const measurementId = 'G-M75M78D95H';
  const disableKey = 'ga-disable-' + measurementId;
  const preferenceKey = 'kyou_analytics_v1';
  const lifetime = 365 * 24 * 60 * 60;
  let started = false;
  let returnFocus;

  function preference() {
    try {
      const saved = JSON.parse(localStorage.getItem(preferenceKey));
      if (saved && saved.expires > Date.now()) return saved.value;
    } catch {}
    return null;
  }

  function startAnalytics() {
    if (started) return;
    started = true;
    window[disableKey] = false;
    window.dataLayer = window.dataLayer || [];
    window.gtag = function () {
      if (!window[disableKey]) window.dataLayer.push(arguments);
    };
    window.gtag('js', new Date());
    window.gtag('config', measurementId, {
      allow_google_signals: false,
      allow_ad_personalization_signals: false,
      cookie_expires: lifetime,
      cookie_update: false,
    });

    const script = document.createElement('script');
    script.async = true;
    script.src = 'https://www.googletagmanager.com/gtag/js?id=' + measurementId;
    document.head.append(script);
  }

  function stopAnalytics() {
    window[disableKey] = true;
    const domains = ['', location.hostname];
    if (location.hostname.endsWith('.kyoushuneko.com')) domains.push('kyoushuneko.com');

    for (const name of document.cookie.split(';').map(cookie => cookie.trim().split('=')[0])) {
      if (name !== '_ga' && name !== '_ga_M75M78D95H') continue;
      for (const domain of domains) {
        document.cookie = name + '=; Max-Age=0; Path=/' + (domain ? '; Domain=' + domain : '');
      }
    }
  }

  const banner = document.createElement('section');
  banner.className = 'cookie-banner';
  banner.setAttribute('aria-labelledby', 'analytics-heading');
  banner.innerHTML = '<div><h2 id="analytics-heading">Analytics cookies</h2>'
    + '<p>With your permission, Google Analytics measures how visitors use this site. '
    + 'You can change your choice anytime. <a href="/cookie-policy/">Cookie Policy</a></p></div>'
    + '<div class="cookie-actions">'
    + '<button type="button" value="rejected">Reject</button>'
    + '<button type="button" value="accepted">Accept</button>'
    + '</div>';
  document.body.append(banner);

  function applyPreference() {
    const saved = preference();
    banner.hidden = saved === 'accepted' || saved === 'rejected';
    if (saved === 'accepted') startAnalytics();
    else stopAnalytics();
  }

  banner.querySelectorAll('button').forEach(button => {
    button.addEventListener('click', () => {
      const value = button.value;
      let persisted = false;
      try {
        localStorage.setItem(preferenceKey, JSON.stringify({value, expires: Date.now() + lifetime * 1000}));
        persisted = true;
      } catch {
        // A browser that blocks storage can still apply the choice for this page.
      }

      if (value === 'accepted') {
        if (window[disableKey] && started && persisted) {
          location.reload();
          return;
        }
        window[disableKey] = false;
        startAnalytics();
      } else {
        stopAnalytics();
        if (started && persisted) {
          location.reload();
          return;
        }
      }
      banner.hidden = true;
      returnFocus?.focus();
    });
  });

  document.querySelectorAll('[data-cookie-settings]').forEach(link => {
    link.addEventListener('click', event => {
      event.preventDefault();
      returnFocus = link;
      banner.hidden = false;
      banner.querySelector('button').focus();
    });
  });

  document.querySelectorAll('button[data-youtube]').forEach(button => {
    button.addEventListener('click', () => {
      const player = document.createElement('iframe');
      player.title = button.getAttribute('aria-label').replace('Load YouTube video: ', '');
      player.allow = 'encrypted-media; picture-in-picture';
      player.allowFullscreen = true;
      player.src = button.dataset.youtube;
      button.replaceWith(player);
      player.focus();
    });
  });

  window.addEventListener('storage', event => {
    if (event.key !== preferenceKey && event.key !== null) return;
    if (started && preference() !== 'accepted') {
      stopAnalytics();
      location.reload();
    } else {
      applyPreference();
    }
  });
  window.addEventListener('pageshow', event => {
    if (event.persisted) {
      if (started && preference() !== 'accepted') {
        stopAnalytics();
        location.reload();
      } else {
        applyPreference();
      }
    }
  });

  applyPreference();
})();
