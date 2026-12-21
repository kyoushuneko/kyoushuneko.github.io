(() => {
  if (!window.HTMLDialogElement) return;
  const viewer = document.createElement('dialog');
  viewer.id = 'mini-viewer';
  viewer.setAttribute('aria-label', 'Miniature details');
  document.body.append(viewer);
  const find = selector => viewer.querySelector(selector);
  let request, images, index, start, returning = false;

  function showImage(n) {
    index = (n + images.length) % images.length;
    const photo = find('.stage img');
    photo.src = images[index];
    photo.alt = find('h1').textContent + ' — view ' + (index + 1);
    find('output').textContent = (index + 1) + ' / ' + images.length;
    viewer.querySelectorAll('.product-thumbs a').forEach((a, i) =>
      a.setAttribute('aria-current', String(i === index)));
  }

  // The product page selects the newest faction bundle, which may be
  // newer than this sculpt. Offer the faction's other releases too.
  async function releases(related, path) {
    const link = related.querySelector('.related-all');
    const note = related.querySelector('.product-release-note');
    if (note) note.replaceChildren('Monthly collection bundle — ', note.querySelector('a'));
    if (!link) return;
    try {
      const response = await fetch(link.href, {signal:request.signal});
      if (!response.ok) return;
      const template = document.createElement('template');
      template.innerHTML = await response.text();
      const list = template.content.querySelector('.release-links');
      if (!list) return;
      for (const a of list.querySelectorAll('a')) {
        if (a.getAttribute('href') === path) a.closest('li').remove();
      }
      if (!list.children.length) return;
      const title = document.createElement('h2');
      title.textContent = 'Monthly releases from this collection';
      note?.remove();
      related.append(title, list);
    } catch {
      // Keep the original collection link when offline.
    }
  }

  function render(page, path) {
    const get = selector => page.querySelector(selector);
    images = Array.from(page.querySelectorAll('.product-thumbs a'), a => a.getAttribute('href'));
    if (!images.length) images.push(get('.product-photo').getAttribute('src'));
    viewer.innerHTML = `
      <button class="dismiss" aria-label="Close viewer" autofocus>×</button>
      <div class="visual">
        <div class="stage">
          <button class="zoom" aria-label="Enlarge image"><img alt=""></button>
          <button class="prev" aria-label="Previous image">‹</button>
          <button class="next" aria-label="Next image">›</button>
          <output aria-live="polite"></output>
        </div>
      </div>
      <div class="info"><a class="permalink">Open product page ↗</a></div>`;
    const visual = find('.visual'), info = find('.info');
    find('.permalink').href = path;
    for (const selector of ['.product-thumbs', '.product-tags']) {
      const node = get(selector);
      if (node) visual.append(node);
    }
    const details = get('.product-details');
    const actions = details.querySelector('.btns');
    info.append(details, actions, get('.product-about'));
    const related = get('.product-related');
    if (related) {
      related.querySelector('h2').textContent = 'More From This Collection';
      const link = related.querySelector('.related-all');
      if (link) link.textContent = 'View All →';
      info.append(related);
      releases(related, path);
    }
    viewer.classList.toggle('single', images.length === 1);
    showImage(0);
    find('.dismiss').focus({preventScroll:true});
    viewer.scrollTop = 0;
  }

  async function open(path) {
    const controller = request = new AbortController();
    viewer.innerHTML = '<button class="dismiss" aria-label="Close viewer">×</button><p role="status">Loading miniature…</p>';
    viewer.showModal();
    try {
      const response = await fetch(path, {signal:controller.signal});
      if (!response.ok) throw Error('Product unavailable');
      // Parse inertly so unrelated page assets and scripts stay unloaded.
      const template = document.createElement('template');
      template.innerHTML = await response.text();
      if (controller === request) render(template.content, path);
    } catch {
      if (controller === request) location.replace(path);
    }
  }

  document.addEventListener('click', event => {
    const a = event.target.closest('.card a[href^="/products/"]');
    if (!a || a.target || a.hasAttribute('download') || event.defaultPrevented ||
        event.button || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    history.pushState({...history.state, miniPath:a.pathname}, '', a.href);
    event.preventDefault();
    open(a.pathname);
  });

  window.addEventListener('popstate', event => {
    returning = false;
    request?.abort();
    request = images = null;
    viewer.classList.remove('large');
    viewer.close();
    if (event.state?.miniPath) open(event.state.miniPath);
  });

  function dismiss() {
    if (viewer.classList.contains('large')) toggleZoom();
    else if (!returning) {
      returning = true;
      history.back();
    }
  }

  function toggleZoom() {
    const large = viewer.classList.toggle('large');
    find('.zoom').setAttribute('aria-label', large ? 'Reduce image' : 'Enlarge image');
    find('.dismiss').setAttribute('aria-label', large ? 'Reduce image' : 'Close viewer');
  }

  viewer.oncancel = e => { e.preventDefault(); dismiss(); };
  viewer.onclick = e => {
    if (e.target === viewer) {
      const rect = viewer.getBoundingClientRect();
      if (e.clientX < rect.left || e.clientX > rect.right ||
          e.clientY < rect.top || e.clientY > rect.bottom) dismiss();
    }
    if (e.target.closest('.dismiss')) dismiss();
    if (e.target.closest('.zoom')) toggleZoom();
    if (e.target.closest('.prev')) showImage(index - 1);
    if (e.target.closest('.next')) showImage(index + 1);
    const thumb = e.target.closest('.product-thumbs a');
    if (thumb && !e.ctrlKey && !e.metaKey && !e.shiftKey && !e.altKey) {
      e.preventDefault();
      showImage([...viewer.querySelectorAll('.product-thumbs a')].indexOf(thumb));
    }
  };
  viewer.onkeydown = e => {
    if (!images || e.altKey || e.ctrlKey || e.metaKey) return;
    if (e.key === 'ArrowLeft') showImage(index - 1);
    if (e.key === 'ArrowRight') showImage(index + 1);
  };
  viewer.ontouchstart = e => {
    start = e.touches.length === 1 && e.target.closest('.stage') ? e.touches[0] : null;
  };
  viewer.ontouchend = e => {
    if (!start) return;
    const end = e.changedTouches[0], dx = end.clientX - start.clientX;
    if (Math.abs(dx) > Math.max(45, Math.abs(end.clientY - start.clientY)))
      showImage(index + (dx < 0 ? 1 : -1));
    start = null;
  };
})();
