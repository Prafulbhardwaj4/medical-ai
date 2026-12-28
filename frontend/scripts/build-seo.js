// Runs at deploy. Writes crawlable HTML from pricing-catalog.js and legal-content.js, so text lives in one place.
const fs = require('fs'), path = require('path'), vm = require('vm');
const ROOT = path.join(__dirname, '..'), SITE = 'https://www.scribekare.com', TODAY = new Date().toISOString().slice(0, 10);
const read = f => fs.readFileSync(path.join(ROOT, f), 'utf8');
const write = (f, s) => fs.writeFileSync(path.join(ROOT, f), s);
const window = {};
['js/pricing-catalog.js', 'js/legal-content.js'].forEach(f => vm.runInNewContext(read(f), { window }));
const esc = s => String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
const inr = n => '₹' + n.toLocaleString('en-IN');
const list = a => '<ul>' + a.map(x => `<li>${esc(x.t || x)}${x.soon ? ' (coming soon)' : ''}</li>`).join('') + '</ul>';
const types = window.PRICING.hospitalTypes.filter(t => t.tiers && t.tiers.every(p => p.year1));

const plans = types.map(t => `<h2>${esc(t.label)} software plans</h2><p>${esc(t.size)}</p>
<table><thead><tr><th>Plan</th><th>Year 1</th><th>Year 2</th></tr></thead><tbody>${t.tiers.map(p => `<tr><td>${esc(p.label)}</td><td>${inr(p.year1)}</td><td>${inr(p.year2)}</td></tr>`).join('')}</tbody></table>
${t.tiers.map(p => `<h3>${esc(t.label)} ${esc(p.label)}: what is included</h3>${list(p.includes)}`).join('')}`).join('');

function legal(doc) {
  const block = b => typeof b === 'string' ? `<p>${esc(b)}</p>` : b.h ? `<h4>${esc(b.h)}</h4>` : b.ul || b.ol ? list(b.ul || b.ol)
    : b.note ? `<p>${esc(b.note)}</p>` : b.table ? `<table>${[].concat(b.table.head ? [b.table.head] : [], b.table.rows || b.table).map(r => `<tr>${r.map(c => `<td>${esc(c)}</td>`).join('')}</tr>`).join('')}</table>`
    : b.contact ? '<p>support@scribekare.com</p>' : '';
  return Object.values(window.LEGAL_DOCS[doc]).map(a => `<h2>${esc(a.lead || '')}</h2>` + a.sections.map(s => `<h3>${esc(s.title)}</h3>${s.blocks.map(block).join('')}`).join('')).join('')
    .replace(/\{\{company\}\}/g, 'ScribeKare Technologies Private Limited').replace(/\{\{brand\}\}/g, 'ScribeKare');
}

// Insert between markers, so running twice never duplicates
function inject(file, after, key, html) {
  const open = `<!--seo:${key}-->`, close = `<!--/seo:${key}-->`;
  let s = read(file).replace(new RegExp(open + '[\\s\\S]*?' + close), '');
  if (!s.includes(after)) throw new Error(`${file}: "${after}" not found`);
  write(file, s.replace(after, () => after + open + html + close));
}
inject('pages/home.html', '<p class="price-note" id="priceNote"></p>', 'plans', `<noscript>${plans}<p>All prices are per year. GST is charged as applicable.</p></noscript>`);
inject('pages/home.html', '<footer class="ftr">', 'links', '<nav class="wrap" aria-label="Guides"><p><a href="/pricing">ScribeKare pricing for clinics and hospitals</a></p></nav>');
['privacy', 'terms'].forEach(d => inject(`pages/${d}.html`, '<main id="main" tabindex="-1">', 'body', `<noscript><div class="lg-wrap">${legal(d)}</div></noscript>`));

const faq = [
  ['How much does ScribeKare cost?', `Clinic plans start at ${inr(18999)} for the first year and ${inr(16999)} for the second year, excluding GST.`],
  ['Are the prices per month or per year?', 'All prices are per year. GST is charged as applicable.'],
  ['Is there a free trial?', 'Yes. The free trial lasts 7 days or the first 200 patients.'],
  ['What is the difference between Dictation and Consultation plans?', 'In Dictation the doctor speaks the diagnosis, medicines and tests. In Consultation the doctor and patient talk and the prescription is drafted from the conversation. The doctor reviews and confirms in both.'],
  ['Which languages does the AI scribe support?', 'Hindi and English.'],
  ['What does a hospital group pay?', 'Enterprise pricing is shared on request. Write to support@scribekare.com.']
];
const url = SITE + '/pricing', title = 'ScribeKare Pricing: Clinic and Hospital Software Plans',
  desc = 'Yearly prices for ScribeKare clinic, nursing home and hospital management software with AI scribe. Plans from ₹18,999 a year, excl. GST.';
