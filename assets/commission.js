// Commissions page: turns the form into a plain-text brief the customer can email or copy.
// Nothing is sent from the page itself.
(function () {
  var form = document.getElementById('brief-form');
  if (!form) return;
  var review = document.getElementById('brief-review');
  var out = document.getElementById('brief-text');
  var mail = document.getElementById('brief-email');
  var copy = document.getElementById('brief-copy');
  var status = document.getElementById('brief-status');
  var EMAIL = form.getAttribute('data-email');

  var ROWS = [
    ['name', 'Name'],
    ['project', 'Project'],
    ['kind', 'What to sculpt'],
    ['range', 'Range / setting'],
    ['scale', 'Scale'],
    ['poses', 'Number of poses'],
    ['parts', 'Physically separate parts'],
    ['use', 'Intended use'],
    ['vision', 'Description'],
    ['refs', 'Reference links'],
    ['budget', 'Budget (USD)'],
    ['deadline', 'Deadline']
  ];

  function val(id) {
    var el = form.elements[id];
    return el ? String(el.value || '').trim() : '';
  }

  function check() {
    var ok = true, first = null;
    ['name', 'project', 'vision'].forEach(function (id) {
      var wrap = form.elements[id].closest('.field');
      var bad = !val(id);
      wrap.classList.toggle('bad', bad);
      if (bad) { ok = false; first = first || form.elements[id]; }
    });
    if (first) first.focus();
    return ok;
  }

  function build() {
    var lines = ['Commission brief: ' + val('project'), ''];
    ROWS.forEach(function (r) {
      var v = val(r[0]);
      if (!v || r[0] === 'project') return;
      lines.push(r[0] === 'vision' || r[0] === 'refs' ? r[1] + ':\n' + v + '\n' : r[1] + ': ' + v);
    });
    lines.push('', estimate(), '', '(Reference images: attached to this email, if any.)');
    return lines.join('\n').replace(/\n{3,}/g, '\n\n');
  }

  // Site rates: $400 for the first pose, +$50 per extra pose. Vehicles/creatures are quoted.
  function estimate() {
    var kind = val('kind');
    var poses = Math.max(1, parseInt(val('poses'), 10) || 1);
    if (/vehicle|creature|other/i.test(kind)) {
      return 'Price: to be quoted by the studio (site rate for characters: $400 for one pose, +$50 per extra pose).';
    }
    var total = 400 + 50 * (poses - 1);
    return 'Estimate from site rates: $' + total + ' USD (' + poses + (poses === 1 ? ' pose' : ' poses') +
      ': $400 + ' + (poses - 1) + ' x $50). Final price confirmed by the studio; 50% deposit to start.';
  }

  form.addEventListener('submit', function (e) {
    e.preventDefault();
    if (!check()) return;
    var text = build();
    out.textContent = text;
    mail.href = 'mailto:' + EMAIL + '?subject=' + encodeURIComponent('Commission enquiry: ' + val('project')) +
      '&body=' + encodeURIComponent(text);
    status.textContent = '';
    review.hidden = false;
    review.scrollIntoView({ behavior: 'smooth', block: 'start' });
  });

  form.addEventListener('input', function (e) {
    var wrap = e.target.closest && e.target.closest('.field.bad');
    if (wrap && e.target.value.trim()) wrap.classList.remove('bad');
  });

  copy.addEventListener('click', function () {
    var text = out.textContent;
    var done = function () { status.textContent = 'Copied. Paste it into an email to ' + EMAIL + '.'; };
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).then(done, fallback);
    } else { fallback(); }
    function fallback() {
      var r = document.createRange(); r.selectNodeContents(out);
      var s = window.getSelection(); s.removeAllRanges(); s.addRange(r);
      status.textContent = 'Selected. Press Ctrl+C (or Cmd+C) to copy.';
    }
  });
})();
