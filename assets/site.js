/* Kyoushuneko main site: light interactivity + Day/Night mode toggle.
   1. Day / Night theme toggle in the shared header (persisted via localStorage).
   2. Home showcase: faction tabs that rotate on their own (paused on hover, focus or when off screen).
   3. Sections fade up gently as they scroll into view.
   Both respect "reduce motion": no autoplay, no fades. */
(function () {
  /* 0. Day / Night Theme Toggle */
  function applySiteTheme(mode) {
    var dark = mode === 'dark';
    document.documentElement.setAttribute('data-theme', dark ? 'dark' : 'light');
    var btn = document.getElementById('kyouThemeBtn');
    if (btn) {
      btn.textContent = dark ? '☀' : '☾';
      btn.title = dark ? 'Switch to Day mode' : 'Switch to Night mode';
      btn.setAttribute('aria-label', btn.title);
    }
    try { localStorage.setItem('kyou_theme', dark ? 'dark' : 'light'); } catch (e) {}
  }
  var savedTheme = 'light';
  try { savedTheme = localStorage.getItem('kyou_theme') || 'light'; } catch (e) {}
  applySiteTheme(savedTheme);
  var navEl = document.querySelector('.site-header .nav');
  if (navEl && !document.getElementById('kyouThemeBtn')) {
    var tBtn = document.createElement('button');
    tBtn.type = 'button';
    tBtn.id = 'kyouThemeBtn';
    tBtn.className = 'theme-toggle-btn';
    tBtn.textContent = savedTheme === 'dark' ? '☀' : '☾';
    tBtn.title = savedTheme === 'dark' ? 'Switch to Day mode' : 'Switch to Night mode';
    tBtn.setAttribute('aria-label', tBtn.title);
    tBtn.addEventListener('click', function () {
      var cur = document.documentElement.getAttribute('data-theme') === 'dark' ? 'dark' : 'light';
      applySiteTheme(cur === 'dark' ? 'light' : 'dark');
    });
    navEl.appendChild(tBtn);
  }

  var reduce = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  /* 1. Showcase */
  document.querySelectorAll('[data-showcase]').forEach(function (box) {
    var tabs = Array.prototype.slice.call(box.querySelectorAll('[role="tab"]'));
    var slides = Array.prototype.slice.call(box.querySelectorAll('.slide'));
    if (!tabs.length || tabs.length !== slides.length) return;
    var current = 0, hovering = false, focused = false, visible = true;
    slides.forEach(function (s) { s.hidden = false; });
    slides.forEach(function (s, i) { if (i !== 0) s.setAttribute('aria-hidden', 'true'); });

    function show(i, moveFocus) {
      i = (i + tabs.length) % tabs.length;
      tabs.forEach(function (t, j) {
        var on = j === i;
        t.setAttribute('aria-selected', on ? 'true' : 'false');
        t.tabIndex = on ? 0 : -1;
        slides[j].classList.toggle('is-on', on);
        if (on) slides[j].removeAttribute('aria-hidden'); else slides[j].setAttribute('aria-hidden', 'true');
        slides[j].tabIndex = on ? 0 : -1;
      });
      current = i;
      if (moveFocus) tabs[i].focus();
    }

    function syncPause() {
      box.classList.toggle('is-paused', hovering || focused || !visible || document.hidden);
    }

    tabs.forEach(function (t, i) {
      t.addEventListener('click', function () { show(i); });
      t.addEventListener('keydown', function (e) {
        var k = e.key;
        if (k === 'ArrowRight' || k === 'ArrowDown') { e.preventDefault(); show(current + 1, true); }
        else if (k === 'ArrowLeft' || k === 'ArrowUp') { e.preventDefault(); show(current - 1, true); }
        else if (k === 'Home') { e.preventDefault(); show(0, true); }
        else if (k === 'End') { e.preventDefault(); show(tabs.length - 1, true); }
      });
    });

    if (reduce) { show(0); return; }

    /* Autoplay is driven by the CSS progress bar: when it finishes, move on. */
    box.classList.add('is-auto');
    box.addEventListener('animationend', function (e) {
      if (e.animationName === 'sc-progress' && e.target === tabs[current]) show(current + 1);
    });
    box.addEventListener('mouseenter', function () { hovering = true; syncPause(); });
    box.addEventListener('mouseleave', function () { hovering = false; syncPause(); });
    box.addEventListener('focusin', function () { focused = true; syncPause(); });
    box.addEventListener('focusout', function () { focused = false; syncPause(); });
    document.addEventListener('visibilitychange', syncPause);
    if ('IntersectionObserver' in window) {
      new IntersectionObserver(function (en) { visible = en[0].isIntersecting; syncPause(); }).observe(box);
    }
    /* Warm the next images so the crossfade never shows an empty plate. */
    window.addEventListener('load', function () {
      slides.forEach(function (s) { var img = s.querySelector('img'); if (img) img.loading = 'eager'; });
    });
    show(0);
  });

  /* 2. Fade sections in on scroll */
  if (reduce || !('IntersectionObserver' in window)) return;
  var targets = document.querySelectorAll(
    'main > .section:not(.hero) h2, main > .section:not(.hero) .choice, main > .section:not(.hero) .seller-names li,' +
    'main > .section:not(.hero) .seen-thumbs > a, main > .section:not(.hero) .faction-links a,' +
    'main > .section:not(.hero) .prose > p, main > .section:not(.hero) .btns');
  var io = new IntersectionObserver(function (entries) {
    entries.forEach(function (e) {
      if (e.isIntersecting) { e.target.classList.add('is-in'); io.unobserve(e.target); }
    });
  }, { rootMargin: '0px 0px -8% 0px', threshold: 0.05 });
  var vh = window.innerHeight;
  targets.forEach(function (el) {
    if (el.getBoundingClientRect().top < vh) return; /* already on screen: leave it alone */
    var siblings = el.parentNode ? Array.prototype.indexOf.call(el.parentNode.children, el) : 0;
    el.style.setProperty('--d', Math.min(siblings, 8) * 0.04 + 's');
    el.classList.add('reveal');
    io.observe(el);
  });
})();
