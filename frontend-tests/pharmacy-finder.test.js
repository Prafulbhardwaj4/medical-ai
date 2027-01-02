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

async function finder(states, cities, opts, { lang = 'en', before } = {}) {
  const dom = new JSDOM(`<html lang="${lang}"><body><div id="r"></div></body></html>`, { runScripts: 'outside-only', url: 'https://www.scribekare.com/pharmacy-list' });
  const w = dom.window, calls = [];
  w.fetch = url => {
    calls.push(url);
    const body = /\/states/.test(url) ? states : /\/cities/.test(url) ? cities : { items: [], total: 0, seed: '1' };
    return Promise.resolve({ ok: true, json: () => Promise.resolve(body) });
  };
  if (before) before(w);
  w.eval(code);
  const root = w.document.getElementById('r');
  w.PharmacyFinder.mount(root, opts);
  await wait();
  const [state, city] = root.querySelectorAll('select');
  const picked = [state.value, city.value];
  const shown = calls.some(u => /\/public\/pharmacies\?state=/.test(u));
  const text = [state.options[0].textContent, city.options[0].textContent];
  w.close();
  return { picked, shown, text };
}

test('one state and one city are preselected and results show at once', async () => {
  const r = await finder(['UP'], ['Agra']);
  assert.deepEqual(r.picked, ['UP', 'Agra']);
  assert.equal(r.shown, true);
});

test('several states: nothing is selected', async () => {
  const r = await finder(['Bihar', 'UP'], ['Agra']);
  assert.deepEqual(r.picked, ['', '']);
  assert.deepEqual(r.text, ['Select state', 'Select city']);
  assert.equal(r.shown, false);
});

test('one state with several cities: only the state is selected', async () => {
  const r = await finder(['UP'], ['Agra', 'Meerut']);
  assert.deepEqual(r.picked, ['UP', '']);
  assert.equal(r.shown, false);
});

test('saved default wins over an earlier pick, ignoring letter case', async () => {
  const r = await finder(['Bihar', 'UP'], ['Agra', 'Meerut'], { state: 'up', city: 'meerut' },
    { before: w => { w.sessionStorage.setItem('sk_ph_state', 'Bihar'); w.sessionStorage.setItem('sk_ph_city', 'Agra'); } });
  assert.deepEqual(r.picked, ['UP', 'Meerut']);
  assert.equal(r.shown, true);
});

test('saved default with no pharmacy left falls back to the only choice', async () => {
  const r = await finder(['UP'], ['Agra'], { state: 'Goa', city: 'Panaji' });
  assert.deepEqual(r.picked, ['UP', 'Agra']);
});

test('Hindi shows the same preselected results', async () => {
  const one = await finder(['UP'], ['Agra'], {}, { lang: 'hi' });
  assert.deepEqual(one.picked, ['UP', 'Agra']);
  assert.equal(one.shown, true);
  const many = await finder(['Bihar', 'UP'], [], {}, { lang: 'hi' });
  assert.deepEqual(many.text, ['राज्य चुनें', 'शहर चुनें']);
});