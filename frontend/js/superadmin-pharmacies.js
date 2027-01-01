/* Super Admin: Pharmacies tab. Loaded after superadmin-shell.js. Database text goes in as text only. */
(function () {
  'use strict';
  var SA = window.SA;
  if (!SA) return;
  var h = SA.h, lang = 'en', filter = { q: '', status: '' }, plans = [], seq = 0;
  var T = {
    en: { title: 'Pharmacies', search: 'Search name, city, phone, licence', all: 'All', trial: 'Trial', active: 'Active', grace: 'Grace', inactive: 'Inactive', none: 'No pharmacies.',
      days: ' days left', docs: 'Missing: ', complete: 'Documents complete', notes: 'Notes', save: 'Save notes', extend: 'Extend trial', activate: 'Mark paid', deactivate: 'Deactivate',
      reactivate: 'Reactivate', banner_off: 'Switch banner off', banner_on: 'Switch banner on', username: 'Change username', upload: 'Upload for them', howMany: 'Extend by how many days?',
      newName: 'New username. Printed QR codes with the old name will stop working.', sure: 'Deactivate this pharmacy? Its staff will be locked out.', noPlan: 'No tier', plans: 'Plan tiers (not public)',
      addPlan: 'Add or update tier', code: 'Code', name: 'Name', price: 'Yearly price', consent: 'Pharmacy asked in writing for this upload', done: 'Done',
      front_photo: 'Front photo', pharmacist_photo: 'Pharmacist photo', owner_photo: 'Owner photo', licence_copy: 'Licence copy' },
    hi: { title: 'Pharmacy', search: 'नाम, शहर, फ़ोन, licence से खोजें', all: 'सभी', trial: 'Trial', active: 'Active', grace: 'Grace', inactive: 'बंद', none: 'कोई pharmacy नहीं।',
      days: ' दिन बाकी', docs: 'बाकी: ', complete: 'दस्तावेज़ पूरे', notes: 'Notes', save: 'Notes save करें', extend: 'Trial बढ़ाएँ', activate: 'Paid करें', deactivate: 'बंद करें',
      reactivate: 'फिर चालू करें', banner_off: 'Banner बंद करें', banner_on: 'Banner चालू करें', username: 'Username बदलें', upload: 'उनकी ओर से upload करें', howMany: 'कितने दिन बढ़ाने हैं?',
      newName: 'नया username। पुराने नाम वाले छपे QR काम नहीं करेंगे।', sure: 'इस pharmacy को बंद करें? Staff login नहीं कर पाएँगे।', noPlan: 'कोई tier नहीं', plans: 'Plan tier (public नहीं)',
      addPlan: 'Tier जोड़ें या बदलें', code: 'Code', name: 'नाम', price: 'सालाना दाम', consent: 'Pharmacy ने लिखकर यह upload करने को कहा है', done: 'हो गया',
      front_photo: 'सामने की फ़ोटो', pharmacist_photo: 'Pharmacist की फ़ोटो', owner_photo: 'मालिक की फ़ोटो', licence_copy: 'Licence की copy' }
  };
  function t(k) { return T[lang][k] || k; }
  function input(placeholder, value) {
    var el = document.createElement('input');
    el.className = 'form-control';
    el.placeholder = placeholder;
    el.setAttribute('aria-label', placeholder);
    el.value = value || '';
    return el;
  }
  function select(pairs, value) {
    var el = document.createElement('select');
    el.className = 'form-control';
    pairs.forEach(function (p) { el.add(new Option(p[1], p[0])); });
    el.value = value;
    return el;
  }
  function button(label, fn, cls) {
    var b = h('button', cls || 'btn btn-outline btn-sm', label);
    b.type = 'button';
    b.addEventListener('click', function () { Promise.resolve(fn()).catch(function (e) { toast(e.message, 'error'); }); });
    return b;
  }
  async function change(id, method, path, body) {
    await api(method, '/admin/sa/pharmacies/' + id + path, body);
    toast(t('done'), 'success');
    await load();
  }

  function card(x) {
    var notes = input(t('notes'), x.notes), plan = select([['', t('noPlan')]].concat(plans.map(function (p) { return [p.id, p.name]; })), x.plan_id || '');
    var kind = select(['front_photo', 'pharmacist_photo', 'owner_photo', 'licence_copy'].map(function (k) { return [k, t(k)]; }), x.missing_documents[0] || 'front_photo');
    var file = document.createElement('input'), consent = document.createElement('input');
    file.type = 'file';
    file.accept = 'image/jpeg,image/png,image/webp';
    consent.type = 'checkbox';
    function act(action, extra) { return change(x.id, 'POST', '/action', Object.assign({ action: action }, extra)); }
    var actions = [
      x.status !== 'active' && button(t('extend'), function () { var d = parseInt(prompt(t('howMany'), '15'), 10); return d ? act('extend', { days: d }) : null; }),
      plan, button(t('activate'), function () { return act('activate', { plan_id: Number(plan.value) || null }); }),
      x.status === 'inactive' ? button(t('reactivate'), function () { return act('reactivate'); })
        : button(t('deactivate'), function () { return confirm(t('sure')) ? act('deactivate') : null; }),
      button(t(x.banner_off ? 'banner_on' : 'banner_off'), function () { return act(x.banner_off ? 'banner_on' : 'banner_off'); }),
      button(t('username'), function () { var n = prompt(t('newName'), x.username); return n && n !== x.username ? change(x.id, 'PATCH', '', { username: n }) : null; })
    ].filter(Boolean);
    return h('section', 'card sa-card', [
      h('div', 'card-header', [h('h2', null, x.name), h('span', 'badge badge-grey', t(x.status) + (x.days_left === null ? '' : ' · ' + x.days_left + t('days')))]),
      h('p', null, [x.username, x.city, x.owner_name, x.mobile, x.email, x.licence_no].filter(Boolean).join(' · ')),
      h('p', null, x.missing_documents.length ? t('docs') + x.missing_documents.map(t).join(', ') : t('complete')),
      h('div', 'sa-ph-row', actions),
      h('div', 'sa-ph-row', [notes, button(t('save'), function () { return change(x.id, 'PATCH', '', { notes: notes.value }); })]),
      h('div', 'sa-ph-row', [kind, file, h('label', null, [consent, ' ' + t('consent')]), button(t('upload'), async function () {
        if (!file.files[0]) return;
        var form = new FormData();
        form.append('kind', kind.value);
        form.append('consent', consent.checked);
        form.append('file', file.files[0]);
        await api('POST', '/pharmacy-account/assisted/' + x.id + '/files', form, true);
        toast(t('done'), 'success');
        await load();
      })])
    ]);
  }

  function planBox() {
    var code = input(t('code')), name = input(t('name')), price = input(t('price'));
    price.inputMode = 'numeric';
    return h('section', 'card sa-card', [
      h('div', 'card-header', [h('h2', null, t('plans'))]),
      h('p', null, plans.map(function (p) { return p.name + ' (' + p.code + ')' + (p.price_yearly ? ' ' + SA.inr(p.price_yearly) : ''); }).join(' · ') || '-'),
      h('div', 'sa-ph-row', [code, name, price, button(t('addPlan'), async function () {
        await api('POST', '/admin/sa/pharmacies/plans', { code: code.value.trim(), name: name.value.trim(), price_yearly: price.value ? Number(price.value) : null });
        await load();
      })])
    ]);
  }

  async function load() {
    var root = document.getElementById('section-pharmacies');
    if (!root) return;
    try { lang = localStorage.getItem('ms_ph_lang') === 'hi' ? 'hi' : 'en'; } catch (e) { }
    var my = ++seq;
    if (!root.firstChild) root.append(SA.skeleton(4));
    try {
      var res = await Promise.all([
        api('GET', '/admin/sa/pharmacies?q=' + encodeURIComponent(filter.q) + '&status=' + filter.status),
        api('GET', '/admin/sa/pharmacies/plans')]);
      if (my !== seq) return;
      plans = res[1];
      var search = input(t('search'), filter.q);
      var status = select([['', t('all')]].concat(['trial', 'active', 'grace', 'inactive'].map(function (s) { return [s, t(s) + ' (' + res[0].counts[s] + ')']; })), filter.status);
      search.addEventListener('change', function () { filter.q = search.value.trim(); load(); });
      status.addEventListener('change', function () { filter.status = status.value; load(); });
      var items = res[0].items.map(card);
      root.replaceChildren.apply(root, [
        h('div', 'sa-ph-row', [h('h1', null, t('title')), search, status, button(lang === 'hi' ? 'English' : 'हिन्दी', function () {
          try { localStorage.setItem('ms_ph_lang', lang === 'hi' ? 'en' : 'hi'); } catch (e) { }
          return load();
        })])
      ].concat(items.length ? items : [h('div', 'sa-empty', t('none'))], planBox()));
    } catch (e) {
      root.replaceChildren(SA.errorBox(e.message, load));
    }
  }
  SA.pharmacies = { load: load };
})();