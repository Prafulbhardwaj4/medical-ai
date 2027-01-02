(function () {
  var hi = /^hi/.test(document.documentElement.lang);
  var T = hi
    ? { play: 'चलाएँ', pause: 'Pause करें', stop: 'बंद करें', replay: 'दोबारा', seek: 'Audio में आगे-पीछे जाएँ', speed: 'Speed', on: 'Sound on', off: 'Sound off', vol: 'Demo सुनने के लिए volume बढ़ाएँ।', tap: 'Sound के साथ चलाने के लिए tap करें', doctor: 'Doctor', patient: 'मरीज़' }
    : { play: 'Play', pause: 'Pause', stop: 'Stop', replay: 'Replay', seek: 'Seek audio', speed: 'Speed', on: 'Sound on', off: 'Sound off', vol: 'Turn up your volume to hear the demo.', tap: 'Tap to play with sound', doctor: 'Doctor', patient: 'Patient' };
  var active = null, muted = false, players = [];
  var ready = {}, asked = {};
  // keep each clip in memory, so seeking never depends on the server
  function fetchClip(src) {
    if (asked[src]) return;
    asked[src] = true;
    fetch(src).then(function (r) { if (!r.ok) throw r.status; return r.blob(); })
      .then(function (b) { ready[src] = URL.createObjectURL(b); })
      .catch(function () { asked[src] = false; });
  }

  function el(tag, cls, text) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text) n.textContent = text;
    if (tag === 'button') n.type = 'button';
    return n;
  }
  function fmt(s) { s = Math.floor(s); return Math.floor(s / 60) + ':' + ('0' + s % 60).slice(-2); }
  var ICON = { play: '<path d="M8 5v14l11-7z"/>', stop: '<rect x="7" y="7" width="10" height="10" rx="1.5"/>', replay: '<path d="M12 5V2L7 6l5 4V7a5 5 0 1 1-5 5H5a7 7 0 1 0 7-7z"/>', on: '<path d="M4 9v6h4l5 4V5L8 9H4zm12-1v8a4.5 4.5 0 0 0 0-8z"/>', off: '<path d="M4 9v6h4l5 4V5L8 9H4zm12 0-1 1 2 2-2 2 1 1 2-2 2 2 1-1-2-2 2-2-1-1-2 2z"/>' };
  function icon(btn, name, label) {
    if (btn.getAttribute('data-icon') === name) return;
    btn.setAttribute('data-icon', name);
    btn.setAttribute('aria-label', label);
    btn.title = label;
    btn.innerHTML = '<svg viewBox="0 0 24 24" width="22" height="22" fill="currentColor" aria-hidden="true">' + ICON[name] + '</svg>';
  }
  function toast() {
    try { if (sessionStorage.getItem('sa-toast')) return; sessionStorage.setItem('sa-toast', '1'); } catch (e) {}
    var t = el('div', 'sa-toast', T.vol);
    t.setAttribute('role', 'status');
    document.body.appendChild(t);
    setTimeout(function () { t.remove(); }, 4000);
  }

  // segs: [{src, from, to, who, text}] played in order as one timeline
  function mount(root, segs, onState) {
    var total = 0, starts = segs.map(function (s) { var at = total; total += s.to - s.from; return at; });
    var audio = null, i = 0, pos = 0, playing = false, raf = 0, speed = 1, pending = null, dragging = false;

    var box = el('div', 'sa'), bar = el('div', 'sa-bar');
    var playBtn = el('button', 'sa-main');
    var seek = el('input', 'sa-seek'), time = el('span', 'sa-time'), speedBtn = el('button', 'sa-speed'), muteBtn = el('button', 'sa-mute');
    var tap = el('button', 'sa-tap', T.tap), list = el('ol', 'sa-lines');
    seek.type = 'range'; seek.min = 0; seek.max = total; seek.step = 'any'; seek.setAttribute('aria-label', T.seek);
    tap.hidden = true;
    var lines = segs.map(function (s) {
      var li = el('li');
      if (s.who) li.appendChild(el('b', '', T[s.who]));
      var p = li.appendChild(el('p'));
      p.setAttribute('translate', 'no');
      (s.text || '').split(' ').forEach(function (w) { p.appendChild(el('span', '', w)); p.appendChild(document.createTextNode(' ')); });
      list.appendChild(li);
      return li;
    });
    [playBtn, seek, time, speedBtn, muteBtn].forEach(function (n) { bar.appendChild(n); });
    [bar, tap, list].forEach(function (n) { box.appendChild(n); });
    root.appendChild(box);

    function index(t) { for (var n = segs.length - 1; n > 0; n--) if (t >= starts[n]) return n; return 0; }
    function paint() {
      seek.value = pos;
      seek.setAttribute('aria-valuetext', fmt(pos) + ' / ' + fmt(total));
      time.textContent = fmt(pos) + ' / ' + fmt(total);
      var kind = playing ? 'stop' : pos >= total ? 'replay' : 'play';
      icon(playBtn, kind, T[kind]);
      seek.style.setProperty('--p', (100 * pos / total) + '%');
      speedBtn.textContent = speed + 'x';
      speedBtn.setAttribute('aria-label', T.speed + ' ' + speed + 'x');
      icon(muteBtn, muted ? 'off' : 'on', muted ? T.off : T.on);
      if (onState) onState(playing, pos, total, starts);
      var cur = playing || pos > 0 ? index(pos) : -1;
      lines.forEach(function (li, n) {
        var said = pos > starts[n] ? Math.min(1, (pos - starts[n]) / ((segs[n].to - segs[n].from) * 0.9)) : 0;
        var w = li.querySelectorAll('span'), k = Math.ceil(w.length * said);
        li.style.visibility = said ? '' : 'hidden';
        for (var j = 0; j < w.length; j++) w[j].style.visibility = j < k ? '' : 'hidden';
        var was = li.classList.contains('now');
        li.classList.toggle('now', n === cur);
        if (n === cur && !was) list.scrollTop = li.offsetTop - list.offsetTop;
      });
    }
    function cue() {
      i = index(pos);
      var s = segs[i], at = s.from + pos - starts[i], url = ready[s.src] || s.src;
      if (audio.getAttribute('src') !== url) { pending = at; audio.src = url; }
      else if (audio.readyState) { pending = null; audio.currentTime = at; }
      else pending = at;
      audio.defaultPlaybackRate = audio.playbackRate = speed;
      audio.muted = muted;
      var p = audio.play();
      if (p) p.catch(function (e) { if (e.name !== 'AbortError') { pause(); tap.hidden = false; } });
    }
    function tick() {
      if (!playing) return;
      var s = segs[i];
      if (!dragging && pending === null && !audio.seeking && audio.readyState) {
        pos = starts[i] + Math.max(0, Math.min(audio.currentTime, s.to) - s.from);
        if (audio.currentTime >= s.to - 0.03 || audio.ended) {
          if (i === segs.length - 1) { pos = total; pause(); return; }
          var next = segs[i + 1];
          // same file and no gap: keep playing, do not seek
          if (next.src === s.src && Math.abs(next.from - s.to) < 0.05 && !audio.ended) { i++; pos = starts[i]; }
          else { pos = starts[i + 1]; cue(); }
        }
      }
      paint();
      raf = requestAnimationFrame(tick);
    }
    function play() {
      if (active && active !== api) active.pause();
      active = api;
      if (!audio) {
        audio = new Audio(); audio.preload = 'none';
        audio.addEventListener('loadedmetadata', function () { if (pending !== null) { audio.currentTime = pending; pending = null; } });
      }
      if (pos >= total) pos = 0;
      playing = true; dragging = false; tap.hidden = true;
      toast(); cue(); cancelAnimationFrame(raf); tick();
    }
    function pause() { playing = false; cancelAnimationFrame(raf); if (audio) audio.pause(); paint(); }

    playBtn.onclick = function () { if (playing) pause(); else play(); };
    tap.onclick = play;
    speedBtn.onclick = function () { speed = speed === 1 ? 1.5 : speed === 1.5 ? 2 : 1; if (audio) audio.defaultPlaybackRate = audio.playbackRate = speed; paint(); };
    muteBtn.onclick = function () { muted = !muted; players.forEach(function (p) { p.sync(); }); };
    seek.oninput = function () { dragging = true; pos = Math.min(+seek.value, total); paint(); };
    seek.onchange = function () { dragging = false; pos = Math.min(+seek.value, total); if (playing) cue(); paint(); };

    var io = new IntersectionObserver(function (e) {
      if (e[e.length - 1].isIntersecting) segs.forEach(function (s) { fetchClip(s.src); });
      else if (playing) pause();
    });
    io.observe(box);

    var api = {
      pause: pause,
      sync: function () { if (audio) audio.muted = muted; paint(); },
      destroy: function () {
        pause(); io.disconnect(); box.remove();
        if (audio) audio.removeAttribute('src');
        players.splice(players.indexOf(api), 1);
        if (active === api) active = null;
      }
    };
    players.push(api); paint();
    return api;
  }

  document.addEventListener('visibilitychange', function () { if (document.hidden && active) active.pause(); });
  window.ScribeAudio = {
    mount: mount,
    ding: function () { if (muted) return; var d = new Audio('/assets/audio/ding.mp3'); d.volume = 0.3; d.play().catch(function () {}); }
  };
})();