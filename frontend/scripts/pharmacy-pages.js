const CSS = '<link rel="stylesheet" href="/css/pharmacy.css">';

module.exports = icon => ({
  'solutions/pharmacy': () => `${CSS}<section class="section sk-sol"><div class="wrap sk-strip">
<div><div class="sec-head"><h1>Pharmacy software with your own public page</h1></div>
<p class="lead">Stock, billing and a public page with QR for retail and hospital pharmacies.</p>
<div class="hero-ctas"><a class="btn btn-primary btn-lg" href="#trial">Start free trial</a><a class="btn btn-ghost btn-lg" href="/pharmacy-list">Pharmacy list</a></div></div>
<div class="card sk-board"><span class="badge b-teal">Sample data</span><ol>${[
    ['pill', 'Stock', 'Batch and expiry'],
    ['rupee', 'Billing', 'GST invoice'],
    ['users', 'Public page', 'Price and availability'],
    ['qr', 'Counter sign', 'Scan to see medicines and prices']
  ].map(([ic, name, line], i) => `<li style="--i:${i}">${icon(ic)}<b>${name}</b><span>${line}</span></li>`).join('')}</ol></div></div></section>
<section class="section alt"><div class="wrap"><div class="sec-head"><h2>What we offer</h2></div><div class="tz">${[
    ['pill', 'Stock by batch and expiry, with low-stock alerts.'],
    ['rupee', 'Billing with GST invoices.'],
    ['doc', 'Add medicines one by one or import them from Excel.'],
    ['users', 'A public page with prices and availability, never stock quantities.'],
    ['qr', 'A QR code and a counter sign for your shop.']
  ].map(([ic, text]) => `<div class="card sk-feat">${icon(ic)}<p>${text}</p></div>`).join('')}</div></div></section>
<section class="section"><div class="wrap"><ul class="ph-trust">
<li>${icon('check')}<span>Built to help meet the UP pharmacy website directive.</span></li>
<li>${icon('shield')}<span>Built following the principles of India's Digital Personal Data Protection (DPDP) Act.</span></li>
<li>${icon('doc')}<span>We have applied for ABDM integration.</span></li></ul>
<div class="card ph-soon"><span class="badge b-teal">Coming soon</span><h2>Online orders and delivery options</h2></div></div></section>
<section class="section alt" id="trial"><div class="wrap"><div class="sec-head"><h2>Start your 90-day free trial</h2></div>
<form class="card ph-form" id="trialForm">
<label><span>Your name (licence holder)</span><input name="name" required maxlength="100" autocomplete="name"></label>
<label><span>Pharmacy name</span><input name="pharmacy_name" required maxlength="150"></label>
<label><span>Owner name</span><input name="owner_name" required maxlength="100"></label>
<label><span>Drug licence number</span><input name="licence_no" required maxlength="60"></label>
<label><span>WhatsApp number</span><input name="mobile" required inputmode="numeric" maxlength="10" autocomplete="tel-national"></label>
<label><span>Email (optional)</span><input name="email" type="email" maxlength="150" autocomplete="email"></label>
<label class="ph-wide"><span>Address</span><input name="address" required minlength="5" maxlength="300"></label>
<label><span>State</span><input name="state" required maxlength="80"></label>
<label><span>City</span><input name="city" required maxlength="80"></label>
<label class="ph-wide"><span>Page username (optional): small letters, numbers and hyphen</span><input name="username" maxlength="30" pattern="[a-z0-9\\-]{4,30}"></label>
<div class="ph-wide ph-captcha"><div id="trialCaptcha"></div><button type="button" class="btn btn-ghost" id="trialReload">New picture</button></div>
<label class="ph-wide"><span>Type the characters in the picture</span><input name="captcha_answer" required maxlength="20" autocomplete="off"></label>
<label class="ph-wide ph-check"><input type="checkbox" name="consent" required><span>I agree that ScribeKare may store these details to create my account and show pharmacy details on the public page.</span></label>
<button class="btn btn-primary btn-lg ph-wide" type="submit">Send WhatsApp code</button></form>
<form class="card ph-form" id="codeForm" hidden>
<label class="ph-wide"><span>6-digit code sent on WhatsApp (valid 5 minutes)</span><input name="code" required inputmode="numeric" maxlength="6" autocomplete="one-time-code"></label>
<button class="btn btn-primary btn-lg" type="submit">Create account</button><button class="btn btn-ghost btn-lg" type="button" id="resendCode">Send code again</button></form>
<p class="lead" id="trialMsg" role="status"></p></div></section>
<script src="/js/pharmacy-signup.js" defer></script>`,

  'pharmacy-list': () => `${CSS}<section class="section"><div class="wrap">
<div class="sec-head"><h1>Find a pharmacy</h1></div>
<p class="lead">Check medicine prices and availability. No login needed.</p>
<noscript><p>Turn on JavaScript to search pharmacies.</p></noscript>
<div id="pharmacyFinder" data-public></div></div></section>
<script src="/js/pharmacy-finder.js" defer></script>`
});