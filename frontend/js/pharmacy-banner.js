/* The pharmacy's own banner: one set of messages for the account page and the stock page. */
(function () {
  'use strict';
  var T = {
    en: { documents: 'Upload all documents to turn stock, billing and the public page back on.',
      trial_ending: '{days} days left in your free trial.',
      trial_ended: 'Your trial has ended. Stock and billing are blocked. The public page shows old prices until {date}, then turns off.',
      trial_closed: 'Your trial has ended. Stock, billing and the public page are off. Please contact us.',
      renewal_due: 'Your plan is paid until {date}. Please renew before then.',
      renewal_overdue: 'Your payment is due. Stock and billing are blocked. The public page shows old prices until {date}, then turns off.',
      renewal_closed: 'Your payment is due. Stock, billing and the public page are off. Please contact us.',
      unpaid: 'Stock and billing are blocked. Please contact us.' },
    hi: { documents: 'Stock, billing और public page चालू करने के लिए सभी दस्तावेज़ upload करें।',
      trial_ending: '{days} दिन का free trial बाकी है।',
      trial_ended: 'आपका trial खत्म हो गया है। Stock और billing बंद हैं। Public page पर {date} तक पुराने दाम दिखेंगे, फिर वह बंद हो जाएगा।',
      trial_closed: 'आपका trial खत्म हो गया है। Stock, billing और public page बंद हैं। हमसे संपर्क करें।',
      renewal_due: 'आपका plan {date} तक paid है। उससे पहले renew करें।',
      renewal_overdue: 'आपका भुगतान बाकी है। Stock और billing बंद हैं। Public page पर {date} तक पुराने दाम दिखेंगे, फिर वह बंद हो जाएगा।',
      renewal_closed: 'आपका भुगतान बाकी है। Stock, billing और public page बंद हैं। हमसे संपर्क करें।',
      unpaid: 'Stock और billing बंद हैं। हमसे संपर्क करें।' }
  };
  /* Documents come first, then the tier notice. Empty string = nothing to say. */
  function text(s, lang) {
    var t = T[lang] || T.en, n = s.notice;
    if (s.blocked === 'documents') return t.documents;
    if (!n) return s.blocked ? t.unpaid : '';
    var d = String(n.date).slice(0, 10).split('-').reverse().join('-');
    return t[n.code].replace('{days}', n.days).replace('{date}', d);
  }
  window.msPharmacyBanner = text;

  var main = document.querySelector('main.main-content');
  var me = (typeof getDoctor === 'function' && getDoctor()) || {};
  if (!main || me.facility_type !== 'pharmacy') return;
  var lang = 'en';
  try { lang = localStorage.getItem('ms_ph_lang') === 'hi' ? 'hi' : 'en'; } catch (e) { }
  api('GET', '/pharmacy-account/status', null, false, true).then(function (s) {
    var message = s && text(s, lang);
    if (!message) return;
    var box = document.createElement('div');
    box.className = 'card';
    box.setAttribute('role', 'status');
    box.style.cssText = 'padding:12px 16px;margin-bottom:16px;font-weight:600';
    box.textContent = message;
    main.prepend(box);
  }).catch(function () { });
})();