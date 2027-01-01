const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');
const { JSDOM } = require('jsdom');
const code = fs.readFileSync(path.join(__dirname, '..', 'frontend/js/pharmacy-finder.js'), 'utf8');
const wait = () => new Promise(r => setTimeout(r, 20));

test('price sort appears only for medicine search, which survives a city change', async () => {
  const dom = new JSDOM('<html lang="en"><body><div id="r"></div></body></html>', { runScripts: 'outside-only', url: 'https://www.scribekare.com/pharmacy-list' });
  const w = dom.window, calls = [];
  w.fetch = url => {
    calls.push(url);
    const body = /\/states/.test(url) ? ['UP'] : /\/cities/.test(url) ? ['Agra', 'Meerut'] : { items: [], total: 0, seed: '1' };
    return Promise.resolve({ ok: true, json: () => Promise.resolve(body) });
  };
  w.eval(code);
  const root = w.document.getElementById('r');
  w.PharmacyFinder.mount(root, { state: 'UP', city: 'Agra' });
  await wait();
  const sort = root.querySelector('select[aria-label="Sort by price"]');
  assert.equal(sort.hidden, true);
  const med = root.querySelector('input[aria-label="Search medicine"]');
  med.value = 'para';
  med.nextElementSibling.click();
  await wait();
  assert.equal(sort.hidden, false);
  const city = root.querySelector('select[aria-label="Select city"]');
  city.value = 'Meerut';
  city.onchange();
  await wait();
  assert.match(calls.at(-1), /search\/medicines.*city=Meerut/);
  assert.equal(sort.hidden, false);
  w.close();
});