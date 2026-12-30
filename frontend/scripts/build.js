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
  const url = (l, s) => s === 'privacy' || s === 'terms' ? (l.prefix || '/pages') + '/' + s : (l.prefix + (s ? '/' + s : '')) || '/';
  const a = (s, label, cls) => `<a href="${url(lang, s)}"${cls ? ` class="${cls}"` : ''}${s === slug ? ' aria-current="page"' : ''}>${label}</a>`;
  const TYPES = [['clinic-software', t.clinic], ['nursing-home-software', t.nursing], ['hospital-management-software', t.hospital]];
  const START = [['', t.home], ['features', t.features], ['ai-medical-scribe-india', t.scribe]];
  const END = [['pricing', t.pricing], ['whats-coming', t.coming], ['about-contact', t.about]];
  const links = (list, cls) => list.map(x => a(x[0], x[1], cls)).join('');
  const langs = LANGS.map(l => `<a href="${url(l, slug)}" hreflang="${l.htmlLang}" lang="${l.htmlLang}" data-lang="${l.code}"${l === lang ? ' aria-current="true"' : ''}>${l.label}</a>`).join('');
  const fill = (html, v) => html.replace(/\{\{(\w+)\}\}/g, (_, k) => v[k]);

  const header = fill(part('header'), {
    home: url(lang, ''), curLang: lang.label, langs,
    nav1: links(START, 'sk-link'), nav2: links(END, 'sk-link'), types: links(TYPES),
    solOn: TYPES.some(x => x[0] === slug) ? ' on' : '',
    mobile: links(START) + `<h4>${t.solutions}</h4>` + links(TYPES) + links(END)
  });

  const col = (title, list) => `<nav aria-label="${title}"><h4>${title}</h4><ul>${list.map(x => `<li>${x}</li>`).join('')}</ul></nav>`;
  const columns = col(t.product, [a('features', t.features), a('ai-medical-scribe-india', t.scribe), a('pricing', t.pricing), a('whats-coming', t.coming), a('patient-portal', t.portal), a('security', t.security)])
    + col(t.solutions, [...TYPES.map(x => a(...x)), a('built-for-india', t.india), a('why-scribekare', t.why)])
    + col(t.company, [a('about-contact', t.about), a('faq', t.faq), `<a href="#contact">${t.demo}</a>`, `<a href="/login">${t.login}</a>`, `<a href="/pages/privacy">${t.privacy}</a>`, `<a href="/pages/terms">${t.terms}</a>`])
    + col(t.languages, LANGS.map(l => `<a href="${url(l, slug)}" lang="${l.htmlLang}" data-lang="${l.code}">${l.label}</a>`));
  return { header, footer: fill(part('footer'), { columns }) };
}

