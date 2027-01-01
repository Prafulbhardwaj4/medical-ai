// Run after: node frontend/scripts/build.js
const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const path = require('path');
const root = path.join(__dirname, '..', 'frontend');
const read = f => fs.readFileSync(path.join(root, f), 'utf8');
const EN = "Built following the principles of India's Digital Personal Data Protection (DPDP) Act.";
const HI = 'भारत के Digital Personal Data Protection (DPDP) Act के सिद्धांतों के अनुसार बनाया गया।';
const ABDM_EN = 'We have applied for ABDM integration.';
const ABDM_HI = 'हमने ABDM इंटीग्रेशन के लिए आवेदन किया है।';
const ld = html => [...html.matchAll(/<script type="application\/ld\+json">([\s\S]*?)<\/script>/g)].map(m => m[1]).join('');

test('DPDP line is visible and in JSON-LD, both languages', () => {
  for (const p of ['home', 'why-scribekare', 'security', 'solutions/pharmacy']) {
    for (const [file, line] of [[`pages/${p}.html`, EN], [`pages/hi/${p}.html`, HI]]) {
      const html = read(file);
      assert.ok(html.includes(`<span>${line}</span>`), file + ' visible');
      assert.ok(ld(html).includes(line), file + ' JSON-LD');
      const abdm = line === EN ? ABDM_EN : ABDM_HI;
      assert.ok(html.includes(`<span>${abdm}</span>`), file + ' ABDM visible');
      assert.ok(ld(html).includes(abdm), file + ' ABDM JSON-LD');
    }
  }
});

test('coming soon card is on pricing and pharmacy pages', () => {
  for (const f of ['pages/pricing.html', 'pages/solutions/pharmacy.html']) assert.ok(read(f).includes('ph-soon'), f);
});

test('no other ABDM or ABHA wording and no banned claims on public pages', () => {
  const pages = ['home', 'why-scribekare', 'security', 'pricing', 'faq', 'whats-coming', 'solutions/pharmacy', 'pharmacy-list']
    .flatMap(p => [`pages/${p}.html`, `pages/hi/${p}.html`]);
  for (const f of [...pages, 'llms.txt', 'js/hi-dom.js', 'js/home-1.js']) {
    const rest = read(f).split(ABDM_EN).join('').split(ABDM_HI).join('');
    assert.ok(!/abdm|abha|DPDP certified|fully compliant|FSDA approved/i.test(rest), f);
  }
});

test('admin/pharmacist switch is a view only: no API call, no new account', () => {
  const fn = read('js/api.js').split('function renderPharmacyViewSwitch')[1].split('function saveSession')[0];
  assert.ok(fn.includes('ms_act_as'));
  assert.ok(!/api\(|fetch\(|saveSession|\/admin\/doctors/.test(fn));
});