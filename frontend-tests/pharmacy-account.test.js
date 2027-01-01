const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');
const read = p => fs.readFileSync(path.join(__dirname, '..', 'frontend', p), 'utf8').replace(/\r\n/g, '\n');

test('admin-to-pharmacist switch is a view only: no request, no account', () => {
  const api = read('js/api.js');
  const body = api.slice(api.indexOf('function renderPharmacyViewSwitch'), api.indexOf('function saveSession'));
  assert.ok(body.includes('ms_act_as') && !/api\(|fetch\(|saveSession\(/.test(body));
});

test('two roles only, and both languages', () => {
  const js = read('js/pharmacy-account.js');
  assert.ok(!/billing staff|billing_staff/i.test(js + read('pages/pharmacy-account.html')));
  assert.ok(js.includes("role: 'pharmacy'") && /hi: \{ signout/.test(js));
});