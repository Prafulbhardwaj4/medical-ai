/* Free-trial form: details, then the WhatsApp code. Server text is only ever written as text. */
(function () {
  'use strict';
  var form = document.getElementById('trialForm');
  if (!form) return;
  var codeForm = document.getElementById('codeForm'), msg = document.getElementById('trialMsg');
  var BASE = window.MEDSCRIBE_API_BASE || '', token = '', requestId = '';
  var lang = document.documentElement.lang.indexOf('hi') === 0 ? 'hi' : 'en';
  var T = {
    en: { sent: 'Code sent on WhatsApp.', done: 'Account created. Your temporary password is coming on WhatsApp. Login ID: ', login: 'Log in', page: 'Page username: ',
      captcha: 'The characters did not match. Try the new picture.', not_eligible: 'A trial cannot be started with these details. Please contact us.', signup_closed: 'New trial signups are closed. Please contact us.',
      username_taken: 'That username is taken.', username_format: 'Username: 4 to 30 small letters, numbers or hyphens.', username_reserved: 'That username is not allowed.',
      licence_format: 'Check the licence number.', email_format: 'Check the email address.', field_required: 'Fill in all required fields.',
      otp_wait: 'Wait one minute before asking again.', otp_limit: 'Too many codes for this number. Try later.', otp_daily_cap: 'Signups are full for today. Try tomorrow.',
      otp_unavailable: 'We cannot send the code right now.', code_wrong: 'Wrong code.', code_expired: 'The code has expired. Send it again.',
      code_attempts: 'Too many wrong tries. Send a new code.', error: 'Something went wrong. Check the details and try again.' },
    hi: { sent: 'Code WhatsApp पर भेज दिया गया।', done: 'Account बन गया। अस्थायी password WhatsApp पर आ रहा है। Login ID: ', login: 'Login करें', page: 'Page username: ',
      captcha: 'अक्षर मेल नहीं खाए। नई तस्वीर से कोशिश करें।', not_eligible: 'इस विवरण से trial शुरू नहीं हो सकता। हमसे संपर्क करें।', signup_closed: 'नए trial signup बंद हैं। हमसे संपर्क करें।',
      username_taken: 'यह username पहले से लिया हुआ है।', username_format: 'Username: 4 से 30 छोटे अक्षर, अंक या hyphen।', username_reserved: 'यह username नहीं ले सकते।',
      licence_format: 'Licence नंबर जाँचें।', email_format: 'Email जाँचें।', field_required: 'सभी ज़रूरी जानकारी भरें।',
      otp_wait: 'दोबारा माँगने से पहले एक मिनट रुकें।', otp_limit: 'इस नंबर पर बहुत code भेजे गए। बाद में कोशिश करें।', otp_daily_cap: 'आज के signup पूरे हो गए। कल कोशिश करें।',
      otp_unavailable: 'अभी code नहीं भेज सकते।', code_wrong: 'गलत code।', code_expired: 'Code की समय सीमा खत्म हो गई। दोबारा भेजें।',
      code_attempts: 'बहुत बार गलत code। नया code भेजें।', error: 'कुछ गलत हुआ। विवरण जाँचकर फिर कोशिश करें।' }
  }[lang];
  function say(text) { msg.textContent = text; }
  function captcha() {
    return fetch(BASE + '/auth/captcha').then(function (r) { return r.json(); }).then(function (c) {
      token = c.token;
      var img = new Image();
      img.alt = 'captcha';
      img.src = 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(c.svg);
      document.getElementById('trialCaptcha').replaceChildren(img);
      form.elements.captcha_answer.value = '';
    }).catch(function () { say(T.error); });
  }
  function post(path, body, button) {
    button.disabled = true;
    say('');
    return fetch(BASE + '/public/pharmacy-signup/' + path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })
      .then(function (r) {
        return r.json().then(function (data) {
          if (!r.ok) throw new Error(T[data.detail] || T.error);
          return data;
        });
      }).finally(function () { button.disabled = false; });
  }
  form.addEventListener('submit', function (e) {
    e.preventDefault();
    var body = Object.fromEntries(new FormData(form));
    body.consent = form.elements.consent.checked;
    body.captcha_token = token;
    post('start', body, e.submitter).then(function (r) {
      requestId = r.request_id;
      form.hidden = true;
      codeForm.hidden = false;
      say(T.sent);
    }).catch(function (err) { say(err.message); captcha(); });
  });
  codeForm.addEventListener('submit', function (e) {
    e.preventDefault();
    post('verify', { request_id: requestId, code: codeForm.elements.code.value.trim() }, e.submitter).then(function (r) {
      codeForm.hidden = true;
      say(T.done + r.login_id + ' · ' + T.page + r.username + ' · ');
      var link = document.createElement('a');
      link.href = '/login';
      link.textContent = T.login;
      msg.append(link);
    }).catch(function (err) { say(err.message); });
  });
  document.getElementById('resendCode').addEventListener('click', function (e) {
    post('resend', { request_id: requestId }, e.currentTarget).then(function (r) {
      requestId = r.request_id;
      say(T.sent);
    }).catch(function (err) { say(err.message); });
  });
  document.getElementById('trialReload').addEventListener('click', captcha);
  captcha();
})();