(function () {
  var still = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  [].forEach.call(document.querySelectorAll('.cm'), function (panel) {
    var steps = [].slice.call(panel.querySelectorAll('.cm-step'));
    var screens = panel.querySelectorAll('.cm-s');
    var btn = panel.querySelector('.cm-play');
    var at = 0, timer = 0, last = steps.length - 1;
    function show(n) {
      at = n;
      steps.forEach(function (s, i) {
        s.classList.toggle('done', i < n);
        if (i === n) s.setAttribute('aria-current', 'step'); else s.removeAttribute('aria-current');
        screens[i].classList.toggle('on', i === n);
      });
    }
    function stop() {
      clearInterval(timer); timer = 0;
      btn.setAttribute('data-m', at === last ? 'replay' : 'play');
    }
    function play() {
      if (at === last) show(0);
      btn.setAttribute('data-m', 'pause');
      timer = setInterval(function () { show(at + 1); if (at === last) stop(); }, 2000);
    }
    btn.onclick = function () { if (timer) stop(); else play(); };
    steps.forEach(function (s, i) {
      s.onclick = function () { show(i); stop(); };
      s.onpointerenter = function (e) { if (e.pointerType === 'mouse') { show(i); stop(); } };
    });
    panel.classList.add('js');
    show(0);
    if (still) return;
    var io = new IntersectionObserver(function (e) { if (e[0].isIntersecting) { io.disconnect(); play(); } }, { threshold: 0.4 });
    io.observe(panel.querySelector('.cm-screen'));
  });
})();