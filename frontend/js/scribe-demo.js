(function () {
  var box = document.querySelector('.sd');
  if (!box) return;
  var q = function (s) { return [].slice.call(box.querySelectorAll(s)); };
  var still = window.matchMedia('(prefers-reduced-motion: reduce)');
  var timer, at = 0, words = [], lines = 0;

  q('.sd-talk p').forEach(function (p) {
    var all = p.textContent.trim().split(/\s+/);
    p.textContent = '';
    all.forEach(function (w) {
      var s = document.createElement('span');
      s.textContent = w + ' ';
      p.appendChild(s);
    });
  });

  function mode() { return box.querySelector('[name="sd-mode"]:checked').value; }
  function key() { return mode() + box.querySelector('[name="sd-case"]:checked').value; }
  function state(s) { box.setAttribute('data-state', s); }
  function paint() {
    var k = key(), talk = box.querySelector('.sd-talk ol[data-k="' + k + '"]');
    words.forEach(function (w, i) { w.classList.toggle('in', i < at); });
    var items = [].slice.call(talk.children), heard = 0;
    items.forEach(function (li) {
      var s = li.querySelectorAll('span');
      li.classList.toggle('in', !!s[0] && s[0].classList.contains('in'));
      if (s[s.length - 1].classList.contains('in')) heard++;
    });
    var fill = Math.floor(6 * heard / lines);
    q('.sd-note dl[data-k="' + k + '"] > div').forEach(function (d, i) { d.classList.toggle('in', i < fill); });
    box.style.setProperty('--left', (80 - at * 0.3) + '%');
    var live = items.filter(function (li) { return li.classList.contains('in'); }).pop();
    var pane = box.querySelector('.sd-talk');
    pane.scrollTop = live ? live.offsetTop + live.offsetHeight - pane.clientHeight : 0;
  }
  function stop() { clearInterval(timer); timer = null; }
  function reset() {
    stop();
    at = 0;
    var k = key();
    q('[data-k]').forEach(function (n) { n.hidden = n.getAttribute('data-k') !== k; });
    q('[data-m]').forEach(function (n) { n.hidden = n.getAttribute('data-m') !== mode(); });
    var talk = box.querySelector('.sd-talk ol[data-k="' + k + '"]');
    lines = talk.children.length;
    words = [].slice.call(talk.querySelectorAll('span'));
    box.querySelector('[data-act="ok"]').disabled = true;
    state('ready');
    paint();
  }
  function finish() {
    stop();
    at = words.length;
    state('done');
    box.querySelector('[data-act="ok"]').disabled = false;
    paint();
  }
  function play() {
    if (timer) { stop(); state('pause'); return; }
    if (at >= words.length) reset();
    if (still.matches) return finish();
    state('on');
    timer = setInterval(function () {
      at++;
      if (at >= words.length) finish(); else paint();
    }, 130);
  }
  box.addEventListener('change', reset);
  box.addEventListener('click', function (e) {
    var b = e.target.closest('[data-act]');
    if (!b) return;
    var act = b.getAttribute('data-act');
    if (act === 'play') play();
    else if (act === 'replay') { reset(); play(); }
    else { state('ok'); b.disabled = true; }
  });
  box.classList.add('js');
  reset();
})();