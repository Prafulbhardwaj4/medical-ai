(function () {
  var old = document.getElementById('playSample');
  if (!old || !window.ScribeAudio) return;
  var card = old.closest('.sk-ai'), ok = card.querySelector('.sk-hold');
  var bars = [].slice.call(card.querySelectorAll('.sk-wave i'));
  var still = window.matchMedia('(prefers-reduced-motion: reduce)');
  // loudness of home-dictation.mp3, one digit per 0.1 s (redo this if the clip changes)
  var env = '069947145821000013363562221000005555570452663641007915200631000000270464152068232200000';
  var host = document.createElement('div');
  old.replaceWith(host);

  window.ScribeAudio.mount(host, [{ src: '/assets/audio/home-dictation.mp3', from: 0, to: 8.67 }], function (playing, pos) {
    ok.disabled = playing;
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