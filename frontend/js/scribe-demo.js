(function () {
  var box = document.querySelector('.sd');
  if (!box || !window.ScribeAudio) return;
  var hi = /^hi/.test(document.documentElement.lang);
  var L = hi ? ['तकलीफ़', 'जाँच', 'Diagnosis', 'Prescription', 'सलाह'] : ['Complaints', 'Findings', 'Diagnosis', 'Prescription', 'Advice'];
  var $ = function (s) { return box.querySelector(s); };
  var ok = $('[data-act="ok"]'), note = $('.sd-note'), rx = $('.sd-rx');
  var player, fields = [], finished = false, timer;
  // when each note field appears (Complaint, Findings, Diagnosis, Prescription, Advice),
  // counted in transcript lines: 2 = after line 2 ends, 5.5 = halfway through line 6
  var at, AT = {
    fever: { d: [2, 4, 5, 6, 7], c: [4, 5, 5.2, 5.75, 6] },
    diabetes: { d: [3, 5, 6, 7, 8], c: [4, 4.8, 5, 5.8, 6] },
    hinglish: { d: [2, 4, 5, 7, 8], c: [2, 4, 4.4, 5.6, 6] }
  };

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
  function update(playing, pos, total, starts) {
    var state = box.getAttribute('data-state');
    if (pos >= total) finished = true;
    if (state === 'ok' || timer) return;
    var ends = starts.concat(total);
    fields.forEach(function (f, i) {
      var n = Math.floor(at[i]), from = ends[n], to = n + 1 < ends.length ? ends[n + 1] : total;
      f.classList.toggle('in', finished || pos >= from + (at[i] - n) * (to - from) - 0.05);
    });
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
    at = AT[c.key][mode];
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
  var sw = document.querySelector('.sm-switch');
  if (sw) {
    var set = function (consult) {
      sw.setAttribute('aria-checked', consult);
      document.querySelectorAll('[data-sm]').forEach(function (n) { n.hidden = n.getAttribute('data-sm') !== (consult ? 'c' : 'd'); });
    };
    sw.onclick = function () { set(sw.getAttribute('aria-checked') !== 'true'); };
    set(false);
  }
  box.classList.add('js');
  load();
})();