// Fonts (display=swap; the CSS falls back to system fonts)
const FONTS = '<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin><link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=Fraunces:ital,opsz,wght@0,9..144,600;1,9..144,500&family=Noto+Serif+Devanagari:wght@600;700&display=swap">';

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
// FAQ answers take their prices from the catalog: {{y1:clinic}}, {{y2:clinic}}
const qa = sec('faq').replace(/\{\{y([12]):(\w+)\}\}/g, (_, y, key) => PR.priceText(PR.hospitalTypes.find(h => h.key === key).tiers[0]['year' + y]))
  .match(/<details[\s\S]*?<\/details>/g);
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
// Pricing page: a tab per hospital type, with plan cards and a comparison table
const tierList = PR.hospitalTypes.flatMap(h => h.tiers.map(p => ({ h, p })));
function featuresOf(h, p) {
  return p.includes.flatMap(i => {
    const m = /^Everything in (.+)$/.exec(i.t);
    if (!m) return [i];
    const x = tierList.find(e => e.h === h && e.p.label === m[1]) || tierList.find(e => e.h.label + ' ' + e.p.label === m[1]);
    return x ? featuresOf(x.h, x.p) : [i];
  });
}
const price = p => `<span class="sk-y1"><strong>${PR.priceText(p.year1)}</strong> <span>first year</span></span><span class="sk-y2"><strong>${PR.priceText(p.year2)}</strong> <span>second year</span></span>`;
function priceTabs(t) {
  const types = PR.hospitalTypes.filter(h => h.tiers.length);
  const panel = (h, n) => {
    const sets = h.tiers.map(p => new Map(featuresOf(h, p).map(i => [i.t, i])));
    const rows = [...new Map(sets.flatMap(s => [...s])).values()];
    const stack = p => /^Everything in /.test(p.includes[0].t) ? `<p class="sk-stack">${icon('layers')}<span>${p.includes[0].t}</span></p>` : '';
    return `<div role="tabpanel" id="pp-${n}" aria-labelledby="pt-${n}" class="sk-panel-p"><h3 class="tz-h">${h.label}</h3>
<div class="tz">${h.tiers.map(p => `<article class="card sk-tier"><h4>${h.label} ${p.label}</h4><p class="sk-muted">${p.note}</p><p>${price(p)}</p>${stack(p)}<a class="btn btn-ghost btn-block" href="/about-contact#contact">Ask about this plan</a></article>`).join('')}</div>
<div class="sk-table" tabindex="0" role="region" aria-label="Compare the plans"><table><thead><tr><th scope="col">Feature</th>${h.tiers.map(p => `<th scope="col">${p.label}</th>`).join('')}</tr></thead>
<tbody>${rows.map(i => `<tr><th scope="row">${i.t}${i.soon ? ` <small class="sk-soon">${t.soon}</small>` : ''}</th>${sets.map(s => s.has(i.t) ? '<td class="y"><span aria-hidden="true">✓</span><span class="sk-sr">Included</span></td>' : '<td><span aria-hidden="true">—</span><span class="sk-sr">Not included</span></td>').join('')}</tr>`).join('')}</tbody></table></div></div>`;
  };
  return `<section class="section alt" id="all-plans"><div class="wrap"><div class="sec-head"><h2>${t.allPlans}</h2></div>
<div data-tabs><div class="sk-steps" role="tablist" aria-label="Pick your hospital type">${types.map((h, n) => `<button type="button" role="tab" id="pt-${n}" aria-controls="pp-${n}" aria-selected="${!n}"${n ? ' tabindex="-1"' : ''}>${icon(h.icon)}<span>${h.label}</span></button>`).join('')}</div>
<div class="sk-years" role="group" aria-label="Price year"><button type="button" aria-pressed="true" data-year="1">Year 1</button><button type="button" aria-pressed="false" data-year="2">Year 2</button></div>
${types.map(panel).join('')}</div><p class="price-note">${PR.PRICE_NOTE}</p></div></section>`;
}

const band = () => `<section class="section"><div class="wrap"><div class="sk-band reveal"><h2>Book a demo</h2><p>Tell us about your hospital</p><a class="btn btn-lg" href="/about-contact#contact">Book a demo</a></div></div></section>`;

// AI scribe page: the two modes side by side, then credits. Wording comes from the plan features.
function scribeModes() {
  const inc = key => tierList.find(e => e.p.key === key).p.includes.map(i => i.t);
  const d = inc('clinic_dictation'), c = inc('clinic_consultation');
  const mode = (name, ic, first, lines) => `<article class="card sk-mode reveal">${icon(ic)}<h3>${name}</h3>
<ol class="sk-flow"><li>${first}</li><li>AI drafts</li><li>Doctor confirms</li></ol><ul>${lines.map(x => `<li>${x}</li>`).join('')}</ul></article>`;
  return `<section class="section alt"><div class="wrap"><div class="sec-head reveal"><h2>Dictation or Consultation?</h2></div>
<div class="sk-aud">${mode('Dictation', 'mic', 'Doctor dictates', d.slice(1, 3))}${mode('Consultation', 'message', 'Doctor and patient talk', c.slice(1, 3))}</div></div></section>
<section class="section"><div class="wrap"><div class="sec-head reveal"><h2>How scribe credits work</h2></div>
<ul class="sk-safe reveal">${['Monthly credit pool shown on the dashboard', 'Extra credits can be added'].map(x => `<li>${icon('check')}<span>${x}</span></li>`).join('')}</ul></div></section>`;
}

