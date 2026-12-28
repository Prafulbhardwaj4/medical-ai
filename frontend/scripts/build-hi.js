// Hindi page plus head and image fixes for the older public pages. Runs after build-pages.js.
const fs = require('fs'), path = require('path');
const ROOT = path.join(__dirname, '..'), SITE = 'https://www.scribekare.com';
const read = f => fs.readFileSync(path.join(ROOT, f), 'utf8'), write = (f, s) => fs.writeFileSync(path.join(ROOT, f), s);
const alt = `<link rel="alternate" hreflang="en-IN" href="${SITE}/"><link rel="alternate" hreflang="hi" href="${SITE}/hi"><link rel="alternate" hreflang="x-default" href="${SITE}/">`;
const url = SITE + '/hi';
const title = 'ScribeKare: क्लिनिक और अस्पताल सॉफ्टवेयर';
const desc = 'भारत के क्लिनिक, नर्सिंग होम और अस्पतालों के लिए AI स्क्राइब वाला मैनेजमेंट सॉफ्टवेयर। कीमत ₹18,999 प्रति वर्ष से, GST अलग।';
const sections = [
  ['ScribeKare क्या करता है?', 'ScribeKare (स्क्राइबकरे) में मरीज़ का पंजीकरण, टोकन, वाइटल्स, पर्चा, बिलिंग और मरीज़ पोर्टल एक ही जगह होते हैं। रिसेप्शन पर दर्ज की गई जानकारी डॉक्टर की स्क्रीन पर पहुँचती है, इसलिए एक ही बात बार-बार लिखनी नहीं पड़ती।'],
  ['AI स्क्राइब कैसे मदद करता है?', 'डिक्टेशन में डॉक्टर बीमारी, दवाइयाँ और जाँचें बोलते हैं। कंसल्टेशन में डॉक्टर और मरीज़ सामान्य बातचीत करते हैं और उसी से पर्चे का ड्राफ़्ट बनता है। हिंदी और अंग्रेज़ी दोनों चलती हैं। मरीज़ को कुछ भी जाने से पहले डॉक्टर उसे पढ़कर पक्का करते हैं।'],
  ['किसके लिए है?', 'एक डॉक्टर वाले क्लिनिक, 15 बेड तक के नर्सिंग होम और कई डॉक्टरों वाले अस्पताल के लिए अलग-अलग प्लान हैं। क्लिनिक प्लस में लैब और फार्मेसी भी शामिल हैं। नर्सिंग होम और अस्पताल प्लान में भर्ती, वार्ड और डिस्चार्ज का काम जुड़ जाता है।'],
  ['मरीज़ को क्या मिलता है?', 'हर मरीज़ के लिए एक पोर्टल है, जहाँ पर्चे, जाँच रिपोर्ट और बिल मिलते हैं। यह फ़ोन पर आसानी से खुलता है, ताकि अगली बार पुराने कागज़ ढूँढने न पड़ें।']
];
const prices = [['क्लिनिक बेसिक', '₹18,999'], ['क्लिनिक प्लस', '₹30,999'], ['क्लिनिक डिक्टेशन', '₹48,999'], ['क्लिनिक कंसल्टेशन', '₹75,999'], ['नर्सिंग होम बेसिक', '₹64,999'], ['अस्पताल बेसिक', '₹1,84,999']];
const faq = [
  ['कीमत कितनी है?', 'क्लिनिक बेसिक पहले साल ₹18,999 का है। GST अलग से लगता है।'],
  ['क्या मुफ़्त ट्रायल है?', 'हाँ, 7 दिन या पहले 200 मरीज़ों तक।'],
  ['क्या AI खुद दवा लिख देता है?', 'नहीं। डॉक्टर हर पर्चे को जाँचकर पक्का करते हैं।'],
  ['कौन-सी भाषाएँ चलती हैं?', 'हिंदी और अंग्रेज़ी।']
];
const ld = { '@context': 'https://schema.org', '@graph': [
  { '@type': 'BreadcrumbList', itemListElement: [{ '@type': 'ListItem', position: 1, name: 'Home', item: SITE + '/' }, { '@type': 'ListItem', position: 2, name: 'हिंदी', item: url }] },
  { '@type': 'FAQPage', inLanguage: 'hi', mainEntity: faq.map(([q, a]) => ({ '@type': 'Question', name: q, acceptedAnswer: { '@type': 'Answer', text: a } })) }] };

