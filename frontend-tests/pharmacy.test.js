const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');
const read = p => fs.readFileSync(path.join(__dirname, '..', 'frontend', p), 'utf8');

test('pages exist in both languages with alternates and sitemap entries', () => {
  for (const slug of ['solutions/pharmacy', 'pharmacy-list']) {
    for (const prefix of ['', 'hi/']) {
      const html = read(`pages/${prefix}${slug}.html`);
      assert.ok(html.includes('hreflang="hi-IN"') && html.includes('rel="canonical"'));
      assert.ok(read('sitemap.xml').includes(`scribekare.com/${prefix}${slug}<`));
    }
  }
});

test('no price and no banned claim', () => {
  const page = read('pages/solutions/pharmacy.html').split('<main')[1].split('</main>')[0];
  assert.ok(!page.includes('₹'));
  for (const f of ['pages/solutions/pharmacy.html', 'i18n/pharmacy.js', 'js/pharmacy-finder.js'])
    assert.ok(!/FSDA[ -](approved|recogni)|mandatory/i.test(read(f)), f);
});

test('the finder never writes HTML from data', () => {
  assert.ok(!/innerHTML|insertAdjacentHTML|document\.write/.test(read('js/pharmacy-finder.js')));
});

test('per-pharmacy pages are noindex', () => {
  const headers = JSON.parse(read('vercel.json')).headers;
  for (const source of ['/pharmacy-list/:username', '/hi/pharmacy-list/:username'])
    assert.ok(headers.find(h => h.source === source).headers.some(x => x.key === 'X-Robots-Tag'));
});