// Extra sections for the shorter pages. All example rows are labelled as sample data.
const head = title => `<div class="sec-head reveal"><h2>${title}</h2></div>`;
const rows = list => `<ul class="sk-rows">${list.map(([a, b, bad]) => `<li${bad ? ' class="bad"' : ''}><span>${a}</span><b>${b}</b></li>`).join('')}</ul>`;
const mock = (title, inner) => `<div class="card sk-mock"><div class="sk-mock-h"><h3>${title}</h3><span>Sample data</span></div>${inner}</div>`;
function demoTabs(id, title, label, list) {
  return `<section class="section alt"><div class="wrap">${head(title)}<div data-tabs>
<div class="sk-steps" role="tablist" aria-label="${label}">${list.map(([ic, name], n) => `<button type="button" role="tab" id="${id}t${n}" aria-controls="${id}p${n}" aria-selected="${!n}"${n ? ' tabindex="-1"' : ''}>${icon(ic)}<span>${name}</span></button>`).join('')}</div>
${list.map(([, name, body], n) => `<div role="tabpanel" id="${id}p${n}" aria-labelledby="${id}t${n}" class="sk-screen">${mock(name, body)}</div>`).join('')}</div></div></section>`;
}
const registers = () => demoTabs('in', 'See it on screen', 'Pick a screen', [
  ['doc', 'Schedule H1 and X registers', rows([['Sample medicine A · Sample patient', 'H1'], ['Sample medicine B · Sample patient', 'X']]) + '<p>Recorded as you dispense.</p>'],
  ['alert', 'Batch and expiry safety', rows([['Sample medicine · Batch 1', 'In stock'], ['Sample medicine · Batch 2', 'Expired, sale blocked', true]])],
  ['qr', 'QR-verified report', `<div class="sk-qr">${icon('qr')}</div>` + rows([['Sample lab report', 'Verified']]) + '<p>The QR code opens a public verify page.</p>']
]);
const patientScreens = () => demoTabs('pt', 'What your patient sees', 'Pick a screen', [
  ['calendar', 'Visits', rows([['Dr. Sharma · General Medicine', 'Tomorrow'], ['Dr. Sharma · General Medicine', 'Completed']])],
  ['doc', 'Prescriptions', rows([['Sample prescription', 'QR verified']])],
  ['rupee', 'Bills', rows([['Sample consultation bill', 'Paid']])],
  ['clip', 'Reports', rows([['Sample lab report', 'Ready']])]
]);
const securityScene = () => `<section class="section"><div class="wrap">${head('What that looks like')}<div class="sk-two">
${mock('Separate records', `<div class="sk-wall">${icon('building')}<b>Sample Hospital A</b>${icon('lock')}<b>Sample Hospital B</b>${icon('building')}</div>`)}
${mock('Audit trail', rows([['Receptionist', 'Registered a patient'], ['Doctor', 'Confirmed a prescription'], ['Pharmacy', 'Dispensed medicines']]))}</div></div></section>`;
const oneRecord = () => `<section class="section"><div class="wrap">${head('One record, from front desk to patient')}
<ol class="sk-chain reveal">${[['users', 'OPD'], ['doc', 'Pharmacy'], ['pulse', 'Lab'], ['rupee', 'Billing'], ['heart', 'Patient portal']].map(([ic, n]) => `<li>${icon(ic)}<span>${n}</span></li>`).join('')}</ol></div></section>`;

