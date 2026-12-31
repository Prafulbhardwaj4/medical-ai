// What's coming: category chips, milestone strip and step-by-step previews
(function () {
  var box = document.getElementById('coming-soon');
  if (!box) return;
  var all = function (s, el) { return [].slice.call((el || box).querySelectorAll(s)); };
  var still = window.matchMedia('(prefers-reduced-motion: reduce)');
  var timer;

  function play(d) {
    var steps = all('[data-s]', d), n = 0;
    var max = steps.reduce(function (m, x) { return Math.max(m, +x.getAttribute('data-s')); }, 0);
    clearInterval(timer);
    function show() { steps.forEach(function (x) { x.classList.toggle('on', +x.getAttribute('data-s') <= n); }); }
    if (still.matches) { n = max; show(); return; }
    n = 1; show();
    timer = setInterval(function () { n++; show(); if (n >= max) clearInterval(timer); }, 700);
  }

  function filter(key) {
    all('[data-chip]').forEach(function (b) { b.setAttribute('aria-pressed', String(b.getAttribute('data-chip') === key)); });
    var match = function (x) { return key === 'all' || x.getAttribute('data-cat') === key; };
    all('[data-go]').forEach(function (b) { b.classList.toggle('dim', !match(b)); });
    var panels = all('[role="tabpanel"]'), tabs = all('[role="tab"]'), counts = [];
    panels.forEach(function (p, i) {
      var rows = all('.rv-item', p);
      rows.forEach(function (r) { r.hidden = !match(r); });
      counts[i] = rows.filter(match).length;
      p.querySelector('.rv-none').hidden = counts[i] > 0;
      tabs[i].querySelector('.rv-count').textContent = counts[i];
    });
    // never leave the visitor on an empty stage after choosing a category
    var now = panels.findIndex(function (p) { return !p.hidden; });
    if (!counts[now]) tabs[counts.findIndex(function (c) { return c > 0; })].click();
  }

  box.addEventListener('click', function (e) {
    var chip = e.target.closest('[data-chip]'), go = e.target.closest('[data-go]'), again = e.target.closest('.rv-again');
    if (chip) filter(chip.getAttribute('data-chip'));
    if (again) play(again.closest('details'));
    if (go) {
      filter('all');
      var row = box.querySelector('.rv-item[data-id="' + go.getAttribute('data-go') + '"]');
      document.getElementById(row.closest('[role="tabpanel"]').getAttribute('aria-labelledby')).click();
      var d = row.querySelector('details');
      d.open = true;
      d.scrollIntoView({ block: 'nearest', behavior: still.matches ? 'auto' : 'smooth' });
    }
  });
  // "toggle" does not bubble, so it is caught on the way down
  box.addEventListener('toggle', function (e) { if (e.target.open) play(e.target); }, true);
})();