write('pages/hi.html', `<!DOCTYPE html><html lang="hi"><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>${title}</title><meta name="description" content="${desc}"><link rel="canonical" href="${url}">${alt}
<meta property="og:title" content="${title}"><meta property="og:description" content="${desc}"><meta property="og:url" content="${url}"><meta property="og:image" content="${SITE}/img/og-card.png"><meta property="og:locale" content="hi_IN"><meta name="twitter:card" content="summary_large_image">
<meta name="theme-color" content="#0d9488"><link rel="manifest" href="/site.webmanifest"><link rel="icon" href="/favicon.ico" sizes="48x48"><link rel="apple-touch-icon" href="/img/Logo.png">
<link rel="stylesheet" href="/css/legal.css"><style>table{width:100%;border-collapse:collapse}td{border:1px solid rgba(128,128,128,.35);padding:10px}</style>
<script type="application/ld+json">${JSON.stringify(ld)}</script></head>
<body class="lg-page"><header class="lg-hdr"><div class="lg-wrap lg-hdr-in"><a class="lg-logo" href="/"><img src="/img/Logo.png" alt="ScribeKare लोगो" width="32" height="32"><span>Scribe<b>Kare</b></span></a><nav class="lg-nav"><a href="/" hreflang="en-IN">English</a><a href="/pricing">सभी कीमतें</a></nav></div></header>
<main class="lg-wrap"><h1>क्लिनिक और अस्पताल के लिए AI वाला सॉफ्टवेयर</h1>
<p>ScribeKare भारत के क्लिनिक, नर्सिंग होम और अस्पतालों के लिए AI स्क्राइब वाला मैनेजमेंट सॉफ्टवेयर है। इसकी कीमत पहले साल ₹18,999 से शुरू होती है, GST अलग।</p>
${sections.map(([h, p]) => `<h2>${h}</h2><p>${p}</p>`).join('')}
<h2>पहले साल की कीमत</h2><table>${prices.map(([n, p]) => `<tr><td>${n}</td><td>${p}</td></tr>`).join('')}</table>
<h2>अक्सर पूछे जाने वाले सवाल</h2>${faq.map(([q, a]) => `<h3>${q}</h3><p>${a}</p>`).join('')}
<p><a href="/#contact">ScribeKare का डेमो बुक करें</a></p></main>
<footer class="lg-wrap"><p><a href="/">ScribeKare होम</a> · <a href="/pages/privacy">गोपनीयता नीति</a> · <a href="/pages/terms">सेवा की शर्तें</a> · support@scribekare.com</p></footer></body></html>`);

for (const f of ['pages/home.html', 'pages/privacy.html', 'pages/terms.html']) {
  let s = read(f);
  const add = (test, html) => { if (!s.includes(test)) s = s.replace('</head>', () => html + '\n</head>'); };
  add('name="theme-color"', '<meta name="theme-color" content="#0d9488">');
  add('rel="manifest"', '<link rel="manifest" href="/site.webmanifest">');
  add('rel="apple-touch-icon"', '<link rel="apple-touch-icon" href="/img/Logo.png">');
  add('property="og:image"', `<meta property="og:image" content="${SITE}/img/og-card.png">`);
  if (f.endsWith('home.html')) add('hreflang="hi"', alt);
  s = s.replace(/<img (?![^>]*width=)([^>]*src="\/img\/Logo\.png")/g, '<img width="32" height="32" $1');
  write(f, s);
}
const addOnce = (f, before, text) => { const s = read(f); if (!s.includes(text)) write(f, s.replace(before, () => text + before)); };
addOnce('sitemap.xml', '</urlset>', `  <url><loc>${url}</loc><lastmod>${new Date().toISOString().slice(0, 10)}</lastmod></url>\n`);
addOnce('llms.txt', '- [Pricing]', `- [हिंदी](${url})\n`);
addOnce('pages/home.html', '</footer>', '<p class="wrap"><a href="/hi" hreflang="hi" lang="hi">ScribeKare हिंदी में</a></p>');
console.log('hindi page and head fixes built');