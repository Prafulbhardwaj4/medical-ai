(function () {
  var old = document.getElementById('playSample');
  if (!old || !window.ScribeAudio) return;
  var card = old.closest('.sk-ai'), ok = card.querySelector('.sk-hold');
  var bars = [].slice.call(card.querySelectorAll('.sk-wave i'));
  var still = window.matchMedia('(prefers-reduced-motion: reduce)');
  // loudness of home-dictation.mp3, one digit per 0.1 s (redo this if the clip changes)
  var env = '069947145821000013363562221000005555570452663641007915200631000000270464152068232200000';
  var quote = card.querySelector('p[lang="hi"]');
  var fields = [].slice.call(card.querySelectorAll('.sk-f'));
  quote.setAttribute('translate', 'no');
  var text = quote.textContent.trim().split(/\s+/);
  quote.textContent = '';
  var words = text.map(function (w) {
    var s = quote.appendChild(document.createElement('span'));
    s.className = 'sk-w';
    s.textContent = w;
    quote.appendChild(document.createTextNode(' '));
    return s;
  });
  var host = document.createElement('div');
  old.replaceWith(host);

  window.ScribeAudio.mount(host, [{ src: '/assets/audio/home-dictation.mp3', from: 0, to: 8.67 }], function (playing, pos) {
    var done = pos >= 8.67;
    var shown = 0;
    // [start s, end s, first word, last word + 1] for each spoken phrase
    [[0, 1.36, 0, 5], [1.59, 2.72, 5, 9], [3.23, 5.54, 9, 13], [5.69, 6.12, 13, 15], [6.63, 8.38, 15, 21]].forEach(function (c) {
      if (pos > c[0]) shown = c[2] + Math.ceil((c[3] - c[2]) * Math.min(1, (pos - c[0]) / (c[1] - c[0])));
    });
    words.forEach(function (w, i) { w.classList.toggle('in', i < shown); });
    // Diagnosis, Medicine, Advice: each appears once its phrase has been spoken
    fields.forEach(function (f, i) { f.classList.toggle('sk-off', pos < [2.72, 6.12, 8.38][i]); });
    ok.disabled = !done;
    var at = Math.floor(pos * 10);
    bars.forEach(function (b, i) {
      var level = +env.charAt(Math.max(0, at - bars.length + 1 + i));
      b.style.transform = playing && !still.matches ? 'scaleY(' + (0.12 + level * 0.097) + ')' : '';
    });
  });

  // pressing Play after a confirmation resets the card
  host.querySelector('.sa-main').addEventListener('click', function () {
    var again = card.querySelector('.sk-after button');
    if (again) { again.click(); this.focus(); }
  });
})();