// AI scribe page. Used by build.js. All demo text is in the HTML so the Hindi build translates it.
const CASES = [
  { name: 'Fever', d: ['Fever for three days with body ache. No cough.', 'Temperature 101 F, throat mildly red. Viral fever.', 'Paracetamol 500, twice a day for three days. Rest and fluids.'],
    c: ['What brings you in today?', 'I have had fever for three days, and body ache.', 'Any cough or breathing trouble?', 'No cough. I just feel very tired.', 'Temperature is 101 F, throat mildly red. It looks like viral fever.', 'Take Paracetamol 500 twice a day for three days. Rest and drink fluids.'],
    note: ['Fever for 3 days, body ache', 'No cough', 'No cough or breathing trouble. Feels very tired', 'Temperature 101 F, throat mildly red', 'Viral fever', 'Paracetamol 500 mg · 1 tab · twice daily · 3 days', 'Rest and plenty of fluids'] },
  { name: 'Diabetes follow-up', d: ['Diabetes follow-up. Taking medicine regularly, no dizziness.', 'Fasting sugar 132, BP 128/82. Type 2 diabetes, improving.', 'Continue Metformin 500 twice a day after food for 30 days. Walk daily.'],
    c: ['How have you been since the last visit?', 'Better. I take the medicine regularly.', 'Any dizziness or numbness in the feet?', 'No, nothing like that.', 'Fasting sugar is 132 and BP 128/82. Your type 2 diabetes is improving.', 'Continue Metformin 500 twice a day after food for 30 days. Walk daily.'],
    note: ['Diabetes follow-up', 'Taking medicine regularly, no dizziness', 'Better since last visit. Regular with medicine. No dizziness or numbness', 'Fasting sugar 132, BP 128/82', 'Type 2 diabetes, improving', 'Metformin 500 mg · 1 tab · twice daily after food · 30 days', 'Walk daily'] },
  { name: 'Knee pain', d: ['दो दिन से पेट में जलन है, उल्टी नहीं।', 'पेट नरम है। गैस्ट्राइटिस लगता है।', 'पैंटोप्राज़ोल 40, सुबह खाली पेट, सात दिन। मसालेदार खाना बंद।'],
    c: ['बताइए, क्या तकलीफ़ है?', 'डॉक्टर साहब, दो दिन से पेट में जलन हो रही है।', 'उल्टी या काला मल?', 'नहीं, बस खाने के बाद ज़्यादा होता है।', 'पेट नरम है। गैस्ट्राइटिस लगता है।', 'पैंटोप्राज़ोल 40 सुबह खाली पेट, सात दिन। मसालेदार खाना बंद रखिए।'],
    note: ['Burning in the stomach for 2 days', 'No vomiting', 'Worse after meals. No vomiting or black stool', 'Abdomen soft', 'Likely gastritis', 'Pantoprazole 40 mg · 1 tab · before breakfast · 7 days', 'Avoid spicy food'] }
];
const FIELDS = ['Complaints', 'History', 'Examination', 'Diagnosis', 'Prescription', 'Advice'];
const MODES = [['d', 'Dictation', 'The doctor speaks a note after or during the visit. One voice, short and direct.'],
  ['c', 'Consultation', 'The whole doctor–patient conversation is recorded, with each speaker labelled.']];

