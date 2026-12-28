(function () {
  document.addEventListener('click', function (e) {
    var a = e.target.closest('[data-lang]');
    if (a) try { localStorage.setItem('sk_lang', a.dataset.lang); } catch (x) {}
  });
  var map = { '#plans': 'pricing', '#features': 'features', '#patients': 'features', '#ai-scribe': 'ai-medical-scribe-india', '#faq': 'pricing', '#coming-soon': 'features' };
  var home = location.pathname.match(/^(\/hi)?\/?$/);
  if (home && map[location.hash]) location.replace((home[1] || '') + '/' + map[location.hash]);
})();
(function () {
  var form = document.getElementById('inqForm');
  if (!form) return;
  var M = JSON.parse(form.dataset.msg), btn = form.querySelector('button'), err = document.getElementById('inqErr');
  var el = function (id) { return document.getElementById('f-' + id); };
  var val = function (id) { return el(id).value.trim(); };
  var API = window.MEDSCRIBE_API_BASE || (['localhost', '127.0.0.1'].indexOf(location.hostname) !== -1 ? 'http://localhost:8000' : '');
  function fail(ids, text) {
    ids.forEach(function (i) { el(i).setAttribute('aria-invalid', 'true'); });
    err.textContent = text; el(ids[0]).focus();
  }
  btn.disabled = false;
  el('phone').addEventListener('input', function (e) { e.target.value = e.target.value.replace(/\D/g, '').slice(0, 10); });
  form.addEventListener('submit', function (e) {
    e.preventDefault();
    form.querySelectorAll('[aria-invalid]').forEach(function (i) { i.removeAttribute('aria-invalid'); });
    var bad = ['hospital', 'name', 'phone', 'email', 'state', 'city', 'lang'].filter(function (i) { return !val(i); });
    if (bad.length) return fail(bad, M.required);
    if (val('phone').length !== 10) return fail(['phone'], M.phone);
    if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(val('email'))) return fail(['email'], M.email);
    var tier = el('tier').value, label = btn.textContent;
    btn.disabled = true; btn.textContent = M.sending; err.textContent = '';
    fetch(API + '/plan-inquiries', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        requested_tier: tier || 'clinic_basic', billing_period: 'yearly',
        hospital_name: val('hospital'), contact_name: val('name'), contact_phone: '+91' + val('phone'),
        contact_email: val('email'), state: val('state'), city: val('city'), preferred_language: val('lang'),
        message: ((tier ? '[Demo request] ' : '[Demo request. Plan not decided] ') + val('msg')).trim().slice(0, 1000)
      })
    }).then(function (res) {
      if (res.status === 429) throw new Error(M.busy);
      if (!res.ok) return res.json().catch(function () { return {}; }).then(function (d) { throw new Error(typeof d.detail === 'string' ? d.detail : M.fail); });
      form.hidden = true;
      var ok = document.getElementById('inqOk'); ok.hidden = false; ok.focus();
    }).catch(function (x) { err.textContent = x.message || M.fail; })
      .then(function () { btn.disabled = false; btn.textContent = label; });
  });
})();