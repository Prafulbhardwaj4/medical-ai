// Shared template for the three solution pages
module.exports = ({ PR, fill, icon, featuresOf }) => function (p, slug, L, pre) {
  const hi = !!pre, T = (e, h) => hi ? h : e;
  const pages = require(hi ? '../i18n/old-hi' : '../i18n/old-en').pages;
  const key = { 'clinic-software': 'clinic', 'nursing-home-software': 'nursing_home', 'hospital-management-software': 'hospital' }[slug];
  const type = PR.hospitalTypes.find(h => h.key === key), demo = `${pre}/about-contact#contact`;
  const text = x => fill(x).replace(/href="(\/hi)?\/(pharmacy-and-lab-software|features)"/g, `href="${pre}/features"`);
  const parts = s => pages[s].body.split('<h2>').slice(1).map(x => { const [h, ...r] = x.split('</h2>'); return { h, html: text(r.join('</h2>').replace(/\{\{plans:\w+\}\}/, '')) }; });
  const items = x => [...x.html.matchAll(/<li>([\s\S]*?)<\/li>/g)].map(m => m[1]);
  const [who, , inc, extra, plans, ready] = parts(slug);

  // Feature explorer: every feature of every plan, filtered by plan (CSS only)
  const sets = type.tiers.map(t => featuresOf(type, t).filter(i => !/^Everything in /.test(i.t)));
  const all = [...new Map(sets.flat().map(i => [i.t, i])).values()];
  const chips = [T('All', 'सभी'), ...type.tiers.map(t => t.label)].map((n, i) => `<input type="radio" name="sx" id="sx${i}"${i ? '' : ' checked'}><label for="sx${i}">${n}</label>`).join('');
  const feats = all.map(f => `<li data-p="${sets.map((s, i) => s.some(x => x.t === f.t) ? i + 1 : '').join(' ')}">${icon('check')}<span>${L(f.t)}${f.soon ? ` (${L('coming soon')})` : ''}</span></li>`).join('');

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

  // Migration plan
  const list = { clinic: T('consultation fee, common charges and staff names', 'consultation fee, आम charges और staff के नाम'), nursing_home: T('wards, bed charges, doctors, nurses, stock and test rates', 'ward, bed charge, doctor, nurse, stock और test rate'), hospital: T('departments, counters, charge and test lists, stock and beds', 'department, counter, charge और test सूची, stock और bed') }[key];
  const first = { clinic: T('registration to billing', 'registration से billing'), nursing_home: T('one admission, front desk to discharge', 'एक भर्ती, front desk से discharge तक'), hospital: T('OPD registration to billing', 'OPD registration से billing') }[key];
  const steps = [
    ['Setup', T('Set up logins and roles.', 'Login और role बनाएँ।'), T('Decide who creates staff accounts and who may give discounts, record refunds and close the day.', 'तय करें कि staff account कौन बनाएगा और छूट, refund और day-end किसके पास होगा।')],
    [T('Data import', 'Data डालना'), T('Gather your lists.', 'अपनी सूचियाँ जुटाएँ।'), T(`Keep ready: ${list}. Ask in the demo what can be imported for you.`, `तैयार रखें: ${list}। Demo में पूछें कि आपके लिए क्या import हो सकता है।`)],
    [T('Staff training', 'Staff को सिखाना'), T('Train every shift.', 'हर shift को सिखाएँ।'), T('Include night staff, not only the day team.', 'सिर्फ़ दिन वाले नहीं, रात के staff को भी।')],
    ['Parallel run', T('Start with one flow.', 'एक काम से शुरू करें।'), T(`For example ${first}, alongside your old method.`, `जैसे ${first}, पुराने तरीके के साथ-साथ।`)],
    ['Go-live', T('Add the rest.', 'बाकी जोड़ें।'), T('Move other flows once staff are comfortable.', 'Staff के सहज होने पर बाकी काम जोड़ें।')],
    ['Support', T('Keep asking.', 'पूछते रहें।'), T('Note staff questions and bring them to us at support@scribekare.com.', 'Staff के सवाल लिखें और support@scribekare.com पर भेजें।')]];
  const split = [[T('What we handle', 'हम क्या सँभालते हैं'), [T('The ScribeKare software and portals in your plan', 'आपके plan का ScribeKare software और portal'), T('Showing your workflow in a demo', 'Demo में आपका काम करके दिखाना'), T('Telling you which setup parts our team does with you', 'बताना कि setup के कौन से हिस्से हमारी team आपके साथ करेगी')]],
    [T('What you handle', 'आप क्या सँभालते हैं'), [T('Your lists, rates and stock details', 'आपकी सूचियाँ, rate और stock की जानकारी'), T('Staff names, roles and training time', 'Staff के नाम, role और सीखने का समय'), T('Checking prices before the first day', 'पहले दिन से पहले कीमतें जाँचना')]]];

  const head = (h, s) => `<div class="sec-head"><h2>${h}</h2>${s ? `<p>${s}</p>` : ''}</div>`;
  const card = t => {
    const l = t.includes.map(i => L(i.t) + (i.soon ? ` (${L('coming soon')})` : ''));
    const stack = /^Everything in /.test(t.includes[0].t) ? l.shift() : '';
    return `<article class="card sk-tier" id="plan-${t.key}"><h3>${L(type.label + ' ' + t.label)}</h3><p class="sk-muted">${L(t.note)}</p><p class="sk-y1"><strong>${PR.priceText(t.year1)}</strong> ${L('first year')}</p><p class="sk-y2"><strong>${PR.priceText(t.year2)}</strong> ${L('second year')}</p>${stack ? `<p class="sk-stack">${icon('layers')}<span>${stack}</span></p>` : ''}<details class="sk-inc"><summary>${L('What is included')}</summary><ul>${l.map(x => `<li>${x}</li>`).join('')}</ul></details><a class="btn btn-ghost btn-block" href="${demo}" data-plan="${t.key}">${L('Ask about this plan')}</a></article>`;
  };

  return `<!--SOL--><link rel="stylesheet" href="/css/solutions.css">
<section class="section sk-sol sx-top"><div class="wrap sx-2"><div><div class="sec-head"><h1>${p.h1}</h1></div><p class="lead">${text(p.lead)}</p>
<h2 class="sx-h">${who.h}</h2>${who.html}<ul class="sx-inc">${items(inc).map(x => `<li>${x}</li>`).join('')}</ul>
<div class="hero-ctas"><a class="btn btn-primary" href="${demo}">${L('Book a demo')}</a><a class="btn btn-ghost" href="${pre}/plan-finder">${L('Find my plan')}</a></div></div>
<div class="card sx-x"><h2 class="sx-h">${inc.h}</h2><div class="sx-chips">${chips}</div><ul tabindex="0">${feats}</ul></div></div></section>
<section class="section alt"><div class="wrap">${head(T('How work flows', 'काम कैसे चलता है'))}<div data-tabs><div class="sk-steps" role="tablist">${flows.map(([ic, n], i) => `<button type="button" role="tab" id="ft${i}" aria-controls="fp${i}" aria-selected="${!i}"${i ? ' tabindex="-1"' : ''}>${icon(ic)}<span>${n}</span></button>`).join('')}</div>
${flows.map(([, , s], i) => `<ol class="sx-line" role="tabpanel" id="fp${i}" aria-labelledby="ft${i}">${s.map((x, n) => `<li style="--i:${n}"><b>${n + 1}</b><p>${x}</p></li>`).join('')}</ol>`).join('')}</div>
<div class="card sk-extra prose"><h2>${extra.h}</h2>${extra.html}</div></div></section>
<section class="section" id="plans"><div class="wrap">${head(plans.h, L('Every plan and price'))}<div class="sk-years" role="group" aria-label="${L('Price year')}"><button type="button" aria-pressed="true" data-year="1">${L('Year 1')}</button><button type="button" aria-pressed="false" data-year="2">${L('Year 2')}</button></div><div class="tz">${type.tiers.map(card).join('')}</div><p class="price-note">${L(PR.PRICE_NOTE)}</p></div></section>
<section class="section alt"><div class="wrap">${head(T('How can you plan the move from paper or old software?', 'कागज़ या पुराने software से बदलाव कैसे करें?'))}
<ol class="sx-move">${steps.map(([n, s, d], i) => `<li><b>${i + 1}</b><h3>${n}</h3><p>${s}</p><details class="sx-d"><summary>${T('Details', 'विवरण')}</summary><p>${d}</p></details></li>`).join('')}</ol>
<div class="sx-split">${split.map(([h, l]) => `<div class="card"><h3>${h}</h3><ul>${l.map(x => `<li>${icon('check')}<span>${x}</span></li>`).join('')}</ul></div>`).join('')}</div>
<div class="card sk-extra prose"><h2>${ready.h}</h2>${ready.html}</div></div></section>
<section class="section" id="faq"><div class="wrap">${head(L('Questions hospital owners ask'))}<div class="faq">${p.faq.map(([q, a]) => `<details><summary>${q}</summary><div class="ans">${fill(a)}</div></details>`).join('\n')}</div></div></section>
<!--/SOL-->`;
};