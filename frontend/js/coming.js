(function () {
  var box = document.querySelector('.tr');
  if (!box) return;
  var all = function (s, el) { return [].slice.call((el || box).querySelectorAll(s)); };
  var items = all('.tr-item'), views = all('.tr-view'), play = box.querySelector('.tr-play');
  var still = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  var f = 0, n = 0, cur = 0, timer = 0, map = [], first = [];
  views.forEach(function (v, i) {
    first[i] = map.length;
    all('.tr-step', v).forEach(function (s, k) { map.push([i, k]); });
  });
  var end = map.length - 1;
  function show(k) {
    cur = Math.max(0, Math.min(end, k));
    f = map[cur][0]; n = map[cur][1];
    items.forEach(function (it, i) {
      it.classList.toggle('on', i === f);
      it.querySelector('.tr-tab').setAttribute('aria-pressed', i === f);
    });
    views.forEach(function (v, i) { v.classList.toggle('on', i === f); });
    var steps = all('.tr-step', views[f]);
    steps.forEach(function (s, i) {
      s.classList.toggle('done', i <= n);
      if (i === n) s.setAttribute('aria-current', 'step'); else s.removeAttribute('aria-current');
    });
    all('.tr-s', views[f]).forEach(function (s, i) { s.classList.toggle('on', i === n); });
    all('li', items[f]).forEach(function (li, i) { li.classList.toggle('lit', i <= n); li.classList.toggle('now', i === n); });
    box.style.setProperty('--go', n / (steps.length - 1));
  }
  function stop() {
    clearInterval(timer); timer = 0;
    play.setAttribute('data-m', cur === end ? 'replay' : 'play');
    box.classList.remove('run');
  }
  function start() {
    if (cur === end) show(0);
    clearInterval(timer);
    play.setAttribute('data-m', 'pause');
    box.classList.add('run');
    timer = setInterval(function () { show(cur + 1); if (cur === end) stop(); }, 3800);
  }
  play.onclick = function () { if (timer) stop(); else start(); };
  all('[data-d]').forEach(function (b) { b.onclick = function () { show(cur + Number(b.getAttribute('data-d'))); stop(); }; });
  items.forEach(function (it, i) { it.querySelector('.tr-tab').onclick = function () { stop(); show(first[i]); if (!still) start(); }; });
  views.forEach(function (v, i) { all('.tr-step', v).forEach(function (s, k) { s.onclick = function () { show(first[i] + k); stop(); }; }); });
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