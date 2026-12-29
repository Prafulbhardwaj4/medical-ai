document.addEventListener('click', function (e) {
  var a = e.target.closest('[data-lang]');
  if (a) try { localStorage.setItem('sk_lang', a.getAttribute('data-lang')); } catch (x) {}
});
(function () {
  var home = location.pathname.match(/^(\/hi)?\/?$/);
  var map = { '#plans': 'pricing', '#features': 'features', '#ai-scribe': 'ai-medical-scribe-india', '#coming-soon': 'whats-coming',
    '#patients': 'patient-portal', '#why': 'why-scribekare', '#india': 'built-for-india', '#security': 'security', '#faq': 'faq' };
  if (home && map[location.hash]) location.replace((home[1] || '') + '/' + map[location.hash]);
})();