(function () {
  var box = document.querySelector('.sd');
  if (!box || !window.ScribeAudio) return;
  var hi = /^hi/.test(document.documentElement.lang);
  var L = hi ? ['तकलीफ़', 'जाँच', 'Diagnosis', 'Prescription', 'सलाह'] : ['Complaints', 'Findings', 'Diagnosis', 'Prescription', 'Advice'];
  var $ = function (s) { return box.querySelector(s); };
  var ok = $('[data-act="ok"]'), note = $('.sd-note'), rx = $('.sd-rx');
  var player, fields = [], finished = false, timer;

  box.querySelectorAll('.sd-ctl button, .sd-note dl, .sd-rx > [data-k]').forEach(function (n) { n.remove(); });
  var host = document.createElement('div');
  $('.sd-talk').replaceWith(host);
  var dl = note.insertBefore(document.createElement('dl'), ok);
  var out = rx.appendChild(document.createElement('div'));
  [dl, out, document.querySelector('.sm-note')].forEach(function (n) { if (n) n.setAttribute('translate', 'no'); });

  function add(parent, tag, text) {
    var n = parent.appendChild(document.createElement(tag));
    if (text) n.textContent = text;
    return n;
  }
  function segments(c, mode) {
    var base = '/assets/audio/' + c.key;
    if (mode === 'd') return c.dt.map(function (t, i) {
      return { src: base + '-dictation.mp3', from: c.d[i], to: c.d[i + 1], who: 'doctor', text: t };
    });
    var di = 0, pi = 0;
    return c.ct.map(function (t, i) {
      var doc = 'DPDPDDP'[i] === 'D', a = doc ? c.c : c.p, k = doc ? di++ : pi++;
      return { src: base + (doc ? '-consult-doctor.mp3' : '-consult-patient.mp3'), from: a[k], to: a[k + 1], who: doc ? 'doctor' : 'patient', text: t };
    });
  }
  function update(playing, pos, total) {
    var state = box.getAttribute('data-state');
    if (pos >= total) finished = true;
    if (state === 'ok' || timer) return;
    var shown = finished ? 5 : Math.floor(5 * pos / total);
    fields.forEach(function (f, i) { f.classList.toggle('in', i < shown); });
    ok.disabled = !finished;
    box.style.setProperty('--left', (80 - 24 * pos / total) + '%');
    box.setAttribute('data-state', playing ? 'on' : finished ? 'done' : pos > 0 ? 'pause' : 'ready');
  }
  function load() {
    var mode = $('[name="sd-mode"]:checked').value;
    var c = window.SCRIBE_CASES[$('[name="sd-case"]:checked').value];
    if (player) player.destroy();
    clearTimeout(timer); timer = null; finished = false;
    ok.classList.remove('busy');
    box.querySelectorAll('[data-m]').forEach(function (n) { n.hidden = n.getAttribute('data-m') !== mode; });
    dl.textContent = ''; out.textContent = '';
    fields = c.n.map(function (value, i) {
      var row = add(dl, 'div');
      add(row, 'dt', i === 0 && c.followUp ? (hi ? 'विज़िट का कारण' : 'Reason for visit') : L[i]);
      add(row, 'dd', value);
      return row;
    });
    add(add(out, 'p'), 'b', c.n[2]);
    add(out, 'p', c.n[3]);
    add(out, 'p', c.n[4]);
    box.setAttribute('data-state', 'ready');
    player = window.ScribeAudio.mount(host, segments(c, mode), update);
  }

  box.addEventListener('change', load);
  ok.addEventListener('click', function () {
    player.pause();
    ok.disabled = true;
    ok.classList.add('busy');
    timer = setTimeout(function () {
      timer = null;
      ok.classList.remove('busy');
      box.setAttribute('data-state', 'ok');
      window.ScribeAudio.ding();
    }, 900);
  });
  var card = document.querySelector('.sm-card');
  if (card) {
    var sw = card.querySelector('.sm-switch'), list = card.querySelector('.sm-note'), mini;
    var set = function (consult) {
      var mode = consult ? 'c' : 'd', c = window.SCRIBE_CASES[consult ? 1 : 0];
      if (mini) mini.destroy();
      sw.setAttribute('aria-checked', consult);
      card.querySelectorAll('[data-sm]').forEach(function (n) { n.hidden = n.getAttribute('data-sm') !== mode; });
      list.textContent = '';
      c.n.forEach(function (value, i) {
        add(list, 'dt', i === 0 && c.followUp ? (hi ? 'विज़िट का कारण' : 'Reason for visit') : L[i]);
        add(list, 'dd', value);
      });
      mini = window.ScribeAudio.mount(card.querySelector('.sm-player'), segments(c, mode));
      card.classList.remove('sm-in'); void card.offsetWidth; card.classList.add('sm-in');
    };
    sw.onclick = function () { set(sw.getAttribute('aria-checked') !== 'true'); };
    set(false);
  }
  box.classList.add('js');
  load();
})();