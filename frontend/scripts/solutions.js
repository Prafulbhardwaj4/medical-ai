// Shared template for the three solution pages
module.exports = ({ PR, fill, icon, featuresOf }) => function (p, slug, L, pre) {
  const hi = !!pre, T = (e, h) => hi ? h : e;
  const pages = require(hi ? '../i18n/old-hi' : '../i18n/old-en').pages;
  const key = { 'clinic-software': 'clinic', 'nursing-home-software': 'nursing_home', 'hospital-management-software': 'hospital' }[slug];
  const type = PR.hospitalTypes.find(h => h.key === key), demo = `${pre}/about-contact#contact`;
  const text = x => fill(x).replace(/href="(\/hi)?\/(pharmacy-and-lab-software|features)"/g, `href="${pre}/features"`);
  const parts = s => pages[s].body.split('<h2>').slice(1).map(x => { const [h, ...r] = x.split('</h2>'); return { h, html: text(r.join('</h2>').replace(/\{\{plans:\w+\}\}/, '')) }; });
  const items = x => [...x.html.matchAll(/<li>([\s\S]*?)<\/li>/g)].map(m => m[1]);
    const [, , inc, extra, plans, ready] = parts(slug);

  // First section: three short points on the left, what each plan adds on the right (CSS filter)
  const points = {
    clinic: T(['Token queue and online appointments', 'Consultation with a QR-verified prescription', 'Billing and day-end closing'], ['Token queue और online appointment', 'Consultation और QR वाला prescription', 'Billing और दिन का हिसाब']),
    nursing_home: T(['Admissions, beds and wards', 'Nursing notes and medicine orders', 'A live bill up to discharge'], ['भर्ती, bed और ward', 'Nursing notes और दवा के order', 'Discharge तक चलता हुआ bill']),
    hospital: T(['OPD, lab and pharmacy on one record', 'Admissions, beds and wards', '6 doctors included, unlimited beds'], ['OPD, lab और pharmacy एक record पर', 'भर्ती, bed और ward', '6 doctor शामिल, bed की कोई सीमा नहीं'])
  }[key];
  const line = i => L(i.t) + (i.soon ? ` (${L('coming soon')})` : '');
  const chips = type.tiers.map((t, i) => `<input type="radio" name="sx" id="sx${i + 1}"${i ? '' : ' checked'}><label for="sx${i + 1}">${t.label}</label>`).join('');
  const feats = type.tiers.map((t, i) => `<div class="sx-p sx-p${i + 1}">${/^Everything in /.test(t.includes[0].t) ? `<p class="sx-plus">${line(t.includes[0])}, ${T('plus', 'और साथ में')}</p>` : ''}<ul>${t.includes.filter(x => !/^Everything in /.test(x.t)).map(x => `<li>${icon('check')}<span>${line(x)}</span></li>`).join('')}</ul></div>`).join('');

  // Flows: only what the product does
  const visit = items(parts('clinic-software')[1]), admit = items(parts('nursing-home-software')[1]);
  const refer = [T('A nurse or doctor starts a referral for an admitted patient.', 'Nurse या doctor भर्ती मरीज़ का referral शुरू करते हैं।'),
    T('Pick the other hospital and see its free beds by ward type.', 'दूसरा hospital चुनें और ward के हिसाब से खाली bed देखें।'),
    T('The receiving hospital acknowledges, rejects or forwards it.', 'पाने वाला hospital उसे स्वीकार, अस्वीकार या आगे भेजता है।'),
    T('Discharge the patient as a referral transfer.', 'मरीज़ को referral transfer के रूप में discharge करें।')];
  const emergency = [T('Reception or admin opens emergency intake and enters the reason.', 'Reception या admin emergency intake खोलकर कारण लिखते हैं।'),
    T('A free bed is assigned as the patient is admitted.', 'भर्ती करते समय खाली bed दिया जाता है।'),
    T('Care continues in the same admission record.', 'आगे का इलाज उसी भर्ती record में चलता है।')];
  const ward = [T('A doctor or nurse asks for a ward change.', 'Doctor या nurse ward बदलने को कहते हैं।'),
    T('Reception or admin moves the patient.', 'Reception या admin मरीज़ को शिफ़्ट करते हैं।'),
    T('The new ward’s rate applies and free-bed counts update.', 'नए ward का rate लगता है और खाली bed की गिनती बदल जाती है।')];
  const V = ['users', T('Visit', 'Visit'), visit], A = ['bed', T('Admission', 'भर्ती'), admit], R = ['arrow', T('Refer to another hospital', 'दूसरे hospital को refer'), refer];
  const flows = key === 'clinic' ? [V] : key === 'nursing_home' ? [V, A, R]
    : [V, A, R, ['layers', T('Between departments', 'Department के बीच'), items(parts(slug)[1])], ['alert', 'Emergency', emergency], ['bed', T('Ward change', 'Ward बदलना'), ward]];

  const head = (h, s) => `<div class="sec-head"><h2>${h}</h2>${s ? `<p>${s}</p>` : ''}</div>`;
  const card = t => {
    const l = t.includes.map(i => L(i.t) + (i.soon ? ` (${L('coming soon')})` : ''));
    const stack = /^Everything in /.test(t.includes[0].t) ? l.shift() : '';
    return `<article class="card sk-tier" id="plan-${t.key}"><h3>${L(type.label + ' ' + t.label)}</h3><p class="sk-muted">${L(t.note)}</p><p class="sk-y1"><strong>${PR.priceText(t.year1)}</strong> ${L('first year')}</p><p class="sk-y2"><strong>${PR.priceText(t.year2)}</strong> ${L('second year')}</p>${stack ? `<p class="sk-stack">${icon('layers')}<span>${stack}</span></p>` : ''}<details class="sk-inc"><summary>${L('What is included')}</summary><ul>${l.map(x => `<li>${x}</li>`).join('')}</ul></details><a class="btn btn-ghost btn-block" href="${demo}" data-plan="${t.key}">${L('Ask about this plan')}</a></article>`;
  };

  return `<!--SOL--><link rel="stylesheet" href="/css/solutions.css">
<section class="section sk-sol sx-top"><div class="wrap sx-2"><div><div class="sec-head"><h1>${p.h1}</h1></div><p class="lead">${text(p.lead)}</p>
<ul class="sx-inc">${points.map(x => `<li>${x}</li>`).join('')}</ul>
<div class="hero-ctas"><a class="btn btn-primary" href="${demo}">${L('Book a demo')}</a><a class="btn btn-ghost" href="${pre}/plan-finder">${L('Find my plan')}</a></div></div>
<div class="card sx-x"><h2 class="sx-h">${inc.h}</h2><div class="sx-chips">${chips}</div>${feats}</div></div></section>
<section class="section alt"><div class="wrap">${head(T('How work flows', 'काम कैसे चलता है'))}<div data-tabs><div class="sk-steps" role="tablist">${flows.map(([ic, n], i) => `<button type="button" role="tab" id="ft${i}" aria-controls="fp${i}" aria-selected="${!i}"${i ? ' tabindex="-1"' : ''}>${icon(ic)}<span>${n}</span></button>`).join('')}</div>
${flows.map(([, , s], i) => `<ol class="sx-line" role="tabpanel" id="fp${i}" aria-labelledby="ft${i}">${s.map((x, n) => `<li style="--i:${n}"><b>${n + 1}</b><p>${x}</p></li>`).join('')}</ol>`).join('')}</div>
<div class="card sk-extra prose"><h2>${extra.h}</h2>${extra.html}</div></div></section>
<section class="section" id="plans"><div class="wrap">${head(plans.h, L('Every plan and price'))}<div class="sk-years" role="group" aria-label="${L('Price year')}"><button type="button" aria-pressed="true" data-year="1">${L('Year 1')}</button><button type="button" aria-pressed="false" data-year="2">${L('Year 2')}</button></div><div class="tz">${type.tiers.map(card).join('')}</div><p class="price-note">${L(PR.PRICE_NOTE)}</p></div></section>
${key === 'hospital' ? '' : `<section class="section alt"><div class="wrap"><div class="card sk-extra prose"><h2>${ready.h}</h2>${ready.html}</div></div></section>`}
<section class="section" id="faq"><div class="wrap">${head(L('Questions hospital owners ask'))}<div class="faq">${p.faq.map(([q, a]) => `<details><summary>${q}</summary><div class="ans">${fill(a)}</div></details>`).join('\n')}</div></div></section>
<!--/SOL-->`;
};