// Roadmap text goes into the HTML; home.js replaces it with the interactive list
const road = { window: {}, document: { documentElement: { className: '' } } };
vm.runInNewContext(fs.readFileSync(path.join(ROOT, 'js/home-1.js'), 'utf8'), road);
const roadmap = () => road.ROADMAP.map(r => `<div><h3>${r.title}</h3><p>${r.desc}</p><p>${r.status}</p></div>`).join('');
// Who each roadmap item matters to; the buttons filter the list by position in ROADMAP
const ROLES = [['All'], ['Patients', 'radiology', 'pay', 'voice', 'abha', 'mobile', 'kiosk'], ['Doctors', 'radiology', 'abha', 'mobile'], ['Front desk', 'voice', 'mobile', 'kiosk'], ['Hospital admin', 'plans', 'govt', 'mobile']];
const roleFilter = () => `<div class="sk-filter" data-filter role="group" aria-label="Show features for">${ROLES.map(([name, ...ids], n) =>
  `<button type="button" aria-pressed="${!n}" data-items="${(n ? ids : road.ROADMAP.map(r => r.id)).map(id => road.ROADMAP.findIndex(r => r.id === id)).join(' ')}">${name}</button>`).join('')}</div>`;

// Home only: the parts of section-top after <!--home-more-->, filled from the catalog and the features partial
const homeTop = () => sec('top')
  .replace('{{audience}}', () => ['clinic-software', 'nursing-home-software', 'hospital-management-software'].map((slug, i) => {
    const h = PR.hospitalTypes.find(x => x.key === ['clinic', 'nursing_home', 'hospital'][i]);
    return `<a class="card sk-aud-c reveal" href="/${slug}">${icon(h.icon)}<h3>${h.label}</h3><p>${h.tagline}</p><ul>${h.facts.map(f => `<li>${f}</li>`).join('')}</ul></a>`;
  }).join(''))
  .replace('{{roles}}', () => sec('features'))
  .replace('{{from3}}', () => PR.hospitalTypes.filter(h => h.tiers.length).map(h => `<a class="card" href="/pricing"><span>${h.label} from</span><strong>${PR.priceText(PR.lowestYear1(h))}</strong></a>`).join(''))
  .split('<!--home-more-->');
const homeEnd = () => `<section class="section alt" aria-labelledby="h-price"><div class="wrap sk-price reveal"><h2 id="h-price">From ${low} a year</h2><p>${PR.PRICE_NOTE}</p><a class="btn btn-primary btn-lg" href="#plans">See plans</a></div></section>
<section class="section" aria-labelledby="h-safe"><div class="wrap"><div class="sec-head reveal"><h2 id="h-safe">Patient data deserves care</h2></div><ul class="sk-safe reveal">${[...sec('security').matchAll(/<h3>([\s\S]*?)<\/h3>/g)].map(m => `<li>${icon('shield')}<a href="/security">${m[1]}</a></li>`).join('')}</ul></div></section>`;

const homeFinder = () => {
  const own = { clinic: 'clinic-software', nursing_home: 'nursing-home-software', hospital: 'hospital-management-software' };
  const results = PR.hospitalTypes.flatMap(h => h.tiers.map(t => `<div data-r="${h.key}:${t.label}" hidden><h3>${h.label} ${t.label}</h3><p><strong>${PR.priceText(t.year1)}</strong> <span>first year</span></p><a class="btn btn-primary" href="/${own[h.key]}#plan-${t.key}">See this plan</a></div>`)).join('');
  return `<section class="section" id="finder"><div class="wrap"><div class="sec-head reveal"><h2>Plan finder</h2></div><div class="card sk-finder" data-finder>
<form><label>Number of doctors<input type="number" name="doctors" min="1" max="500" value="1" inputmode="numeric"></label>
<label>Number of beds<input type="number" name="beds" min="0" max="5000" value="0" inputmode="numeric"></label>
<label>AI scribe<select name="ai"><option value="Basic">Not needed</option><option value="Dictation">Dictation</option><option value="Consultation">Consultation</option></select></label></form>
<div class="sk-result" aria-live="polite">${results}<div data-r="enterprise" hidden><h3>Enterprise</h3><p>Pricing is set around your needs.</p><a class="btn btn-primary" href="#contact">Tell us your needs</a></div></div></div></div></section>`;
};

