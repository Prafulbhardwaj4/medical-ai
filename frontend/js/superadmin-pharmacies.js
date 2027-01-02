/* Super Admin: Pharmacies tab. Loaded after superadmin-shell.js. Database text goes in as text only. */
(function () {
  'use strict';
  var SA = window.SA;
  if (!SA) return;
  var h = SA.h, lang = 'en', filter = { q: '', status: '', tier: '' }, tiers = [], adding = false, form = null, formLang = '', seq = 0;
  var T = {
    en: { attention: 'Need attention: ', trial_ending: 'Trial ending. Days left: ', trial_ended: 'Trial ended. In grace until ', trial_closed: 'Trial ended. Public page is off.', renewal_due: 'Renewal due on ', renewal_overdue: 'Payment overdue. In grace until ', renewal_closed: 'Payment overdue. Public page is off.', add: 'Add pharmacy', close: 'Close', allTiers: 'All tiers', pending: 'Documents pending. ', paidUntil: 'Paid until ', extendPaid: 'Extend paid period', title: 'Pharmacies', search: 'Search name, city, phone, licence', all: 'All', trial: 'Trial', active: 'Active', grace: 'Grace', inactive: 'Inactive', none: 'No pharmacies.',
      days: ' days left', docs: 'Missing: ', complete: 'Documents complete', notes: 'Notes', save: 'Save notes', extend: 'Extend trial', activate: 'Mark paid', deactivate: 'Deactivate',
      reactivate: 'Reactivate', banner_off: 'Switch banner off', banner_on: 'Switch banner on', username: 'Change username', upload: 'Upload for them', howMany: 'Extend by how many days?',
      newName: 'New username. Printed QR codes with the old name will stop working.', sure: 'Deactivate this pharmacy? Its staff will be locked out.', noPlan: 'No tier', plans: 'Plan tiers (not public)',
      addPlan: 'Add or update tier', code: 'Code', name: 'Name', price: 'Yearly price', consent: 'Pharmacy asked in writing for this upload', done: 'Done',
      front_photo: 'Front photo', pharmacist_photo: 'Pharmacist photo', owner_photo: 'Owner photo', licence_copy: 'Licence copy' },
    hi: { attention: 'ध्यान चाहिए: ', trial_ending: 'Trial खत्म होने वाला है। बाकी दिन: ', trial_ended: 'Trial खत्म। Grace अवधि: ', trial_closed: 'Trial खत्म। Public page बंद है।', renewal_due: 'Renewal की तारीख: ', renewal_overdue: 'भुगतान बाकी। Grace अवधि: ', renewal_closed: 'भुगतान बाकी। Public page बंद है।', add: 'Pharmacy जोड़ें', close: 'बंद करें', allTiers: 'सभी tier', pending: 'दस्तावेज़ बाकी। ', paidUntil: 'भुगतान मान्य: ', extendPaid: 'Paid अवधि बढ़ाएँ', title: 'Pharmacy', search: 'नाम, शहर, फ़ोन, licence से खोजें', all: 'सभी', trial: 'Trial', active: 'Active', grace: 'Grace', inactive: 'बंद', none: 'कोई pharmacy नहीं।',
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
    b.addEventListener('click', function () { Promise.resolve(fn()).catch(function (e) { toast(SA.phManage.message(e, lang), 'error'); }); });
    return b;
  }
  async function change(id, method, path, body) {
    await api(method, '/admin/sa/pharmacies/' + id + path, body);
    toast(t('done'), 'success');
    await load();
  }

  function noticeText(n) {
    if (n.code === 'trial_ending') return t(n.code) + n.days;
    return t(n.code) + (/closed$/.test(n.code) ? '' : SA.fmtDate(n.date));
  }

  function card(x) {
    var notes = input(t('notes'), x.notes);
    var kind = select(['front_photo', 'pharmacist_photo', 'owner_photo', 'licence_copy'].map(function (k) { return [k, t(k)]; }), x.missing_documents[0] || 'front_photo');
    var file = document.createElement('input'), consent = document.createElement('input');
    file.type = 'file';
    file.accept = 'image/jpeg,image/png,image/webp';
    consent.type = 'checkbox';
    function act(action, extra) { return change(x.id, 'POST', '/action', Object.assign({ action: action }, extra)); }
    var actions = [
      (x.paid_until || x.billing_type === 'trial') && button(t(x.paid_until ? 'extendPaid' : 'extend'), function () { var d = parseInt(prompt(t('howMany'), '15'), 10); return d ? act('extend', { days: d }) : null; }),
      x.off ? button(t('reactivate'), function () { return act('reactivate'); })
        : button(t('deactivate'), function () { return confirm(t('sure')) ? act('deactivate') : null; }),
      button(t(x.banner_off ? 'banner_on' : 'banner_off'), function () { return act(x.banner_off ? 'banner_on' : 'banner_off'); }),
      button(t('username'), function () { var n = prompt(t('newName'), x.username); return n && n !== x.username ? change(x.id, 'PATCH', '', { username: n }) : null; })
    ].filter(Boolean);
    return h('section', 'card sa-card', [
      h('div', 'card-header', [h('h2', null, x.name), h('span', 'badge badge-grey', (lang === 'hi' ? x.tier_name_hi : x.tier_name) + ' · ' + t(x.status) + (x.days_left === null ? '' : ' · ' + x.days_left + t('days')))]),
      x.paid_until && h('p', null, t('paidUntil') + SA.fmtDate(x.paid_until)),
      x.notice && h('p', null, h('strong', null, noticeText(x.notice))),
      h('p', null, [x.username, x.city, x.owner_name, x.mobile, x.email, x.licence_no].filter(Boolean).join(' · ')),
      h('p', null, x.missing_documents.length ? t('pending') + t('docs') + x.missing_documents.map(t).join(', ') : t('complete')),
      SA.phManage.tierControls(x, lang, tiers, load),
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

  async function load(added) {
    if (added === true) { adding = false; form = null; }
    var root = document.getElementById('section-pharmacies');
    if (!root) return;
    try { lang = localStorage.getItem('ms_ph_lang') === 'hi' ? 'hi' : 'en'; } catch (e) { }
    var my = ++seq;
    if (!root.firstChild) root.append(SA.skeleton(4));
    try {
      var res = await Promise.all([
        api('GET', '/admin/sa/pharmacies?q=' + encodeURIComponent(filter.q) + '&status=' + filter.status + '&tier=' + encodeURIComponent(filter.tier)),
        api('GET', '/admin/sa/pharmacies/tiers')]);
      if (my !== seq) return;
      tiers = res[1];
      if (!form || formLang !== lang) { form = SA.phManage.addForm(lang, tiers, load); formLang = lang; }
      var byTier = select([['', t('allTiers')]].concat(tiers.map(function (x) { return [x.code, lang === 'hi' ? x.name_hi : x.name]; })), filter.tier);
      byTier.addEventListener('change', function () { filter.tier = byTier.value; load(); });
      var search = input(t('search'), filter.q);
      var status = select([['', t('all')]].concat(['trial', 'active', 'grace', 'inactive'].map(function (s) { return [s, t(s) + ' (' + res[0].counts[s] + ')']; })), filter.status);
      search.addEventListener('change', function () { filter.q = search.value.trim(); load(); });
      status.addEventListener('change', function () { filter.status = status.value; load(); });
      var items = res[0].items.map(card), due = res[0].items.filter(function (x) { return x.notice; }).length;
      root.replaceChildren.apply(root, [
        h('div', 'sa-ph-row', [h('h1', null, t('title')), button(t(adding ? 'close' : 'add'), function () { adding = !adding; return load(); }, 'btn btn-primary btn-sm'), search, status, byTier, button(lang === 'hi' ? 'English' : 'हिन्दी', function () {
          try { localStorage.setItem('ms_ph_lang', lang === 'hi' ? 'en' : 'hi'); } catch (e) { }
          return load();
        })])
      ].concat(due ? [h('p', null, h('strong', null, t('attention') + due))] : [], adding ? [form] : [], items.length ? items : [h('div', 'sa-empty', t('none'))]));
    } catch (e) {
      root.replaceChildren(SA.errorBox(e.message, load));
    }
  }
  SA.pharmacies = { load: load };
})();