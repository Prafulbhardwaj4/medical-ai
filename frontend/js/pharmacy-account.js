/* Pharmacy owner's page: status, QR, documents, details, pharmacists. */
(function () {
  'use strict';
  if (!requireAuth()) return;
  var me = getDoctor() || {};
  if (me.role !== 'admin' || me.facility_type !== 'pharmacy') { window.location.href = '/pages/login.html'; return; }
  var lang = 'en';
  try { lang = localStorage.getItem('ms_ph_lang') === 'hi' ? 'hi' : 'en'; sessionStorage.removeItem('ms_act_as'); } catch (e) { }
  var T = {
    en: { signout: 'Sign out', stock: 'Stock and prices', billing: 'Dispense and billing', qr: 'QR and counter sign', qrPng: 'Download QR', qrPdf: 'Download counter sign',
      docs: 'Photos and documents', kind: 'Document', file: 'Image (JPG, PNG or WebP, up to 5 MB)', agree: 'I agree', upload: 'Upload', missing: 'Still needed: ', complete: 'All documents uploaded.',
      details: 'Pharmacy details', save: 'Save', team: 'Add a pharmacist', add: 'Add pharmacist', name: 'Name', email: 'Email', mobile: 'Mobile', ok: 'OK', temp: 'Temporary password (shown once): ',
      remind: 'Upload your documents soon. After 7 days the public page, QR, stock and billing stop until you do.', code: 'Enter the 6-digit code sent on WhatsApp to ',
      saved: 'Saved.', pharmacist: 'Add the registered pharmacist name and number below. The public page and QR stay off until you do.', days: ' days left in your free trial.', blockedDocs: 'Upload all documents to turn stock, billing and the public page back on.', unpaid: 'Your trial has ended. Stock and billing are blocked.',
      front_photo: 'Pharmacy front photo', pharmacist_photo: 'Pharmacist photo', owner_photo: 'Owner photo', licence_copy: 'Licence copy',
      owner_name: 'Owner name', pharmacist_name: 'Registered pharmacist', pharmacist_reg_no: 'Pharmacist registration number', address: 'Address', city: 'City', state: 'State' },
    hi: { signout: 'Sign out करें', stock: 'Stock और दाम', billing: 'दवा देना और billing', qr: 'QR और counter sign', qrPng: 'QR download करें', qrPdf: 'Counter sign download करें',
      docs: 'फ़ोटो और दस्तावेज़', kind: 'दस्तावेज़', file: 'फ़ोटो (JPG, PNG या WebP, 5 MB तक)', agree: 'मैं सहमत हूँ', upload: 'Upload करें', missing: 'अभी बाकी: ', complete: 'सभी दस्तावेज़ upload हो गए।',
      details: 'Pharmacy का विवरण', save: 'Save करें', team: 'Pharmacist जोड़ें', add: 'Pharmacist जोड़ें', name: 'नाम', email: 'Email', mobile: 'Mobile', ok: 'ठीक है', temp: 'अस्थायी password (एक बार दिखेगा): ',
      remind: 'दस्तावेज़ जल्द upload करें। 7 दिन के बाद upload होने तक public page, QR, stock और billing बंद रहेंगे।', code: 'WhatsApp पर भेजा गया 6 अंकों का code लिखें, नंबर ',
      saved: 'Save हो गया।', pharmacist: 'नीचे registered pharmacist का नाम और नंबर भरें। तब तक public page और QR बंद रहेंगे।', days: ' दिन का free trial बाकी है।', blockedDocs: 'Stock, billing और public page चालू करने के लिए सभी दस्तावेज़ upload करें।', unpaid: 'आपका trial खत्म हो गया है। Stock और billing बंद हैं।',
      front_photo: 'Pharmacy के सामने की फ़ोटो', pharmacist_photo: 'Pharmacist की फ़ोटो', owner_photo: 'मालिक की फ़ोटो', licence_copy: 'Licence की copy',
      owner_name: 'मालिक का नाम', pharmacist_name: 'Registered pharmacist', pharmacist_reg_no: 'Pharmacist registration नंबर', address: 'पता', city: 'शहर', state: 'राज्य' }
  }[lang];
  var FIELDS = ['owner_name', 'email', 'pharmacist_name', 'pharmacist_reg_no', 'mobile', 'address', 'city', 'state'];
  var saved = {};
  function $(id) { return document.getElementById(id); }
  document.documentElement.lang = lang;
  document.querySelectorAll('[data-t]').forEach(function (n) { n.textContent = T[n.dataset.t]; });
  $('lang').textContent = lang === 'hi' ? 'English' : 'हिन्दी';
  $('lang').onclick = function () {
    try { localStorage.setItem('ms_ph_lang', lang === 'hi' ? 'en' : 'hi'); } catch (e) { }
    location.reload();
  };
  fillTopbar();
  function run(fn) { return function () { fn().catch(function (e) { toast(e.message, 'error'); }); }; }

  async function status() {
    var s = await api('GET', '/pharmacy-account/status');
    var text = s.blocked === 'documents' ? T.blockedDocs : s.blocked ? T.unpaid : s.trial_banner ? s.days_left + T.days : s.missing.length ? T.remind : s.pharmacist_needed ? T.pharmacist : '';
    $('banner').textContent = text;
    $('banner').hidden = !text;
    $('missing').textContent = s.missing.length ? T.missing + s.missing.map(function (k) { return T[k]; }).join(', ') : T.complete;
    $('consent-text').textContent = s.consent_text;
    if (s.reminder_modal && !$('remind').open) $('remind').showModal();
  }
  ['front_photo', 'pharmacist_photo', 'owner_photo', 'licence_copy'].forEach(function (k) { $('kind').add(new Option(T[k], k)); });
  $('upload').onclick = run(async function () {
    var form = new FormData();
    form.append('kind', $('kind').value);
    form.append('consent', $('consent').checked);
    if (!$('file').files[0]) return;
    form.append('file', $('file').files[0]);
    await api('POST', '/pharmacy-account/files', form, true);
    $('file').value = '';
    $('consent').checked = false;
    toast(T.saved, 'success');
    await status();
  });
  $('qr-png').onclick = function () { downloadFile('/pharmacy-account/qr.png', 'pharmacy-qr.png'); };
  $('qr-pdf').onclick = function () { downloadFile('/pharmacy-account/counter-sign.pdf', 'counter-sign.pdf'); };

  async function details() {
    saved = await api('GET', '/pharmacy-account/profile');
    $('fields').replaceChildren.apply($('fields'), FIELDS.map(function (k) {
      var label = document.createElement('label'), input = document.createElement('input');
      input.id = 'f-' + k;
      input.value = saved[k];
      input.maxLength = 200;
      label.append(T[k] || k, input);
      return label;
    }));
  }
  async function verify(requestId, number) {
    var code = await ask(T.code + number);
    await api('POST', '/phone-change/verify', { request_id: requestId, code: code });
    return requestId;
  }
  function ask(text) {
    return new Promise(function (resolve, reject) {
      var d = document.createElement('dialog'), input = document.createElement('input'), ok = document.createElement('button'), p = document.createElement('p');
      p.textContent = text;
      input.inputMode = 'numeric';
      input.maxLength = 6;
      ok.className = 'btn btn-primary';
      ok.textContent = T.ok;
      ok.onclick = function () { d.close(input.value.trim()); };
      d.append(p, input, ok);
      d.onclose = function () { var v = d.returnValue; d.remove(); if (v) resolve(v); else reject(new Error('—')); };
      document.querySelector('.pa').append(d);
      d.showModal();
    });
  }
  $('save').onclick = run(async function () {
    var now = {};
    FIELDS.forEach(function (k) { now[k] = $('f-' + k).value.trim(); });
    /* Mobile first, on its own: asking for a new code cancels the earlier one */
    if (now.mobile !== saved.mobile) {
      var sent = await api('POST', '/phone-change/send', { subject_kind: 'staff', subject_id: me.id, new_phone: now.mobile });
      var body = Object.assign({}, saved, { mobile: now.mobile, mobile_change_id: await verify(sent.request_id, now.mobile) });
      delete body.username; delete body.name; delete body.licence_no;
      saved = await api('PATCH', '/pharmacy-account/profile', body);
      now.mobile = saved.mobile;
    }
    if (['address', 'city', 'state'].some(function (k) { return now[k] !== saved[k]; })) {
      var code = await api('POST', '/pharmacy-account/address-code');
      now.address_change_id = await verify(code.request_id, saved.mobile);
    }
    await api('PATCH', '/pharmacy-account/profile', now);
    toast(T.saved, 'success');
    await details();
  });
  $('add').onclick = run(async function () {
    var r = await api('POST', '/admin/doctors', { hospital_id: me.hospital_id, role: 'pharmacy', title: '',
      name: $('s-name').value, email: $('s-email').value, phone: $('s-phone').value });
    $('temp').textContent = T.temp + r.temporary_password;
  });
  run(status)();
  run(details)();
})();