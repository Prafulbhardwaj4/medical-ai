const fs = require('fs'), path = require('path'), vm = require('vm');
const ROOT = path.join(__dirname, '..'), SITE = 'https://www.scribekare.com';
const read = f => fs.readFileSync(path.join(ROOT, f), 'utf8');
const window = {};
vm.runInNewContext(read('js/pricing-catalog.js'), { window });
const prices = new Set(window.PRICING.hospitalTypes.flatMap(t => t.tiers.flatMap(p => [p.year1, p.year2])).map(n => '₹' + n.toLocaleString('en-IN')));
const rewrites = JSON.parse(read('vercel.json')).rewrites.map(r => r.source);
const decode = s => s.replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&quot;/g, '"').replace(/&amp;/g, '&');
const fileFor = p => p === '/' ? 'pages/home.html' : p === '/hi' ? 'pages/hi/home.html'
  : p.startsWith('/pages/') ? p.slice(1) + '.html' : 'pages' + p + '.html';
const urls = [...read('sitemap.xml').matchAll(/<loc>([^<]+)<\/loc>/g)].map(m => m[1]);
const pathOf = u => u.replace(SITE, '') || '/';
const pages = {};
let fails = 0;
const fail = (u, m) => { fails++; console.log(`FAIL ${pathOf(u)}: ${m}`); };

for (const u of urls) {
  const f = fileFor(pathOf(u));
  if (!fs.existsSync(path.join(ROOT, f))) fail(u, 'file missing');
  else pages[u] = read(f);
}
const alts = h => [...h.matchAll(/hreflang="[^"]*" href="([^"]*)"/g)].map(m => m[1]);

for (const [u, html] of Object.entries(pages)) {
  const p = pathOf(u), get = re => decode((html.match(re) || [, ''])[1]);
  const body = html.replace(/<script[\s\S]*?<\/script>/g, '');
  const text = decode(body.replace(/<[^>]+>/g, ' ')).replace(/\s+/g, ' ');
  const h1 = (body.match(/<h1[\s>]/g) || []).length;
  if (h1 !== 1) fail(u, `${h1} H1 tags`);
  const title = get(/<title>([^<]*)<\/title>/), desc = get(/name="description" content="([^"]*)"/);
  if (!title || title.length >= 60) fail(u, `title length ${title.length}`);
  if (!desc || desc.length >= 160) fail(u, `description length ${desc.length}`);
  if (get(/rel="canonical" href="([^"]*)"/) !== u) fail(u, 'canonical mismatch');
  if (/\{\{|>undefined</.test(body)) fail(u, 'unfilled text');
  for (const a of alts(html)) if (!pages[a] || !alts(pages[a]).includes(u)) fail(u, `hreflang not reciprocal: ${a}`);
  for (const m of html.matchAll(/<script type="application\/ld\+json">([\s\S]*?)<\/script>/g)) {
    try {
      for (const n of JSON.parse(m[1])['@graph'] || []) {
        if (n['@type'] === 'FAQPage') for (const q of n.mainEntity)
          if (!text.includes(q.name) || !text.includes(q.acceptedAnswer.text)) fail(u, `FAQ not visible: ${q.name}`);
        for (const o of n.offers || []) if (!prices.has('₹' + o.price.toLocaleString('en-IN'))) fail(u, `offer price ${o.price}`);
      }
    } catch (e) { fail(u, 'bad JSON-LD: ' + e.message); }
  }
  for (const x of text.match(/₹\s?[\d,]*\d/g) || []) if (!prices.has(x)) fail(u, `price not in catalog: ${x}`);
  for (const m of body.matchAll(/(?:href|src)="(\/[^"#?]*)/g)) {
    const t = m[1];
    if (t !== '/login' && !pages[SITE + (t === '/' ? '/' : t)] && !fs.existsSync(path.join(ROOT, t.slice(1) || 'pages/home.html'))) fail(u, `broken link ${t}`);
  }
  if (!p.startsWith('/pages/') && !rewrites.includes(p) && !(p.startsWith('/hi/') && rewrites.includes('/hi/:slug'))) fail(u, 'no rewrite in vercel.json');
  const words = ((body.match(/<main[\s\S]*<\/main>/) || [''])[0].replace(/<[^>]+>/g, ' ').match(/\S+/g) || []).length;
  console.log(`${p}: ${words} words`);
}
console.log(`${urls.length} URLs, ${fails} failures`);
process.exit(fails ? 1 : 0);