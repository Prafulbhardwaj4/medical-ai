(function () {
  var hi = /^hi/.test(document.documentElement.lang);
  var T = hi
    ? { play: 'चलाएँ', pause: 'Pause करें', stop: 'बंद करें', replay: 'दोबारा', seek: 'Audio में आगे-पीछे जाएँ', speed: 'Speed', on: 'Sound on', off: 'Sound off', vol: 'Demo सुनने के लिए volume बढ़ाएँ।', tap: 'Sound के साथ चलाने के लिए tap करें', doctor: 'Doctor', patient: 'मरीज़' }
    : { play: 'Play', pause: 'Pause', stop: 'Stop', replay: 'Replay', seek: 'Seek audio', speed: 'Speed', on: 'Sound on', off: 'Sound off', vol: 'Turn up your volume to hear the demo.', tap: 'Tap to play with sound', doctor: 'Doctor', patient: 'Patient' };
  var active = null, muted = false, players = [];

  function el(tag, cls, text) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text) n.textContent = text;
    if (tag === 'button') n.type = 'button';
    return n;
  }
  function fmt(s) { s = Math.floor(s); return Math.floor(s / 60) + ':' + ('0' + s % 60).slice(-2); }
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
    var audio = null, i = 0, pos = 0, playing = false, raf = 0, speed = 1, pending = null;

    var box = el('div', 'sa'), bar = el('div', 'sa-bar');
    var playBtn = el('button', 'sa-main', T.play), stopBtn = el('button', '', T.stop), againBtn = el('button', '', T.replay);
    var seek = el('input', 'sa-seek'), time = el('span', 'sa-time'), speedBtn = el('button'), muteBtn = el('button');
    var tap = el('button', 'sa-tap', T.tap), list = el('ol', 'sa-lines');
    seek.type = 'range'; seek.min = 0; seek.max = total; seek.step = 'any'; seek.setAttribute('aria-label', T.seek);
    tap.hidden = true;
    var lines = segs.map(function (s) {
      var li = el('li');
      if (s.who) li.appendChild(el('b', '', T[s.who]));
      li.appendChild(el('p', '', s.text || ''));
      list.appendChild(li);
      return li;
    });
    [playBtn, stopBtn, againBtn, seek, time, speedBtn, muteBtn].forEach(function (n) { bar.appendChild(n); });
    [bar, tap, list].forEach(function (n) { box.appendChild(n); });
    root.appendChild(box);

    function index(t) { for (var n = segs.length - 1; n > 0; n--) if (t >= starts[n]) return n; return 0; }
    function paint() {
      seek.value = pos;
      seek.setAttribute('aria-valuetext', fmt(pos) + ' / ' + fmt(total));
      time.textContent = fmt(pos) + ' / ' + fmt(total);
      playBtn.textContent = playing ? T.pause : T.play;
      speedBtn.textContent = speed + 'x';
      speedBtn.setAttribute('aria-label', T.speed + ' ' + speed + 'x');
      muteBtn.textContent = muted ? T.off : T.on;
      muteBtn.setAttribute('aria-pressed', muted);
      if (onState) onState(playing, pos, total);
      var cur = playing || pos > 0 ? index(pos) : -1;
      lines.forEach(function (li, n) {
        var was = li.classList.contains('now');
        li.classList.toggle('now', n === cur);
        if (n === cur && !was) list.scrollTop = li.offsetTop - list.offsetTop;
      });
    }
    function cue() {
      i = index(pos);
      var s = segs[i], at = s.from + pos - starts[i];
      if (audio.getAttribute('src') !== s.src) { pending = at; audio.src = s.src; }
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
      if (pending === null && !audio.seeking && audio.readyState) {
        pos = starts[i] + Math.max(0, Math.min(audio.currentTime, s.to) - s.from);
        if (audio.currentTime >= s.to - 0.03 || audio.ended) {
          if (i === segs.length - 1) { pos = total; pause(); return; }
          pos = starts[i + 1]; cue();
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
      playing = true; tap.hidden = true;
      toast(); cue(); cancelAnimationFrame(raf); tick();
    }
    function pause() { playing = false; cancelAnimationFrame(raf); if (audio) audio.pause(); paint(); }

    playBtn.onclick = function () { if (playing) pause(); else play(); };
    tap.onclick = play;
    stopBtn.onclick = function () { pause(); pos = 0; paint(); };
    againBtn.onclick = function () { pos = 0; play(); };
    speedBtn.onclick = function () { speed = speed === 1 ? 1.5 : speed === 1.5 ? 2 : 1; if (audio) audio.defaultPlaybackRate = audio.playbackRate = speed; paint(); };
    muteBtn.onclick = function () { muted = !muted; players.forEach(function (p) { p.sync(); }); };
    seek.oninput = function () { pos = Math.min(+seek.value, total); if (playing) cue(); paint(); };

    var io = new IntersectionObserver(function (e) { if (!e[e.length - 1].isIntersecting && playing) pause(); });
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