const BODIES = {
  '': t => homeTop()[0] + sec('problem') + homeTop()[1] + homeFinder() + homeEnd()
    + block(t.teaserTitle, `<div class="tz">${t.teasers.map(([href, h, p]) => `<a class="card tz-c" href="${href}"><h3>${h}</h3><p>${p.replace('{{from}}', low)}</p></a>`).join('')}</div>`, true)
    + faq(qa.slice(0, 4)) + sec('contact'),
  features: () => asH1(sec('features')) + band(),
  'ai-medical-scribe-india': () => asH1(sec('ai-scribe')) + scribeModes() + band(),
  'built-for-india': () => asH1(sec('india')) + registers() + band(),
  'why-scribekare': () => asH1(sec('why')) + oneRecord() + band(),
  'patient-portal': () => asH1(sec('patients')) + patientScreens() + band(),
  security: () => asH1(sec('security')) + securityScene() + band(),
  'whats-coming': () => asH1(sec('coming-soon')).replace(/(id="rmList"[^>]*>)/, m => m + roadmap())
    .replace('<div class="rm reveal">', m => roleFilter() + m),
  pricing: t => asH1(sec('plans')).replace('id="plansGrid" aria-live="polite">', m => m + planCards())
    + priceTabs(t) + faq(qa.filter(q => /<summary>[^<]*(cost|plan|trial)/i.test(q)))
};

// Type pages, About and FAQ (type and About copy is reused from i18n/old-en.js)
const old = require('../i18n/old-en').pages;
const fill = x => x.replace(/\{\{from(?::(\w+))?\}\}/g, (_, k) => k ? PR.priceText(PR.lowestYear1(PR.hospitalTypes.find(h => h.key === k))) : low)
  .replace(/href="\/pharmacy-and-lab-software"/g, 'href="/features"');
