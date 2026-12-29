// Assembles pages from the original partials. Phase 2 writes previews only.
const fs = require('fs'), path = require('path');
const ROOT = path.join(__dirname, '..');
const LANGS = require('../i18n/languages');
const part = n => fs.readFileSync(path.join(ROOT, 'partials', n + '.html'), 'utf8');
const SECTIONS = ['top', 'problem', 'features', 'ai-scribe', 'india', 'why', 'patients', 'security', 'plans', 'coming-soon', 'faq', 'contact'];

function assemble(header, footer) {
  let html = '';
  for (let i = 0; i <= SECTIONS.length + 2; i++) {
    html += part('gap-' + i);
    if (i === 0) html += header;
    else if (i <= SECTIONS.length) html += part('section-' + SECTIONS[i - 1]);
    else if (i === SECTIONS.length + 1) html += footer;
  }
  let style = 0, script = 0;
  return html
    .replace(/<style[^>]*>[\s\S]*?<\/style>/g, () => style++ ? '' : '<link rel="stylesheet" href="/css/site.css">')
    .replace(/<script(?![^>]*(?:src=|ld\+json))[^>]*>[\s\S]*?<\/script>/g, () => `<script src="/js/home-${++script}.js"></script>`)
    .replace(/src="\.\.\//g, 'src="/')
    .replace(/href="login\.html"/g, 'href="/login"')
    .replace(/href="(privacy|terms)\.html"/g, 'href="/pages/$1"');
}

function chrome(lang, slug) {
  const t = require('../i18n/' + lang.code).chrome;
  const url = (l, s) => (l.prefix + (s ? '/' + s : '')) || '/';
  const a = (s, label) => `<a href="${url(lang, s)}">${label}</a>`;
  const main = [['features', t.features], ['ai-medical-scribe-india', t.scribe], ['pricing', t.pricing], ['whats-coming', t.coming]].map(x => a(...x)).join('');
  const types = a('clinic-software', t.clinic) + a('nursing-home-software', t.nursing) + a('hospital-management-software', t.hospital);
  const switcher = `<span class="lang">${LANGS.map(l => `<a href="${url(l, slug)}" hreflang="${l.htmlLang}" lang="${l.htmlLang}" data-lang="${l.code}"${l === lang ? ' aria-current="true"' : ''}>${l.label}</a>`).join(' | ')}</span>`;

  const header = part('header')
    .replace('href="#top"', `href="${url(lang, '')}"`)
    .replace(/(<nav class="nav"[^>]*>)[\s\S]*?<\/nav>/, (_, open) => `${open}${main}<details class="dd"><summary>${t.solutions}</summary><div>${types}</div></details>${a('about-contact', t.about)}</nav>`)
    .replace('<div class="hdr-cta">', m => m + switcher)
    .replace(/(<nav class="mnav"[^>]*>)[\s\S]*?<\/nav>/, (_, open) => `${open}${main}${types}${a('about-contact', t.about)}<a href="/login">Login</a>${switcher}<a class="btn btn-primary" href="#contact">${t.demo}</a></nav>`);

  const col = (title, links) => `<nav aria-label="${title}"><h4>${title}</h4><ul>${links.map(x => `<li>${x}</li>`).join('')}</ul></nav>`;
  const columns = col(t.product, [a('features', t.features), a('ai-medical-scribe-india', t.scribe), a('pricing', t.pricing), a('whats-coming', t.coming),
      a('clinic-software', t.clinic), a('nursing-home-software', t.nursing), a('hospital-management-software', t.hospital),
      a('built-for-india', t.india), a('why-scribekare', t.why), a('patient-portal', t.portal), a('security', t.security), a('faq', t.faq)])
    + col(t.company, [a('about-contact', t.about), `<a href="/pages/privacy">${t.privacy}</a>`, `<a href="/pages/terms">${t.terms}</a>`])
    + col(t.languages, LANGS.map(l => `<a href="${url(l, slug)}" lang="${l.htmlLang}" data-lang="${l.code}">${l.label}</a>`));
  // Replace only the link columns; the brand block, contact block and bottom bar stay as they were
  const footer = part('footer').replace(/<nav aria-label="Product">[\s\S]*<\/nav>/, () => columns);
  return { header, footer };
}

const vm = require('vm');
const window = {};
vm.runInNewContext(fs.readFileSync(path.join(ROOT, 'js/pricing-catalog.js'), 'utf8'), { window });
const PR = window.PRICING;

// home.js = your script (home-2.js) with two safety changes so it runs on pages that lack some sections
let js = fs.readFileSync(path.join(ROOT, 'js/home-2.js'), 'utf8');
for (const [from, to] of [
  ['return (r || document).querySelector(s); };', "return (r || document).querySelector(s) || document.createElement('div'); };"],
  ['ROADMAP.forEach(function (r, i) {', "rl.textContent = '';\n        ROADMAP.forEach(function (r, i) {"],
  ['PR.hospitalTypes.forEach(function (h) {', "grid.textContent = '';\n      PR.hospitalTypes.forEach(function (h) {"]
]) { if (!js.includes(from)) throw new Error('home-2.js: not found: ' + from); js = js.replace(from, () => to); }
fs.writeFileSync(path.join(ROOT, 'js/home.js'), js);

const sec = id => part('section-' + id);
const icon = n => `<svg class="ic" aria-hidden="true"><use href="#i-${n}"/></svg>`;
const low = PR.priceText(Math.min(...PR.hospitalTypes.map(h => PR.lowestYear1(h)).filter(n => n != null)));
const qa = sec('faq').match(/<details[\s\S]*?<\/details>/g);
const faq = list => sec('faq').replace(/(<div class="faq reveal">)[\s\S]*<\/details>/, (_, open) => open + list.join('\n'));
const asH1 = html => html.replace(/<h2 (id="h-[^"]+")>([\s\S]*?)<\/h2>/, '<h1 $1>$2</h1>');
const block = (title, inner, alt) => `<section class="section${alt ? ' alt' : ''}"><div class="wrap"><div class="sec-head"><h2>${title}</h2></div>${inner}</div></section>`;

const planCards = (list = PR.hospitalTypes) => list.map(h => {
  const ent = !h.tiers.length;
  return `<article class="plan${ent ? ' plan-ent' : ''}"><div class="plan-top"><span class="plan-ic">${icon(h.icon)}</span><div class="plan-hd"><h3>${h.label}</h3><p class="ptag">${h.tagline}</p></div></div>
<ul class="plan-facts">${h.facts.map(f => `<li>${icon('check')}<span>${f}</span></li>`).join('')}</ul>
<p class="from">${ent ? '<strong>Price on demand</strong>' : `Plans from<strong>${PR.priceText(PR.lowestYear1(h))}<small> a year</small></strong>`}</p>
<a class="btn ${ent ? 'btn-ghost' : 'btn-primary'} btn-block" href="/about-contact#contact">${ent ? 'Tell us your needs' : 'Ask about this plan'}</a></article>`;
}).join('');
const allPrices = (t, list = PR.hospitalTypes) => block(t.allPlans, list.filter(h => h.tiers.length).map(h => `<h3 class="tz-h">${h.label}</h3><div class="tz">${h.tiers.map(p =>
  `<div class="card tz-c"><h4>${h.label} ${p.label}</h4><p><strong>${PR.priceText(p.year1)}</strong> ${t.year1}<br>${PR.priceText(p.year2)} ${t.year2}</p><ul>${p.includes.map(i => `<li>${i.t}${i.soon ? ` (${t.soon})` : ''}</li>`).join('')}</ul></div>`).join('')}</div>`).join('') + `<p class="price-note">${PR.PRICE_NOTE}</p>`, true);

// Roadmap text goes into the HTML; home.js replaces it with the interactive list
const road = { window: {}, document: { documentElement: { className: '' } } };
vm.runInNewContext(fs.readFileSync(path.join(ROOT, 'js/home-1.js'), 'utf8'), road);
const roadmap = () => road.ROADMAP.map(r => `<div><h3>${r.title}</h3><p>${r.desc}</p><p>${r.status}</p></div>`).join('');

const BODIES = {
  '': t => sec('top') + sec('problem')
    + block(t.teaserTitle, `<div class="tz">${t.teasers.map(([href, h, p]) => `<a class="card tz-c" href="${href}"><h3>${h}</h3><p>${p.replace('{{from}}', low)}</p></a>`).join('')}</div>`, true)
    + faq(qa.slice(0, 4)) + sec('contact'),
  features: () => asH1(sec('features')),
  'ai-medical-scribe-india': () => asH1(sec('ai-scribe')),
  'built-for-india': () => asH1(sec('india')),
  'why-scribekare': () => asH1(sec('why')),
  'patient-portal': () => asH1(sec('patients')),
  security: () => asH1(sec('security')),
  'whats-coming': () => asH1(sec('coming-soon')).replace(/(id="rmList"[^>]*>)/, m => m + roadmap()),
  pricing: t => asH1(sec('plans')).replace('id="plansGrid" aria-live="polite">', m => m + planCards())
    + allPrices(t) + faq(qa.filter(q => /<summary>[^<]*(cost|plan|trial)/i.test(q)))
};

// Type pages, About and FAQ (type and About copy is reused from i18n/old-en.js)
const old = require('../i18n/old-en').pages;
const fill = x => x.replace(/\{\{from(?::(\w+))?\}\}/g, (_, k) => k ? PR.priceText(PR.lowestYear1(PR.hospitalTypes.find(h => h.key === k))) : low)
  .replace(/href="\/pharmacy-and-lab-software"/g, 'href="/features"');
const intro = p => `<section class="section"><div class="wrap prose"><div class="sec-head"><h1>${p.h1}</h1></div><p><strong>${fill(p.lead)}</strong></p>${fill(p.body.replace(/<h2>[^<]*<\/h2>\{\{plans:\w+\}\}/, ''))}</div></section>`;
const ownFaq = p => faq(p.faq.map(([q, a]) => `<details><summary>${q}</summary><div class="ans">${fill(a)}</div></details>`));
for (const [slug, key] of [['clinic-software', 'clinic'], ['nursing-home-software', 'nursing_home'], ['hospital-management-software', 'hospital']]) {
  const list = PR.hospitalTypes.filter(h => h.key === key);
  BODIES[slug] = t => intro(old[slug]) + `<section class="section"><div class="wrap"><div class="plans one">${planCards(list)}</div></div></section>` + allPrices(t, list) + ownFaq(old[slug]);
}
BODIES['about-contact'] = () => intro(old['about-contact']) + sec('contact');
BODIES.faq = () => asH1(faq(qa.filter(q => !q.includes('<summary>How do we start?</summary>'))));

const c0 = LANGS[0], t = require('../i18n/en');
for (const s of ['clinic-software', 'nursing-home-software', 'hospital-management-software', 'about-contact']) t.pages[s] = [old[s].title, fill(old[s].desc)];
const MOVED = { plans: '/pricing', features: '/features', 'ai-scribe': '/ai-medical-scribe-india', 'coming-soon': '/whats-coming', why: '/why-scribekare', patients: '/patient-portal' };
for (const [slug, body] of Object.entries(BODIES)) {
  const c = chrome(c0, slug), [title, desc] = t.pages[slug].map(s => s.replace('{{from}}', low));
  const url = 'https://www.scribekare.com/' + slug, main = body(t);
  let html = (part('gap-0') + c.header + part('gap-1') + main + part('gap-13') + c.footer + part('gap-14'))
    .replace(/<style[^>]*>[\s\S]*?<\/style>/g, (() => { let n = 0; return () => n++ ? '' : '<link rel="stylesheet" href="/css/site.css"><link rel="stylesheet" href="/css/chrome.css">'; })())
    .replace(/<script type="application\/ld\+json">[\s\S]*?<\/script>/, '')
    .replace(/<script(?![^>]*src=)[^>]*>[\s\S]*?<\/script>/g, (() => { let n = 0; return () => `<script src="/js/${++n === 1 ? 'home-1' : 'home'}.js"></script>`; })())
    .replace(/src="\.\.\//g, 'src="/').replace(/href="login\.html"/g, 'href="/login"').replace(/href="(privacy|terms)\.html"/g, 'href="/pages/$1"')
    .replace(/<title>[\s\S]*?<\/title>/, `<title>${title}</title>`)
    .replace(/(name="description"\s+content=|property="og:description"\s+content=|name="twitter:description"\s+content=)"[^"]*"/g, (_, a) => `${a}"${desc}"`)
    .replace(/(property="og:title" content=|name="twitter:title" content=)"[^"]*"/g, (_, a) => `${a}"${title}"`)
    .replace(/(rel="canonical" href=|property="og:url" content=)"[^"]*"/g, (_, a) => `${a}"${url}"`)
    .replace(/href="#(plans|features|ai-scribe|coming-soon|why|patients)"/g, (_, id) => `href="${MOVED[id]}"`)
    .replace('</head>', '<script src="/js/lang.js" defer></script>\n</head>');
  if (!main.includes('id="contact"')) html = html.replace(/href="#contact"/g, 'href="/about-contact#contact"');
  fs.writeFileSync(path.join(ROOT, 'pages', (slug || 'home') + '.html'), html);
}
console.log('Built ' + Object.keys(BODIES).length + ' pages');

// Privacy and Terms: original document, shared header and footer, full text in the HTML
vm.runInNewContext(fs.readFileSync(path.join(ROOT, 'js/legal-content.js'), 'utf8'), { window });
function legalText(doc) {
  const e = v => String(v).replace(/&/g, '&amp;').replace(/</g, '&lt;');
  const block = b => typeof b === 'string' ? `<p>${e(b)}</p>` : b.h ? `<h4>${e(b.h)}</h4>` : b.ul || b.ol ? `<ul>${(b.ul || b.ol).map(x => `<li>${e(x.t || x)}</li>`).join('')}</ul>`
    : b.note ? `<p>${e(b.note)}</p>` : b.table ? `<table>${[].concat(b.table.head ? [b.table.head] : [], b.table.rows || b.table).map(r => `<tr>${r.map(c => `<td>${e(c)}</td>`).join('')}</tr>`).join('')}</table>`
    : b.contact ? '<p>support@scribekare.com</p>' : '';
  return Object.values(window.LEGAL_DOCS[doc]).map(a => `<h2>${e(a.lead || '')}</h2>` + a.sections.map(s => `<h3>${e(s.title)}</h3>${s.blocks.map(block).join('')}`).join('')).join('')
    .replace(/\{\{company\}\}/g, 'ScribeKare Technologies Private Limited').replace(/\{\{brand\}\}/g, 'ScribeKare');
}
const sprite = part('gap-0').match(/<svg[\s\S]*<\/svg>/) || part('gap-1').match(/<svg[\s\S]*<\/svg>/);
for (const d of ['privacy', 'terms']) {
  const c = chrome(c0, d);
  const html = fs.readFileSync(path.join(ROOT, 'original', d + '.html'), 'utf8')
    .replace(/<!--seo:body-->[\s\S]*?<!--\/seo:body-->/, '')
    .replace(/<header class="lg-hdr"[\s\S]*?<\/header>/, () => (sprite ? sprite[0] : '') + c.header.replace(/href="#contact"/g, 'href="/about-contact#contact"'))
    .replace(/<footer class="lg-ftr"[\s\S]*?<\/footer>/, () => c.footer)
    .replace(/document\.getElementById\("lgYear"\)[^;]*;/, '')
    .replace(/<main[^>]*>/, m => `${m}<noscript><div class="lg-wrap">${legalText(d)}</div></noscript>`)
    .replace(/<link rel="stylesheet" href="\.\.\/css\/legal\.css"[^>]*>/, m => '<link rel="stylesheet" href="/css/site.css">' + m + '<link rel="stylesheet" href="/css/chrome.css">')
    .replace(/(src|href)="\.\.\//g, '$1="/').replace(/href="login\.html"/g, 'href="/login"').replace(/href="home\.html/g, 'href="/').replace(/href="(privacy|terms)\.html"/g, 'href="/pages/$1"')
    .replace('</body>', '<script src="/js/home.js"></script><script src="/js/lang.js"></script>\n</body>');
  fs.writeFileSync(path.join(ROOT, 'pages', d + '.html'), html);
}
console.log('Updated Privacy and Terms');

// Hindi: translate the finished English pages; markup, design and scripts stay identical
const hi = require('../i18n/hi'), SITE = 'https://www.scribekare.com';
// Plan feature lines are reused from the earlier Hindi file
Object.assign(hi.s, require('../i18n/old-hi').include);
const KEEP = ['&times;', 'Scribe', 'Kare', 'ScribeKare', 'English', 'support@scribekare.com'];
const oldHi = require('../i18n/old-hi').pages;
for (const s of ['clinic-software', 'nursing-home-software', 'hospital-management-software', 'about-contact']) hi.pages[s] = [oldHi[s].title, fill(oldHi[s].desc)];
const done = Object.keys(hi.pages), missing = new Set();
const tr = v => {
  const k = v.replace(/&amp;/g, '&').replace(/&#39;|&rsquo;/g, "'").replace(/&middot;/g, '·').replace(/&mdash;/g, '—').replace(/&copy;/g, '©').replace(/\s+/g, ' ').trim();
  if (!/[A-Za-z]{2}/.test(k) || KEEP.includes(k)) return v;
  // Prices become {0}, {1}... so translation files never contain a price
  const prices = [], key = k.replace(/₹[\d,]*\d/g, m => `{${prices.push(m) - 1}}`);
  if (!(key in hi.s)) { missing.add(key); return v; }
  return v.match(/^\s*/)[0] + hi.s[key].replace(/\{(\d)\}/g, (_, i) => prices[i]).replace(/&/g, '&amp;') + v.match(/\s*$/)[0];
};
fs.mkdirSync(path.join(ROOT, 'pages/hi'), { recursive: true });
let hiJs = fs.readFileSync(path.join(ROOT, 'js/home.js'), 'utf8');
for (const [en, v] of Object.entries(hi.js)) hiJs = hiJs.split("'" + en.replace(/'/g, "\\'") + "'").join(JSON.stringify(v));
fs.writeFileSync(path.join(ROOT, 'js/home.hi.js'), hiJs);
for (const slug of done) {
  const file = (slug || 'home') + '.html', enFile = path.join(ROOT, 'pages', file), en = SITE + '/' + slug, url = SITE + '/hi' + (slug ? '/' + slug : '');
  const alternates = `<link rel="alternate" hreflang="en-IN" href="${en}"><link rel="alternate" hreflang="hi-IN" href="${url}"><link rel="alternate" hreflang="x-default" href="${en}">`;
  const source = fs.readFileSync(enFile, 'utf8');
  // Type pages and About: put the ready Hindi copy in place of the English copy
  const o = oldHi[slug] && /clinic|nursing|hospital-management|about/.test(slug) ? oldHi[slug] : null;
  const prep = o ? source.replace(/<section class="section"><div class="wrap prose">[\s\S]*?<\/section>/, '<!--HI-INTRO-->').replace(/<details>[\s\S]*<\/details>/, '<!--HI-FAQ-->') : source;
  let out = prep.split(/(<(?:script|style|svg|title)\b[\s\S]*?<\/(?:script|style|svg|title)>|<!--[\s\S]*?-->|<[^>]+>)/)
    .map((x, i) => !x ? '' : i % 2 === 0 ? tr(x) : x.replace(/(aria-label|placeholder|alt)="([^"]*)"/g, (_, a, v) => `${a}="${tr(v)}"`))
    .join('');
  if (o) out = out.replace('<!--HI-INTRO-->', () => intro(o).replace(/href="\/hi\/pharmacy-and-lab-software"/g, 'href="/hi/features"'))
    .replace('<!--HI-FAQ-->', () => o.faq.map(([q, a]) => `<details><summary>${q}</summary><div class="ans">${fill(a)}</div></details>`).join(''));
  const [title, desc] = hi.pages[slug];
  out = out.replace(/<html lang="[^"]*"/, '<html lang="hi"')
    .replace(/<title>[\s\S]*?<\/title>/, `<title>${title}</title>`)
    .replace(/(name="description"\s+content=|property="og:description"\s+content=|name="twitter:description"\s+content=)"[^"]*"/g, (_, a) => `${a}"${desc}"`)
    .replace(/(property="og:title" content=|name="twitter:title" content=)"[^"]*"/g, (_, a) => `${a}"${title}"`)
    .replace(/(rel="canonical" href=|property="og:url" content=)"[^"]*"/g, (_, a) => `${a}"${url}"`)
    .replace(/content="en_IN"/g, 'content="hi_IN"')
    .replace(/ aria-current="true"/g, '').replace(/data-lang="hi"/g, 'data-lang="hi" aria-current="true"')
    .replace(/href="\/([a-z-]+)"(?![^>]*data-lang)/g, (m, s) => done.includes(s) ? `href="/hi/${s}"` : m)
    .replace(/href="\/"(?![^>]*data-lang)/g, done.includes('') ? 'href="/hi"' : 'href="/"')
    .replace('src="/js/home.js"', 'src="/js/home.hi.js"')
    .replace('</body>', '<script src="/js/hi-dom.js"></script>\n</body>')
    .replace('</head>', alternates + '<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Noto+Sans+Devanagari:wght@400;600;700;800&display=swap"><style>body{font-family:Inter,"Noto Sans Devanagari",system-ui,sans-serif}h1,h2{letter-spacing:0!important;line-height:1.3!important}</style>\n</head>');
  fs.writeFileSync(path.join(ROOT, 'pages/hi', file), out);
  fs.writeFileSync(enFile, source.replace('</head>', alternates + '\n</head>'));
}
// Privacy and Terms: Hindi header, footer and note; the legal text stays in English
const legalHi = { privacy: ['Privacy Policy | ScribeKare', 'ScribeKare जानकारी कैसे सँभालता है।'], terms: ['Terms of Service | ScribeKare', 'ScribeKare इस्तेमाल करने की शर्तें।'] };
const words = h => h.split(/(<(?:script|style|svg)\b[\s\S]*?<\/(?:script|style|svg)>|<!--[\s\S]*?-->|<[^>]+>)/)
  .map((x, i) => !x ? '' : i % 2 === 0 ? tr(x) : x.replace(/(aria-label)="([^"]*)"/g, (_, a, v) => `${a}="${tr(v)}"`)).join('');
for (const [d, [title, desc]] of Object.entries(legalHi)) {
  const enFile = path.join(ROOT, 'pages', d + '.html'), source = fs.readFileSync(enFile, 'utf8');
  const en = SITE + '/pages/' + d, url = SITE + '/hi/' + d;
  const alternates = `<link rel="alternate" hreflang="en-IN" href="${en}"><link rel="alternate" hreflang="hi-IN" href="${url}"><link rel="alternate" hreflang="x-default" href="${en}">`;
  const out = source.replace(/<header class="hdr"[\s\S]*?<\/header>/, words).replace(/<footer class="ftr">[\s\S]*?<\/footer>/, words)
    .replace(/<html lang="[^"]*"/, '<html lang="hi"')
    .replace(/<title>[\s\S]*?<\/title>/, `<title>${title}</title>`)
    .replace(/(name="description"\s+content=)"[^"]*"/, (_, a) => `${a}"${desc}"`)
    .replace(/(rel="canonical" href=)"[^"]*"/, (_, a) => `${a}"${url}"`)
    .replace(/ aria-current="true"/g, '').replace(/data-lang="hi"/g, 'data-lang="hi" aria-current="true"')
    .replace(/href="\/([a-z-]+)"(?![^>]*data-lang)/g, (m, s) => done.includes(s) ? `href="/hi/${s}"` : m)
    .replace(/href="\/"(?![^>]*data-lang)/g, 'href="/hi"')
    .replace(/href="\/pages\/(privacy|terms)"(?![^>]*data-lang)/g, 'href="/hi/$1"')
    .replace(/<main[^>]*>/, m => `${m}<p class="lg-wrap" lang="hi">ध्यान दें: यह कानूनी दस्तावेज़ अंग्रेज़ी में है। सवाल हो तो support@scribekare.com पर लिखें।</p>`)
    .replace('</head>', alternates + '</head>');
  fs.writeFileSync(path.join(ROOT, 'pages/hi', d + '.html'), out);
  fs.writeFileSync(enFile, source.replace('</head>', alternates + '</head>'));
}
// Hindi pages link to the Hindi Privacy and Terms
for (const slug of done) {
  const f = path.join(ROOT, 'pages/hi', (slug || 'home') + '.html');
  fs.writeFileSync(f, fs.readFileSync(f, 'utf8').replace(/href="\/pages\/(privacy|terms)"/g, 'href="/hi/$1"'));
}
if (missing.size) { console.log('Untranslated:', [...missing]); process.exit(1); }
// Translates text that the scripts add after the page loads (previews, pop-ups)
fs.writeFileSync(path.join(ROOT, 'js/hi-dom.js'), `(function () {
  var S = ${JSON.stringify(hi.s)};
  function one(n) {
    var k = n.nodeValue.replace(/\\s+/g, ' ').trim();
    var p = [], key = k.replace(/₹[\\d,]*\\d/g, function (m) { return '{' + (p.push(m) - 1) + '}'; });
    if (!Object.prototype.hasOwnProperty.call(S, key)) return;
    var v = S[key].replace(/\\{(\\d)\\}/g, function (_, i) { return p[i]; });
    if (v !== k) n.nodeValue = n.nodeValue.replace(n.nodeValue.trim(), function () { return v; });
  }
  function all(root) {
    if (root.nodeType === 3) return one(root);
    var w = document.createTreeWalker(root, 4), n;
    while ((n = w.nextNode())) one(n);
  }
  all(document.body);
  new MutationObserver(function (list) {
    list.forEach(function (m) { if (m.type === 'characterData') one(m.target); else m.addedNodes.forEach(all); });
  }).observe(document.body, { childList: true, subtree: true, characterData: true });
})();
`);
console.log('Built ' + done.length + ' Hindi pages');

// SEO: breadcrumb, JSON-LD built from the visible page, sitemap.xml and llms.txt
const text = h => h.replace(/<svg[\s\S]*?<\/svg>|<[^>]+>/g, ' ').replace(/&amp;/g, '&').replace(/&#39;/g, "'").replace(/\s+/g, ' ').trim();
const OFFERS = { pricing: null, 'clinic-software': 'clinic', 'nursing-home-software': 'nursing_home', 'hospital-management-software': 'hospital' };
const urls = [], llms = [];
for (const prefix of ['', 'hi/']) for (const slug of done) {
  const f = path.join(ROOT, 'pages', prefix, (slug || 'home') + '.html');
  let html = fs.readFileSync(f, 'utf8');
  const url = SITE + (prefix ? '/hi' : '') + (slug ? '/' + slug : prefix ? '' : '/');
  const h1 = text(html.match(/<h1[^>]*>([\s\S]*?)<\/h1>/)[1]), graph = [];
  if (!slug) graph.push({ '@type': 'Organization', name: 'ScribeKare', legalName: 'ScribeKare Technologies Private Limited', url: SITE + '/', email: 'support@scribekare.com', logo: SITE + '/img/Logo.png' },
    { '@type': 'WebSite', name: 'ScribeKare', url: SITE + '/' });
  else {
    const home = prefix ? 'होम' : 'Home', root = SITE + (prefix ? '/hi' : '/');
    graph.push({ '@type': 'BreadcrumbList', itemListElement: [[home, root], [h1, url]].map(([name, item], i) => ({ '@type': 'ListItem', position: i + 1, name, item })) });
    html = html.replace(/<main[^>]*>/, m => `${m}<nav class="wrap crumbs" aria-label="Breadcrumb"><a href="${prefix ? '/hi' : '/'}">${home}</a> / ${h1}</nav>`);
  }
  const faqs = [...html.matchAll(/<details>\s*<summary>([\s\S]*?)<\/summary>([\s\S]*?)<\/details>/g)];
  if (faqs.length) graph.push({ '@type': 'FAQPage', mainEntity: faqs.map(m => ({ '@type': 'Question', name: text(m[1]), acceptedAnswer: { '@type': 'Answer', text: text(m[2]) } })) });
  if (slug in OFFERS) graph.push({ '@type': 'SoftwareApplication', name: 'ScribeKare', applicationCategory: 'BusinessApplication', operatingSystem: 'Web', url,
    offers: PR.hospitalTypes.filter(h => !OFFERS[slug] || h.key === OFFERS[slug]).flatMap(h => h.tiers.map(p => ({ '@type': 'Offer', name: `${h.label} ${p.label}`, price: p.year1, priceCurrency: 'INR' }))) });
  html = html.replace('</head>', () => `<script type="application/ld+json">${JSON.stringify({ '@context': 'https://schema.org', '@graph': graph }).replace(/</g, '\\u003c')}</script>\n</head>`);
  fs.writeFileSync(f, html);
  urls.push(url);
  if (!prefix) llms.push(`- [${text(html.match(/<title>([\s\S]*?)<\/title>/)[1])}](${url})`);
}
for (const d of ['privacy', 'terms']) urls.push(`${SITE}/pages/${d}`, `${SITE}/hi/${d}`);
const today = new Date().toISOString().slice(0, 10);
fs.writeFileSync(path.join(ROOT, 'sitemap.xml'), `<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n${urls.map(u => `<url><loc>${u}</loc><lastmod>${today}</lastmod></url>`).join('\n')}\n</urlset>\n`);
fs.writeFileSync(path.join(ROOT, 'llms.txt'), `# ScribeKare\n\n> Clinic, nursing home and hospital software with an AI scribe, for India. From ${low} a year plus GST.\n\n${llms.join('\n')}\n`);
// Privacy and Terms: share tags, locale and breadcrumb data
for (const prefix of ['', 'hi/']) for (const d of ['privacy', 'terms']) {
  const f = path.join(ROOT, 'pages', prefix, d + '.html');
  let html = fs.readFileSync(f, 'utf8').replace(/<meta (property="og:|name="twitter:)[^>]*>\n?/g, '').replace(/<script type="application\/ld\+json">[\s\S]*?<\/script>\n?/g, '');
  const url = SITE + (prefix ? '/hi/' : '/pages/') + d, title = html.match(/<title>([\s\S]*?)<\/title>/)[1], desc = html.match(/name="description"\s+content="([^"]*)"/)[1];
  const tags = [['og:type', 'website'], ['og:site_name', 'ScribeKare'], ['og:title', title], ['og:description', desc], ['og:url', url], ['og:image', SITE + '/img/og-card.png'], ['og:locale', prefix ? 'hi_IN' : 'en_IN']]
    .map(([k, v]) => `<meta property="${k}" content="${v}">`).join('') + '<meta name="twitter:card" content="summary_large_image">';
  const crumbs = [[prefix ? 'होम' : 'Home', SITE + (prefix ? '/hi' : '/')], [d === 'privacy' ? 'Privacy Policy' : 'Terms of Service', url]];
  const ld = { '@context': 'https://schema.org', '@graph': [{ '@type': 'BreadcrumbList', itemListElement: crumbs.map(([name, item], i) => ({ '@type': 'ListItem', position: i + 1, name, item })) }] };
  fs.writeFileSync(f, html.replace('</head>', () => `${tags}<script type="application/ld+json">${JSON.stringify(ld)}</script>\n</head>`));
}
console.log(`SEO done: ${urls.length} URLs`);