module.exports = (icon, partial, modes) => {
  const intro = partial.match(/<span class="eyebrow">[\s\S]*?<\/p>/)[0].replace(/<h2 (id="h-ai")>([\s\S]*?)<\/h2>/, '<h1 $1>$2</h1>');
  const steps = partial.match(/<ol class="steps">[\s\S]*?<\/ol>/)[0];
  const safe = partial.match(/<div class="ai-note">[\s\S]*?<\/div>/)[0];
  const EXTRA = [
    ['Best when you already know what to write, such as a quick follow-up in a busy OPD', 'Say the complaint, findings, diagnosis, medicines and advice in your own order', 'Speak in English, Hindi or a mix; the draft comes in English'],
    ['Best for first visits and detailed histories, so you can keep your attention on the patient', 'Talk as you normally would; the scribe picks out the clinical details from the conversation', 'Speak in English, Hindi or a mix; the draft comes in English']
  ];
  const radio = (name, v, label, i) => `<label><input type="radio" name="${name}" value="${v}"${i ? '' : ' checked'}><span>${label}</span></label>`;
  const each = f => CASES.map((c, i) => MODES.map(([m]) => f(c, i, m, m + i)).join('')).join('');
  const talk = each((c, i, m, k) => `<ol data-k="${k}">${c[m].map((x, n) => `<li>${m === 'c' ? `<b class="${n % 2 && n < 4 ? 'pt' : ''}">${n % 2 && n < 4 ? 'Patient' : 'Doctor'}</b>` : ''}<p>${x}</p></li>`).join('')}</ol>`);
  const notes = each((c, i, m, k) => { const [cc, hd, hc, ...rest] = c.note; return `<dl data-k="${k}">${[cc, m === 'd' ? hd : hc, ...rest].map((x, n) => `<div><dt>${FIELDS[n]}</dt><dd>${x}</dd></div>`).join('')}</dl>`; });
  const rx = each((c, i, m, k) => `<div data-k="${k}"><p><b>${c.note[4]}</b></p><p>${c.note[5]}</p><p>${c.note[6]}</p></div>`);
  const status = [['ready', 'Press Play to start'], ['on', 'Listening'], ['pause', 'Paused'], ['done', 'Note ready. Review and confirm.'], ['ok', 'Confirmed by the doctor']].map(([k, t]) => `<span data-s="${k}">${t}</span>`).join('');
  return `<link rel="stylesheet" href="/css/scribe.css"><link rel="stylesheet" href="/css/scribe-audio.css">
<section class="section" id="ai-scribe" aria-labelledby="h-ai"><div class="wrap sd-intro">${intro}</div></section>
<section class="section alt" id="demo"><div class="wrap"><div class="sec-head"><h2>Try it without speaking</h2><p>A scripted simulation with sample data. Nothing is recorded.</p></div>
<div class="sd" data-state="ready">
<div class="sd-bar"><fieldset class="sd-seg"><legend>Mode</legend>${MODES.map(([v, l], i) => radio('sd-mode', v, l, i)).join('')}</fieldset>
<fieldset class="sd-seg"><legend>Sample case</legend>${CASES.map((c, i) => radio('sd-case', i, c.name, i)).join('')}</fieldset></div>
${MODES.map(([m, , t]) => `<p class="sd-why" data-m="${m}">${t}</p>`).join('')}
<div class="sd-win">
<div class="sd-rec"><div class="sd-wave" aria-hidden="true">${Array.from({ length: 36 }, (_, i) => `<i style="--i:${i}"></i>`).join('')}</div>
<div class="sd-ctl"><button type="button" class="btn btn-primary" data-act="play"><span class="sd-p">Play</span><span class="sd-q">Pause</span></button><button type="button" class="btn btn-ghost" data-act="replay">Replay</button><p role="status">${status}</p></div>
<div class="sd-talk">${talk}</div></div>
<div class="sd-note"><h3>Structured note</h3>${notes}<button type="button" class="btn btn-primary btn-block" data-act="ok" disabled>Confirm note</button></div></div>
<div class="sd-rx"><div class="sd-rxh">${icon('qr')}<h3>Prescription preview</h3><span>Sample data</span></div>${rx}</div>
<div class="sd-credits" id="credits"><div><h3>How scribe credits work</h3><ul>${['Credits are pooled across the doctors in your plan', 'Dictation and Consultation use credits differently', 'Credits renew with your plan', 'Monthly credit pool shown on the dashboard', 'Extra credits can be added'].map(x => `<li>${icon('check')}<span>${x}</span></li>`).join('')}</ul></div>
<figure><div class="sd-gauge" aria-hidden="true"><i></i></div><figcaption>The gauge shows what is left. Illustration only.</figcaption></figure></div></div></div></section>
<section class="section"><div class="wrap"><div class="sec-head"><h2>How the AI scribe works</h2></div><div class="sm"><div class="sd-how">${steps}</div><div class="sm-side sd-how">
<div class="sm-card"><div class="sm-head">${MODES.map(([m, l]) => `<h3 data-sm="${m}">${l}</h3>`).join('')}<button type="button" class="sm-switch" role="switch" aria-checked="false" aria-label="Consultation mode"><span>Dictation</span><i aria-hidden="true"></i><span>Consultation</span></button></div>
${MODES.map(([m, , t], i) => `<div data-sm="${m}"><p>${t}</p><ul>${[...modes.matchAll(/<\/ol><ul>([\s\S]*?)<\/ul>/g)][i][1].replace(/ \(limit \d+ minutes[^)]*\)/g, '')}${EXTRA[i].map(x => `<li>${x}</li>`).join('')}</ul></div>`).join('')}
</div>${safe}</div></div></div></section>
<script src="/js/scribe-audio.js" defer></script><script src="/js/scribe-cases.js" defer></script><script src="/js/scribe-demo.js" defer></script>`;
};