const intro = p => `<section class="section"><div class="wrap prose"><div class="sec-head"><h1>${p.h1}</h1></div><p><strong>${fill(p.lead)}</strong></p>${fill(p.body.replace(/<h2>[^<]*<\/h2>\{\{plans:\w+\}\}/, ''))}</div></section>`;
const ownFaq = p => faq(p.faq.map(([q, a]) => `<details><summary>${q}</summary><div class="ans">${fill(a)}</div></details>`));
// The three solution pages: one layout. Stages: [icon, title, sample line]
const SOL = {
  'clinic-software': { key: 'clinic', stages: [['users', 'Reception', 'Token 14'], ['pulse', 'Vitals', 'BP 120/80 · Pulse 82'], ['doc', 'Consultation', 'Prescription with QR'], ['rupee', 'Billing', 'Cash, UPI or card'], ['clock', 'Day-end closing', 'Collections closed']] },
  'nursing-home-software': { key: 'nursing_home', stages: [['users', 'Admission', 'From OPD or emergency'], ['bed', 'Ward and bed', 'Ward 1 · Bed 4'], ['clip', 'Nursing notes', 'Medicine orders'], ['rupee', 'Live bill', 'Charges added'], ['doc', 'Discharge', 'Summary and invoice']] },
  'hospital-management-software': { key: 'hospital', stages: [['users', 'Reception', 'Token 14'], ['doc', 'Doctor', 'Medicines and tests'], ['flask', 'Lab', 'Sample collected'], ['pill', 'Pharmacy', 'Billed from stock'], ['bed', 'Ward', 'Notes until discharge']] }
};
function solution(p, slug, L, pre) {
  const { key, stages } = SOL[slug], type = PR.hospitalTypes.find(h => h.key === key);
  const text = x => fill(x).replace(/href="(\/hi)?\/pharmacy-and-lab-software"/g, `href="${pre}/features"`).replace(/href="\/features"/g, `href="${pre}/features"`);
  const parts = p.body.split('<h2>').slice(1).map(x => { const [h, ...r] = x.split('</h2>'); return { h, html: text(r.join('</h2>').replace(/\{\{plans:\w+\}\}/, '')) }; });
  const [who, flow, inc, extra, plans, ready] = parts;
  const items = html => [...html.matchAll(/<li>([\s\S]*?)<\/li>/g)].map(m => m[1]);
  const head = h => `<div class="sec-head reveal"><h2>${h}</h2></div>`;
  const demo = `${pre}/about-contact#contact`;
  const card = (t, h) => {
    const list = t.includes.map(i => L(i.t) + (i.soon ? ` (${L('coming soon')})` : ''));
    const stack = /^Everything in /.test(t.includes[0].t) ? list.shift() : '';
    return `<article class="card sk-tier reveal" id="plan-${t.key}"><h3>${L(h.label + ' ' + t.label)}</h3><p class="sk-muted">${L(t.note)}</p>
<p class="sk-y1"><strong>${PR.priceText(t.year1)}</strong> ${L('first year')}</p><p class="sk-y2"><strong>${PR.priceText(t.year2)}</strong> ${L('second year')}</p>
${stack ? `<p class="sk-stack">${icon('layers')}<span>${stack}</span></p>` : ''}<details class="sk-inc"><summary>${L('What is included')}</summary><ul>${list.map(x => `<li>${x}</li>`).join('')}</ul></details>
<a class="btn btn-ghost btn-block" href="${demo}">${L('Ask about this plan')}</a></article>`;
  };
  const results = PR.hospitalTypes.flatMap(h => h.tiers.map(t => {
    const own = Object.keys(SOL).find(s => SOL[s].key === h.key);
    return `<div data-r="${h.key}:${t.label}" hidden><h3>${L(h.label + ' ' + t.label)}</h3><p><strong>${PR.priceText(t.year1)}</strong> ${L('first year')}</p><a class="btn btn-primary" href="${own === slug ? '' : pre + '/' + own}#plan-${t.key}">${L('See this plan')}</a></div>`;
  })).join('') + `<div data-r="enterprise" hidden><h3>Enterprise</h3><p>${L('Pricing is set around your needs.')}</p><a class="btn btn-primary" href="${demo}">${L('Tell us your needs')}</a></div>`;
  const facts = `<article class="plan"><div class="plan-top"><span class="plan-ic">${icon(type.icon)}</span><div class="plan-hd"><h3>${L(type.label)}</h3><p class="ptag">${L(type.tagline)}</p></div></div>
<ul class="plan-facts">${type.facts.map(f => `<li>${icon('check')}<span>${L(f)}</span></li>`).join('')}</ul>
<p class="from">${L('Plans from')}<strong>${PR.priceText(PR.lowestYear1(type))}<small> ${L('a year')}</small></strong></p><a class="btn btn-primary btn-block" href="${demo}">${L('Ask about this plan')}</a></article>`;

  return `<!--SOL--><section class="section sk-sol"><div class="wrap sk-strip">
<div><div class="sec-head"><h1>${p.h1}</h1></div><p class="lead">${text(p.lead)}</p><div class="hero-ctas"><a class="btn btn-primary btn-lg" href="${demo}">${L('Book a demo')}</a><a class="btn btn-ghost btn-lg" href="#finder">${L('Find my plan')}</a></div></div>
<div class="card sk-board"><span class="badge b-teal">${L('Sample data')}</span><ol>${stages.map(([ic, name, note], i) => `<li style="--i:${i}">${icon(ic)}<b>${L(name)}</b><span>${L(note)}</span></li>`).join('')}</ol></div></div></section>
<section class="section alt"><div class="wrap sk-strip"><div class="prose reveal"><h2>${who.h}</h2>${who.html}</div>${facts}</div></section>
<section class="section"><div class="wrap">${head(flow.h)}<div class="sk-journey" data-tabs>
<div class="sk-steps" role="tablist">${stages.map(([ic, name], i) => `<button type="button" role="tab" id="st-${i}" aria-controls="sp-${i}" aria-selected="${!i}"${i ? ' tabindex="-1"' : ''}>${icon(ic)}<span>${L(name)}</span></button>`).join('')}</div>
${items(flow.html).map((x, i) => `<div class="card sk-step" role="tabpanel" id="sp-${i}" aria-labelledby="st-${i}"><b>${i + 1}</b><p>${x}</p></div>`).join('')}</div></div></section>
<section class="section alt"><div class="wrap">${head(inc.h)}<div class="tz">${items(inc.html).map((x, i) => `<div class="card sk-feat reveal">${icon(['users', 'doc', 'rupee', 'message', 'shield'][i % 5])}<p>${x}</p></div>`).join('')}</div>
<div class="card sk-extra prose reveal"><h2>${extra.h}</h2>${extra.html}</div></div></section>
<section class="section" id="finder"><div class="wrap">${head(L('Plan finder'))}<div class="card sk-finder" data-finder>
<form><label>${L('Number of doctors')}<input type="number" name="doctors" min="1" max="500" value="${key === 'clinic' ? 1 : key === 'nursing_home' ? 3 : 6}" inputmode="numeric"></label>
<label>${L('Number of beds')}<input type="number" name="beds" min="0" max="5000" value="${key === 'clinic' ? 0 : key === 'nursing_home' ? 15 : 30}" inputmode="numeric"></label>
<label>${L('AI scribe')}<select name="ai"><option value="Basic">${L('Not needed')}</option><option value="Dictation">Dictation</option><option value="Consultation">Consultation</option></select></label></form>
<div class="sk-result" aria-live="polite">${results}</div></div></div></section>
<section class="section alt" id="plans"><div class="wrap"><div class="sec-head reveal"><h2>${plans.h}</h2><p>${L('Every plan and price')}</p></div><div class="sk-years" role="group" aria-label="${L('Price year')}"><button type="button" aria-pressed="true" data-year="1">${L('Year 1')}</button><button type="button" aria-pressed="false" data-year="2">${L('Year 2')}</button></div>
<div class="tz">${type.tiers.map(t => card(t, type)).join('')}</div><p class="price-note">${L(PR.PRICE_NOTE)}</p></div></section>
<section class="section"><div class="wrap prose reveal"><h2>${ready.h}</h2>${ready.html}</div></section>
<section class="section alt" id="faq"><div class="wrap"><div class="sec-head"><span class="eyebrow">${L('FAQ')}</span><h2>${L('Questions hospital owners ask')}</h2></div><div class="faq">${p.faq.map(([q, a]) => `<details><summary>${q}</summary><div class="ans">${fill(a)}</div></details>`).join('\n')}</div></div></section>
<section class="section"><div class="wrap"><div class="sk-band reveal"><h2>${L('Book a demo')}</h2><p>${L('Tell us about your hospital')}</p><a class="btn btn-lg" href="${demo}">${L('Book a demo')}</a></div></div></section><!--/SOL-->`;
}
for (const slug of Object.keys(SOL)) BODIES[slug] = () => solution(old[slug], slug, x => x, '');
BODIES['about-contact'] = () => intro(old['about-contact']) + sec('contact');
BODIES.faq = () => asH1(faq(qa.filter(q => !q.includes('<summary>How do we start?</summary>'))))
  .replace('<div class="faq reveal">', m => `<div class="sk-search" data-faq><label for="faqQ">Search the questions</label><input id="faqQ" type="search" autocomplete="off" placeholder="Type a word, for example plan"><p class="sk-none" role="status"><span hidden>No matching questions. Try another word.</span></p></div>` + m);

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
    .replace('</head>', FONTS + '<script src="/js/lang.js" defer></script>\n</head>');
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
    .replace(/<link rel="stylesheet" href="\.\.\/css\/legal\.css"[^>]*>/, m => '<link rel="stylesheet" href="/css/site.css">' + m + '<link rel="stylesheet" href="/css/chrome.css">' + FONTS)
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
  const o = oldHi[slug] && /about/.test(slug) ? oldHi[slug] : null;
  const L = x => x in hi.s ? hi.s[x] : (missing.add(x), x);
  const prep = o ? source.replace(/<section class="section"><div class="wrap prose">[\s\S]*?<\/section>/, '<!--HI-INTRO-->').replace(/<details>[\s\S]*<\/details>/, '<!--HI-FAQ-->') : source;
  let out = (SOL[slug] ? prep.replace(/<!--SOL-->[\s\S]*<!--\/SOL-->/, '<!--HI-SOL-->') : prep).split(/(<(?:script|style|svg|title)\b[\s\S]*?<\/(?:script|style|svg|title)>|<!--[\s\S]*?-->|<[^>]+>)/)
    .map((x, i) => !x ? '' : i % 2 === 0 ? tr(x) : x.replace(/(aria-label|placeholder|alt)="([^"]*)"/g, (_, a, v) => `${a}="${tr(v)}"`))
    .join('');
  if (SOL[slug]) out = out.replace('<!--HI-SOL-->', () => solution(oldHi[slug], slug, L, '/hi'));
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
    .replace(/href="\/about-contact#contact"/g, 'href="/hi/about-contact#contact"')
    .replace(/(<span data-cur-lang>)[^<]*/g, '$1' + LANGS[1].label)
    .replace('</body>', '<script src="/js/hi-dom.js"></script>\n</body>')
    .replace('</head>', alternates + '<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Noto+Sans+Devanagari:wght@400;500;600;700;800&display=swap">\n</head>');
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
  const out = source.replace(/<a class="lg-skip"[\s\S]*?<\/a>/, words).replace(/<header class="hdr"[\s\S]*?<\/header>/, words).replace(/<footer class="ftr">[\s\S]*?<\/footer>/, words)
    .replace(/<html lang="[^"]*"/, '<html lang="hi"')
    .replace(/<title>[\s\S]*?<\/title>/, `<title>${title}</title>`)
    .replace(/(name="description"\s+content=)"[^"]*"/, (_, a) => `${a}"${desc}"`)
    .replace(/(rel="canonical" href=)"[^"]*"/, (_, a) => `${a}"${url}"`)
    .replace(/ aria-current="true"/g, '').replace(/data-lang="hi"/g, 'data-lang="hi" aria-current="true"')
    .replace(/href="\/([a-z-]+)"(?![^>]*data-lang)/g, (m, s) => done.includes(s) ? `href="/hi/${s}"` : m)
    .replace(/href="\/"(?![^>]*data-lang)/g, 'href="/hi"')
    .replace(/(<span data-cur-lang>)[^<]*/g, '$1' + LANGS[1].label)
    .replace(/href="\/about-contact#contact"/g, 'href="/hi/about-contact#contact"')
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
// Header search: page titles and FAQ questions, placed inside each page
for (const prefix of ['', 'hi/']) {
  const files = [...done, 'privacy', 'terms'].map(s => [path.join(ROOT, 'pages', prefix, (s || 'home') + '.html'), s]);
  const idx = [];
  for (const [f, s] of files) {
    const h = fs.readFileSync(f, 'utf8');
    const url = prefix ? '/hi' + (s ? '/' + s : '') : (s === 'privacy' || s === 'terms' ? '/pages/' : '/') + s;
    idx.push([text(h.match(/<title>([\s\S]*?)<\/title>/)[1]), url]);
    if (s === 'faq') for (const m of h.matchAll(/<summary>([\s\S]*?)<\/summary>/g)) idx.push([text(m[1]), url]);
  }
  const data = `<script type="application/json" id="skIdx">${JSON.stringify(idx).replace(/</g, '\\u003c')}</script>\n</body>`;
  for (const [f] of files) fs.writeFileSync(f, fs.readFileSync(f, 'utf8').replace('</body>', () => data));
}
console.log(`SEO done: ${urls.length} URLs`);