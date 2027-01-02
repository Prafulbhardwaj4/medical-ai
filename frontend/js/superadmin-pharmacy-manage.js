/* Super Admin: add-pharmacy form, tier and payment controls. Loaded before superadmin-pharmacies.js. */
(function () {
  'use strict';
  var SA = window.SA;
  if (!SA) return;
  var h = SA.h, BASE = '/admin/sa/pharmacies', KINDS = ['front_photo', 'pharmacist_photo', 'owner_photo', 'licence_copy'];
  var T = {
    en: { add: 'Add pharmacy', name: 'Pharmacy name', owner_name: 'Owner name', licence_no: 'Licence number', licence_holder: 'Licence holder',
      pharmacist_name: 'Pharmacist name', pharmacist_reg_no: 'Pharmacist registration number', mobile: 'WhatsApp mobile', email: 'Email (optional)',
      address: 'Address', state: 'State', city: 'City', username: 'Username', retail: 'Retail', wholesale: 'Wholesale', tier: 'Tier', create: 'Create pharmacy',
      docs: 'Documents and photos (optional)', consent: 'Pharmacy asked in writing for this upload', consentNeeded: 'Tick the consent box to upload files.',
      created: 'Pharmacy created. Temporary password sent by WhatsApp. Login: ', unpaid: ' Record a payment to open stock and billing.',
      uploadFailed: ' Some files did not upload. Add them from the card below.', change: 'Change tier', sure: 'Change the tier of this pharmacy?',
      amount: 'Amount (₹)', paidOn: 'Payment date', pay: 'Mark payment received', paySure: 'Record this payment?', done: 'Done',
      front_photo: 'Front photo', pharmacist_photo: 'Pharmacist photo', owner_photo: 'Owner photo', licence_copy: 'Licence copy',
      field_required: 'Fill every required field.', email_format: 'Check the email address.', licence_format: 'Check the licence number.',
      licence_taken: 'This licence number already exists.', username_format: 'Username: 4 to 30 small letters, numbers or hyphens.',
      username_reserved: 'This username is reserved.', username_taken: 'This username is taken.', tier_unknown: 'This tier is not available.',
      same_tier: 'It is already on this tier.', not_paid_tier: 'Payments apply to paid tiers only.', date_future: 'The payment date cannot be in the future.',
      cannot_extend: 'This account cannot be extended.', not_inactive: 'This account is not deactivated.', otp_unavailable: 'WhatsApp message could not be prepared. Nothing was saved.',
      try_again: 'Please try again.', file_type: 'Use a JPG, PNG or WEBP image.', file_too_large: 'Each file must be under 5 MB.', check: 'Check the form and try again.' },
    hi: { add: 'Pharmacy जोड़ें', name: 'Pharmacy का नाम', owner_name: 'मालिक का नाम', licence_no: 'Licence number', licence_holder: 'Licence धारक',
      pharmacist_name: 'Pharmacist का नाम', pharmacist_reg_no: 'Pharmacist registration number', mobile: 'WhatsApp mobile', email: 'Email (वैकल्पिक)',
      address: 'पता', state: 'राज्य', city: 'शहर', username: 'Username', retail: 'Retail', wholesale: 'Wholesale', tier: 'Tier', create: 'Pharmacy बनाएँ',
      docs: 'दस्तावेज़ और फ़ोटो (वैकल्पिक)', consent: 'Pharmacy ने लिखकर यह upload करने को कहा है', consentNeeded: 'Files upload करने के लिए सहमति का box चुनें।',
      created: 'Pharmacy बन गई। Temporary password WhatsApp से भेजा गया। Login: ', unpaid: ' Stock और billing खोलने के लिए भुगतान दर्ज करें।',
      uploadFailed: ' कुछ files upload नहीं हुईं। उन्हें नीचे card से जोड़ें।', change: 'Tier बदलें', sure: 'इस pharmacy का tier बदलें?',
      amount: 'रकम (₹)', paidOn: 'भुगतान की तारीख', pay: 'भुगतान मिला दर्ज करें', paySure: 'यह भुगतान दर्ज करें?', done: 'हो गया',
      front_photo: 'सामने की फ़ोटो', pharmacist_photo: 'Pharmacist की फ़ोटो', owner_photo: 'मालिक की फ़ोटो', licence_copy: 'Licence की copy',
      field_required: 'सभी ज़रूरी खाने भरें।', email_format: 'Email जाँचें।', licence_format: 'Licence number जाँचें।',
      licence_taken: 'यह licence number पहले से है।', username_format: 'Username: 4 से 30 छोटे अक्षर, अंक या hyphen।',
      username_reserved: 'यह username आरक्षित है।', username_taken: 'यह username लिया जा चुका है।', tier_unknown: 'यह tier उपलब्ध नहीं है।',
      same_tier: 'यह पहले से इसी tier पर है।', not_paid_tier: 'भुगतान केवल paid tier पर दर्ज होता है।', date_future: 'भुगतान की तारीख आगे की नहीं हो सकती।',
      cannot_extend: 'यह account बढ़ाया नहीं जा सकता।', not_inactive: 'यह account बंद नहीं है।', otp_unavailable: 'WhatsApp message तैयार नहीं हुआ। कुछ save नहीं हुआ।',
      try_again: 'दोबारा कोशिश करें।', file_type: 'JPG, PNG या WEBP image लगाएँ।', file_too_large: 'हर file 5 MB से छोटी हो।', check: 'Form जाँचकर दोबारा कोशिश करें।' }
  };

  function message(e, lang) { return T[lang][e.message] || (e.status === 422 ? T[lang].check : e.message); }
  function input(label, type, value) {
    var el = document.createElement('input');
    el.className = 'form-control';
    el.type = type || 'text';
    el.placeholder = label;
    el.title = label;
    el.setAttribute('aria-label', label);
    el.value = value || '';
    return el;
  }
  function select(pairs, value) {
    var el = document.createElement('select');
    el.className = 'form-control';
    pairs.forEach(function (p) { el.add(new Option(p[1], p[0])); });
    if (value) el.value = value;
    return el;
  }
  function tierPairs(tiers, lang) { return tiers.map(function (x) { return [x.code, lang === 'hi' ? x.name_hi : x.name]; }); }
  function button(label, lang, fn) {
    var b = h('button', 'btn btn-outline btn-sm', label);
    b.type = 'button';
    b.addEventListener('click', function () { Promise.resolve(fn()).catch(function (e) { toast(message(e, lang), 'error'); }); });
    return b;
  }

  function addForm(lang, tiers, reload) {
    var s = T[lang], fields = {}, files = {}, typed = false, consent = document.createElement('input');
    consent.type = 'checkbox';
    ['name', 'owner_name', 'licence_no', 'licence_holder', 'pharmacist_name', 'pharmacist_reg_no', 'mobile', 'email', 'address', 'state', 'city', 'username']
      .forEach(function (k) { fields[k] = input(s[k], k === 'email' ? 'email' : k === 'mobile' ? 'tel' : 'text'); });
    fields.business_type = select([['retail', s.retail], ['wholesale', s.wholesale]]);
    fields.tier_code = select(tierPairs(tiers, lang));
    fields.tier_code.setAttribute('aria-label', s.tier);
    fields.username.addEventListener('input', function () { typed = !!fields.username.value; });
    fields.name.addEventListener('change', async function () {
      if (typed || fields.name.value.trim().length < 2) return;
      try { fields.username.value = (await api('GET', BASE + '/suggest-username?name=' + encodeURIComponent(fields.name.value.trim()), null, false, true)).username; } catch (e) { }
    });
    var uploads = KINDS.map(function (k) {
      files[k] = input(s[k], 'file');
      files[k].accept = 'image/jpeg,image/png,image/webp';
      return h('label', null, [s[k] + ' ', files[k]]);
    });
    var submit = button(s.create, lang, async function () {
      var body = {};
      Object.keys(fields).forEach(function (k) { body[k] = fields[k].value.trim(); });
      if (Object.keys(body).some(function (k) { return !body[k] && k !== 'email' && k !== 'username'; })) return toast(s.field_required, 'error');
      var picked = KINDS.filter(function (k) { return files[k].files[0]; });
      if (picked.length && !consent.checked) return toast(s.consentNeeded, 'error');
      submit.disabled = true;
      try {
        var made = await api('POST', BASE, body), failed = false;
        for (var i = 0; i < picked.length; i++) {
          var form = new FormData();
          form.append('kind', picked[i]);
          form.append('consent', 'true');
          form.append('file', files[picked[i]].files[0]);
          try { await api('POST', '/pharmacy-account/assisted/' + made.id + '/files', form, true); } catch (e) { failed = true; }
        }
        toast(s.created + made.login_id + (made.billing_type === 'monthly' ? s.unpaid : '') + (failed ? s.uploadFailed : ''), failed ? 'error' : 'success');
        await reload(true);
      } finally { submit.disabled = false; }
    });
    return h('section', 'card sa-card', [
      h('div', 'card-header', [h('h2', null, s.add)]),
      h('div', 'sa-ph-row', Object.keys(fields).map(function (k) { return fields[k]; })),
      h('p', null, s.docs),
      h('div', 'sa-ph-row', uploads),
      h('div', 'sa-ph-row', [h('label', null, [consent, ' ' + s.consent])]),
      h('div', 'sa-ph-row', [submit])
    ]);
  }

  function tierControls(x, lang, tiers, reload) {
    var s = T[lang], pick = select(tierPairs(tiers, lang), x.tier_code);
    pick.setAttribute('aria-label', s.tier);
    async function send(path, body) {
      await api('POST', BASE + '/' + x.id + path, body);
      toast(s.done, 'success');
      await reload();
    }
    var parts = [pick, button(s.change, lang, function () { return confirm(s.sure) ? send('/tier', { tier_code: pick.value }) : null; })];
    if (x.billing_type === 'monthly') {
      var now = new Date(), amount = input(s.amount, 'number', x.price), on = input(s.paidOn, 'date',
        now.getFullYear() + '-' + String(now.getMonth() + 1).padStart(2, '0') + '-' + String(now.getDate()).padStart(2, '0'));
      parts.push(amount, on, button(s.pay, lang, function () {
        if (!(Number(amount.value) > 0) || !on.value) return toast(s.field_required, 'error');
        return confirm(s.paySure) ? send('/payment', { amount: amount.value, paid_on: on.value }) : null;
      }));
    }
    return h('div', 'sa-ph-row', parts);
  }

  SA.phManage = { addForm: addForm, tierControls: tierControls, message: message };
})();