const ld = [
  { '@type': 'BreadcrumbList', itemListElement: [{ '@type': 'ListItem', position: 1, name: 'Home', item: SITE + '/' }, { '@type': 'ListItem', position: 2, name: 'Pricing', item: url }] },
  { '@type': 'FAQPage', mainEntity: faq.map(([q, a]) => ({ '@type': 'Question', name: q, acceptedAnswer: { '@type': 'Answer', text: a } })) },
  { '@type': 'SoftwareApplication', name: 'ScribeKare', applicationCategory: 'BusinessApplication', operatingSystem: 'Web', url,
    offers: types.flatMap(t => t.tiers.map(p => ({ '@type': 'Offer', name: `${t.label} ${p.label} (first year)`, price: p.year1, priceCurrency: 'INR' }))) }
];
write('pages/pricing.html', `<!DOCTYPE html>
<html lang="en-IN"><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>${title}</title><meta name="description" content="${desc}"><link rel="canonical" href="${url}">
<meta property="og:type" content="website"><meta property="og:title" content="${title}"><meta property="og:description" content="${desc}"><meta property="og:url" content="${url}"><meta property="og:image" content="${SITE}/img/og-card.png"><meta name="twitter:card" content="summary_large_image">
<meta name="theme-color" content="#0d9488"><link rel="icon" href="/favicon.ico" sizes="48x48"><link rel="apple-touch-icon" href="/img/Logo.png">
<link rel="stylesheet" href="/css/legal.css"><style>table{width:100%;border-collapse:collapse;margin:12px 0}th,td{border:1px solid rgba(128,128,128,.35);padding:10px;text-align:left}</style>
<script type="application/ld+json">${JSON.stringify({ '@context': 'https://schema.org', '@graph': ld })}</script></head>
<body class="lg-page"><header class="lg-hdr"><div class="lg-wrap lg-hdr-in"><a class="lg-logo" href="/"><img src="/img/Logo.png" alt="ScribeKare logo" width="32" height="32"><span>Scribe<b>Kare</b></span></a><nav class="lg-nav" aria-label="Main"><a href="/#features">Features</a><a href="/pricing">Pricing</a><a href="/#contact">Book a demo</a></nav></div></header>
<main class="lg-wrap" id="main"><h1>ScribeKare pricing</h1>
<p>ScribeKare is hospital management software with an AI scribe for clinics, nursing homes and hospitals in India. Plans start at ${inr(18999)} for the first year, excluding GST.</p>
<p>Last updated: ${TODAY}. All prices are per year and GST is charged as applicable.</p>${plans}
<h2>How do you choose a plan?</h2><p>Start with the size of your practice: Clinic for one doctor, Nursing Home for admissions with up to 15 beds, and Hospital for six or more doctors. Then decide how much typing you want to avoid.</p>
<h2>Frequently asked questions</h2>${faq.map(([q, a]) => `<h3>${esc(q)}</h3><p>${esc(a)}</p>`).join('')}
<p><a href="/#contact">Book a ScribeKare demo</a></p></main>
<footer class="lg-wrap"><p><a href="/">ScribeKare home</a> · <a href="/pages/privacy">Privacy policy</a> · <a href="/pages/terms">Terms of service</a> · support@scribekare.com</p></footer></body></html>`);

write('sitemap.xml', `<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n${['/', '/pricing', '/pages/privacy', '/pages/terms'].map(p => `  <url><loc>${SITE}${p}</loc><lastmod>${TODAY}</lastmod></url>`).join('\n')}\n</urlset>\n`);
write('llms.txt', `# ScribeKare\n\n> Hospital management software with an AI scribe for clinics, nursing homes and hospitals in India. The doctor reviews and confirms everything. Hindi and English.\n\nCompany: ScribeKare Technologies Private Limited. Contact: support@scribekare.com\n\n## Plans (first year, excl. GST)\n${types.map(t => `- ${t.label}: ${t.tiers.map(p => `${p.label} ${inr(p.year1)}`).join(', ')}`).join('\n')}\n- Enterprise: on request\n\n## Pages\n- [Home](${SITE}/)\n- [Pricing](${url})\n`);
console.log('seo pages built');