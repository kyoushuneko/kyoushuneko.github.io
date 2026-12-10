(() => {
  const gallery = document.querySelector('[data-product-images]');
  const photo = gallery.querySelector('[data-product-photo]');
  const status = gallery.querySelector('[data-view-status]');
  const previews = Array.from(gallery.querySelectorAll('.product-thumbs a'));

  previews.forEach((preview, index) => {
    preview.addEventListener('click', event => {
      if (event.defaultPrevented || event.button !== 0 || event.metaKey ||
          event.ctrlKey || event.shiftKey || event.altKey) return;
      event.preventDefault();

      gallery.querySelector('[aria-current]')?.removeAttribute('aria-current');
      preview.setAttribute('aria-current', 'true');
      photo.src = preview.href;
      photo.alt = preview.getAttribute('aria-label');
      status.textContent = 'View ' + (index + 1) + ' of ' + previews.length;
    });
  });
})();
