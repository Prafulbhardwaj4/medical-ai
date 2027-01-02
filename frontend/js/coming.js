(function () {
  var box = document.querySelector('.tr');
  if (!box) return;
  var all = function (s, el) { return [].slice.call((el || box).querySelectorAll(s)); };
  var items = all('.tr-item'), views = all('.tr-view'), play = box.querySelector('.tr-play');
  var still = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  var f = 0, n = 0, timer = 0, end = views.length * 4 - 1;
  function show(k) {
    k = Math.max(0, Math.min(end, k));
    f = Math.floor(k / 4); n = k % 4;
    items.forEach(function (it, i) {
      it.classList.toggle('on', i === f);
      it.querySelector('.tr-tab').setAttribute('aria-pressed', i === f);
    });
    views.forEach(function (v, i) { v.classList.toggle('on', i === f); });
    all('.tr-step', views[f]).forEach(function (s, i) {
      s.classList.toggle('done', i <= n);
      if (i === n) s.setAttribute('aria-current', 'step'); else s.removeAttribute('aria-current');
    });
    all('.tr-s', views[f]).forEach(function (s, i) { s.classList.toggle('on', i === n); });
    all('li', items[f]).forEach(function (li, i) { li.classList.toggle('lit', i <= n); li.classList.toggle('now', i === n); });
    box.style.setProperty('--go', n / 3);
  }
  function stop() {
    clearInterval(timer); timer = 0;
    play.setAttribute('data-m', f * 4 + n === end ? 'replay' : 'play');
    box.classList.remove('run');
  }
  function start() {
    if (f * 4 + n === end) show(0);
    clearInterval(timer);
    play.setAttribute('data-m', 'pause');
    box.classList.add('run');
    timer = setInterval(function () { show(f * 4 + n + 1); if (f * 4 + n === end) stop(); }, 3800);
  }
  play.onclick = function () { if (timer) stop(); else start(); };
  all('[data-d]').forEach(function (b) { b.onclick = function () { show(f * 4 + n + Number(b.getAttribute('data-d'))); stop(); }; });
  items.forEach(function (it, i) { it.querySelector('.tr-tab').onclick = function () { stop(); show(i * 4); if (!still) start(); }; });
  views.forEach(function (v, i) { all('.tr-step', v).forEach(function (s, k) { s.onclick = function () { show(i * 4 + k); stop(); }; }); });
  var stage = box.querySelector('.tr-stage');
  stage.onpointermove = function (e) {
    if (still || e.pointerType !== 'mouse') return;
    var r = stage.getBoundingClientRect();
    box.style.setProperty('--rx', ((0.5 - (e.clientY - r.top) / r.height) * 6) + 'deg');
    box.style.setProperty('--ry', (((e.clientX - r.left) / r.width - 0.5) * 10) + 'deg');
  };
  stage.onpointerleave = function () { box.style.removeProperty('--rx'); box.style.removeProperty('--ry'); };
  box.classList.add('js');
  show(0);
  if (still) return;
  var io = new IntersectionObserver(function (e) { if (e[0].isIntersecting) { io.disconnect(); start(); } }, { threshold: 0.35 });
  io.observe(stage);
})();