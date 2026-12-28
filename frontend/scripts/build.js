const fs = require('fs'), path = require('path'), vm = require('vm');
const ROOT = path.join(__dirname, '..'), SITE = 'https://www.scribekare.com';
const TODAY = new Date().toISOString().slice(0, 10);
const LANGS = require('../i18n/languages');
const T = Object.fromEntries(LANGS.map(l => [l.code, require(`../i18n/${l.code}`)]));
const window = {};
for (const f of ['js/pricing-catalog.js', 'js/legal-content.js']) vm.runInNewContext(fs.readFileSync(path.join(ROOT, f), 'utf8'), { window });
const TYPES = window.PRICING.hospitalTypes.filter(t => t.tiers.length);
const inr = n => '₹' + n.toLocaleString('en-IN');
const esc = s => String(s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
const pick = k => TYPES.filter(t => k === 'all' || t.key === k);
const from = k => inr(Math.min(...pick(k || 'all').flatMap(t => t.tiers.map(p => p.year1))));
const LEGAL = ['privacy', 'terms'];
const href = (l, slug) => !l.prefix && LEGAL.includes(slug) ? '/pages/' + slug : (l.prefix + (slug ? '/' + slug : '')) || '/';

// Tokens usable in page copy: {{from}}, {{from:clinic}}, {{plans:clinic}}, {{plans:all}}
function tr(t, s) {
  if (!t.include) return s;
  if (!t.include[s]) throw new Error(`Missing plan translation: ${s}`);
  return t.include[s];
}
function fill(s, t) {
  return s.replace(/\{\{from(?::(\w+))?\}\}/g, (_, k) => from(k))
    .replace(/\{\{plans:(\w+)\}\}/g, (_, k) => pick(k).map(h => `<h3>${esc(h.label)}</h3><div class="cards">${h.tiers.map(p =>
      `<article class="card"><h4>${esc(p.label)}</h4><p class="price">${inr(p.year1)}<small> ${t.ui.year1}</small></p><p>${inr(p.year2)} ${t.ui.year2}</p><ul>${p.includes.map(i => `<li>${esc(tr(t, i.t))}${i.soon ? ` (${t.ui.soon})` : ''}</li>`).join('')}</ul></article>`).join('')}</div>`).join(''));
}

function form(u) {
  const f = u.form;
  const field = (id, label, extra) => `<label>${label} *<input id="f-${id}" ${extra} required></label>`;
  return `<section id="contact" class="wrap contact"><h2>${f.title}</h2>
<noscript><p>${f.nojs} <a href="mailto:support@scribekare.com">support@scribekare.com</a></p></noscript>
<form id="inqForm" novalidate data-msg="${esc(JSON.stringify(f.msg))}">
${field('hospital', f.hospital, 'maxlength="150" autocomplete="organization"')}
${field('name', f.name, 'maxlength="100" autocomplete="name"')}
${field('phone', f.phone + ' (+91)', 'type="tel" inputmode="numeric" maxlength="10" autocomplete="tel-national"')}
${field('email', f.email, 'type="email" maxlength="150" autocomplete="email"')}
${field('state', f.state, 'maxlength="80" autocomplete="address-level1"')}
${field('city', f.city, 'maxlength="80" autocomplete="address-level2"')}
${field('lang', f.lang, 'maxlength="40"')}
<label>${f.plan}<select id="f-tier"><option value="">${f.unsure}</option>${TYPES.flatMap(h => h.tiers.map(p => `<option value="${p.key}">${h.label}: ${p.label}</option>`)).join('')}</select></label>
<label class="full">${f.more}<textarea id="f-msg" maxlength="900"></textarea></label>
<p id="inqErr" class="full" role="alert"></p>
<button class="btn btn-primary full" type="submit" disabled>${f.send}</button>
<p class="full">${f.fine} <a href="${u.legal.privacyUrl}">${u.privacy}</a></p>
</form><p id="inqOk" role="status" tabindex="-1" hidden>${f.ok}</p></section>`;
}

function render(l, slug, p) {
  const t = T[l.code], u = t.ui, url = SITE + href(l, slug);
  const twins = LANGS.filter(x => T[x.code].pages[slug]);
  const lead = fill(p.lead, t), faq = (p.faq || []).map(f => f.map(x => fill(x, t)));
  const a = (s, label) => `<a href="${href(l, s)}"${s === slug ? ' aria-current="page"' : ''}>${label}</a>`;
  const menu = [['features', u.features], ['clinic-software', u.clinic], ['nursing-home-software', u.nursing], ['hospital-management-software', u.hospital], ['ai-medical-scribe-india', u.scribe], ['pricing', u.pricing]].map(x => a(...x)).join('');
  const langs = LANGS.map(x => `<a href="${href(x, T[x.code].pages[slug] ? slug : '')}" lang="${x.htmlLang}" data-lang="${x.code}"${x === l ? ' aria-current="true"' : ''}>${x.label}</a>`).join(' | ');
  const demo = `<a class="btn btn-primary" href="${href(l, 'about-contact')}#contact">${u.demo}</a>`;
  const ld = [];
  if (slug) ld.push({ '@type': 'BreadcrumbList', itemListElement: [[u.home, SITE + href(l, '')], [p.h1, url]].map(([name, item], i) => ({ '@type': 'ListItem', position: i + 1, name, item })) });
  else ld.push({ '@type': 'Organization', '@id': SITE + '/#organization', name: 'ScribeKare', legalName: 'ScribeKare Technologies Private Limited', url: SITE + '/', email: 'support@scribekare.com', logo: SITE + '/img/Logo-512.png' },
    { '@type': 'WebSite', url: SITE + '/', name: 'ScribeKare' });
  if (faq.length) ld.push({ '@type': 'FAQPage', mainEntity: faq.map(([q, x]) => ({ '@type': 'Question', name: q, acceptedAnswer: { '@type': 'Answer', text: x } })) });
  if (p.offers) ld.push({ '@type': 'SoftwareApplication', name: 'ScribeKare', applicationCategory: 'BusinessApplication', operatingSystem: 'Web', url,
    offers: pick(p.offers).flatMap(h => h.tiers.map(x => ({ '@type': 'Offer', name: `${h.label} ${x.label} (${t.ui.year1})`, price: x.year1, priceCurrency: 'INR' }))) });
  if (p.title.length >= 60 || p.desc.length >= 160) throw new Error(`${l.code}/${slug}: title or description too long`);

  return `<!DOCTYPE html>
<html lang="${l.htmlLang}">
<head>
<meta charset="UTF-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>${esc(p.title)}</title><meta name="description" content="${esc(fill(p.desc, t))}">
<link rel="canonical" href="${url}">
${twins.length > 1 ? twins.map(x => `<link rel="alternate" hreflang="${x.code === 'en' ? 'en-IN' : x.code + '-IN'}" href="${SITE + href(x, slug)}">`).join('') + `<link rel="alternate" hreflang="x-default" href="${SITE + href(LANGS[0], slug)}">` : ''}
<meta property="og:type" content="website"><meta property="og:title" content="${esc(p.title)}"><meta property="og:description" content="${esc(fill(p.desc, t))}">
<meta property="og:url" content="${url}"><meta property="og:image" content="${SITE}/img/og-card.png"><meta property="og:locale" content="${l.og}"><meta property="og:site_name" content="ScribeKare"><meta name="twitter:card" content="summary_large_image">
<link rel="icon" href="/favicon.ico" sizes="48x48">
<script src="/js/site.js"></script>
<link rel="stylesheet" href="/css/public.css">
<script type="application/ld+json">${JSON.stringify({ '@context': 'https://schema.org', '@graph': ld }).replace(/</g, '\\u003c')}</script>
</head>
<body>
<a class="skip" href="#main">${u.skip}</a>
<header class="hdr"><div class="wrap bar">
<a class="logo" href="${href(l, '')}"><img src="/img/Logo.png" alt="" width="32" height="32">ScribeKare</a>
<nav class="nav" aria-label="Main">${menu}</nav>
<span class="lang">${langs}</span>
<button class="theme" type="button" data-theme-toggle>${u.theme}</button>
<a class="login" href="/login">${u.login}</a>${demo}
<details class="mnav"><summary>${u.menu}</summary><nav>${menu}<a href="/login">${u.login}</a></nav></details>
</div></header>
<main id="main">
<section class="hero"><div class="wrap"><h1>${esc(p.h1)}</h1><p class="lead">${lead}</p>${demo}${slug ? '' : ` <a class="btn" href="${href(l, 'pricing')}">${u.seePricing}</a>`}</div></section>
<div class="wrap body">${fill(p.body, t)}
${faq.length ? `<h2>${u.faq}</h2>` + faq.map(([q, x]) => `<details class="faq"><summary>${esc(q)}</summary><p>${esc(x)}</p></details>`).join('') : ''}</div>
${p.form ? form(u) : `<section class="cta"><div class="wrap"><h2>${u.cta}</h2>${demo}</div></section>`}
</main>
<footer class="ftr"><div class="wrap cols">
<div><h2>${u.product}</h2>${menu}${a('pharmacy-and-lab-software', u.pharmacy)}</div>
<div><h2>${u.company}</h2>${a('about-contact', u.about)}${a('privacy', u.privacy)}${a('terms', u.terms)}</div>
<div><h2>${u.language}</h2><p>${langs}</p><a href="mailto:support@scribekare.com">support@scribekare.com</a></div>
</div><p class="wrap">© ${TODAY.slice(0, 4)} ScribeKare Technologies Private Limited</p></footer>
${p.form ? '<script src="/config.js"></script>' : ''}<script src="/js/public.js" defer></script>
</body>
</html>`;
}

const urls = [];
for (const l of LANGS) for (const [slug, p] of Object.entries(T[l.code].pages)) {
  const file = path.join(ROOT, 'pages', l.prefix, (slug || 'home') + '.html');
  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.writeFileSync(file, render(l, slug, p));
  urls.push([SITE + href(l, slug), p.title]);
}
if (!urls.length) { console.log('No pages yet; nothing written.'); process.exit(0); }
// Privacy and Terms: keep the document, swap in the shared header and footer
for (const d of LEGAL) for (const l of LANGS) {
  const [title, desc] = T[l.code].ui.legal[d];
  T[l.code].pages[d] = { title, desc, h1: title, lead: '', body: '' };
}
function legalText(doc) {
  const list = a => `<ul>${a.map(x => `<li>${esc(x.t || x)}</li>`).join('')}</ul>`;
  const block = b => typeof b === 'string' ? `<p>${esc(b)}</p>` : b.h ? `<h4>${esc(b.h)}</h4>` : b.ul || b.ol ? list(b.ul || b.ol)
    : b.note ? `<p>${esc(b.note)}</p>` : b.table ? `<table>${[].concat(b.table.head ? [b.table.head] : [], b.table.rows || b.table).map(r => `<tr>${r.map(c => `<td>${esc(c)}</td>`).join('')}</tr>`).join('')}</table>`
    : b.contact ? '<p>support@scribekare.com</p>' : '';
  return Object.values(window.LEGAL_DOCS[doc]).map(a => `<h2>${esc(a.lead || '')}</h2>` + a.sections.map(s => `<h3>${esc(s.title)}</h3>${s.blocks.map(block).join('')}`).join('')).join('')
    .replace(/\{\{company\}\}/g, 'ScribeKare Technologies Private Limited').replace(/\{\{brand\}\}/g, 'ScribeKare');
}
const sources = Object.fromEntries(LEGAL.map(d => {
  const src = fs.readFileSync(path.join(ROOT, 'pages', d + '.html'), 'utf8').replace(/<!--seo:body-->[\s\S]*?<!--\/seo:body-->/, '');
  return [d, src.replace(/<main[^>]*>/, m => `${m}<!--seo:body--><noscript><div class="lg-wrap">${legalText(d)}</div></noscript><!--/seo:body-->`)];
}));
for (const d of LEGAL) for (const l of LANGS) {
  const p = T[l.code].pages[d], chrome = render(l, d, p);
  const part = re => chrome.match(re)[0];
  let s = sources[d]
    .replace(/<header[\s\S]*?<\/header>/, () => part(/<header[\s\S]*?<\/header>/))
    .replace(/<footer[\s\S]*?<\/footer>/, () => part(/<footer[\s\S]*?<\/footer>/))
    .replace(/document\.getElementById\("lgYear"\)\.textContent = new Date\(\)\.getFullYear\(\);/, '')
    .replace(/(src|href)="\.\.\/(js|css)\//g, '$1="/$2/')
    .replace(/href="home\.html"/g, `href="${href(l, '')}"`)
    .replace(/href="(privacy|terms)\.html"/g, (_, x) => `href="${href(l, x)}"`)
    .replace(/href="login\.html"/g, 'href="/login"');
  if (!s.includes('/css/public.css')) s = s.replace('</head>', '<link rel="stylesheet" href="/css/public.css">\n</head>');
  s = s.replace(/<link rel="alternate"[^>]*>\n?/g, '')
    .replace('</head>', () => (chrome.match(/<link rel="alternate"[^>]*>/g) || []).join('') + '\n</head>');
  if (l.prefix) s = s.replace(/<html lang="[^"]*"/, `<html lang="${l.htmlLang}"`)
    .replace(/<title>[\s\S]*?<\/title>/, () => `<title>${esc(p.title)}</title>`)
    .replace(/(<meta name="description" content=")[^"]*/, (_, x) => x + esc(p.desc))
    .replace(/(<link rel="canonical" href=")[^"]*/, (_, x) => x + SITE + href(l, d))
    .replace(/<main[^>]*>/, m => `${m}<p class="wrap">${T[l.code].ui.legal.note}</p><div lang="en">`)
    .replace('</main>', '</div></main>');
  fs.mkdirSync(path.join(ROOT, 'pages', l.prefix), { recursive: true });
  fs.writeFileSync(path.join(ROOT, 'pages', l.prefix, d + '.html'), s);
  urls.push([SITE + href(l, d), p.title]);
}
fs.writeFileSync(path.join(ROOT, 'sitemap.xml'), `<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n${urls.map(([u]) => `<url><loc>${u}</loc><lastmod>${TODAY}</lastmod></url>`).join('\n')}\n</urlset>\n`);
fs.writeFileSync(path.join(ROOT, 'llms.txt'), `# ScribeKare\n\n> Clinic, nursing home and hospital software with an AI scribe, for India. From ${from()} a year plus GST.\n\n${urls.map(([u, n]) => `- [${n}](${u})`).join('\n')}\n`);
console.log(`Built ${urls.length} pages.`);