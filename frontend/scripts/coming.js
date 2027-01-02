const F = [
  { id: 'radiology', steps: ['Doctor orders a scan', 'Radiology receives it', 'Report is added', 'Patient sees it'],
    points: ['Order a scan for a patient', 'The radiology desk receives the order', 'The report stays in the same patient record', 'The patient sees the result in the portal'],
    screens: [
      ['Doctor’s screen', [['Patient', 'Sample patient'], ['Study', 'Chest X-ray'], ['Status', 'Order placed']]],
      ['Radiology desk', [['New order', 'Chest X-ray'], ['Status', 'Scan attached to the order']]],
      ['Radiology report', [['Study', 'Chest X-ray'], ['Status', 'Report added']]],
      ['Patient record and portal', [['Result', 'Available'], ['Report', 'QR to verify']]]] },
  { id: 'voice', steps: ['Ask and confirm the slot', 'Confirm and identify', 'Booked', 'Confirmation and reminder'],
    points: ['Book an appointment by talking', 'Your phone number links to your patient record', 'The booking shows on the doctor’s and reception’s schedule', 'A confirmation and a reminder with a reschedule option'],
    screens: [
      ['Patient asks by voice', { chat: [['p', 'मुझे कल सुबह Sharma Clinic में Dr. Kumar से appointment चाहिए।'], ['a', 'कल सुबह 10:30 का slot खाली है। Book कर दूँ?'], ['p', 'हाँ, कर दीजिए।']] }],
      ['Confirm and identify', { chat: [['a', 'आपका नाम और phone number बताइए।'], ['p', 'Ravi Verma, 98XXX XXXXX']], rows: [['Patient record', 'Linked by phone number']] }],
      ['Doctor’s and reception’s schedule', [['10:00', 'Booked'], ['10:30', 'Ravi Verma <em class="cm-tag">Booked by voice</em>'], ['11:00', 'Free']]],
      ['Confirmation and reminder', [['Message', 'Appointment confirmed: Dr. Kumar, tomorrow 10:30 AM'], ['Reminder', 'Sent before the visit'], ['Option', '<em class="cm-tag">Reschedule</em>']]]] }
];
const WAVE = `<div class="cm-wave" aria-hidden="true">${'<i></i>'.repeat(18)}</div>`;
const say = ([who, t]) => `<p class="cm-say${who === 'a' ? ' cm-bot' : ''}"><small>${who === 'a' ? 'Assistant' : 'Patient'}</small><span lang="hi" translate="no">${t}</span></p>`;
const rows = x => x.map(([a, b]) => `<p class="cm-row"><span>${a}</span><b>${b}</b></p>`).join('');
const body = x => x.chat ? WAVE + x.chat.map(say).join('') + rows(x.rows || []) : rows(x);
const XRAY = `<svg class="tr-xray" viewBox="0 0 200 200" aria-hidden="true"><rect width="200" height="200" fill="#05090b"/><path d="M40 200V75Q55 28 100 28T160 75V200Z" fill="#27343a"/><ellipse cx="68" cy="110" rx="27" ry="58" fill="#0c1316"/><ellipse cx="132" cy="110" rx="27" ry="58" fill="#0c1316"/><path d="M92 112Q135 118 130 165L92 168Z" fill="#6f8087" opacity=".55"/><g fill="none" stroke="#c9d6da" stroke-linecap="round"><path d="M100 22V190" stroke-width="11" stroke-dasharray="9 4" opacity=".55"/><path d="M96 62Q68 48 36 66M104 62Q132 48 164 66" stroke-width="6" opacity=".7"/><path d="M95 78Q55 68 44 112M105 78Q145 68 156 112M95 97Q55 89 42 134M105 97Q145 89 158 134M95 116Q58 110 44 154M105 116Q142 110 156 154M95 135Q64 130 50 170M105 135Q136 130 150 170" stroke-width="4" opacity=".4"/></g></svg>`;

module.exports = (icon, partial, items) => {
  const head = partial.match(/<div class="sec-head reveal">[\s\S]*?<\/div>/)[0].replace(/<h2 (id="h-road")>([\s\S]*?)<\/h2>/, '<h1 $1>$2</h1>');
  const item = id => items.find(r => r.id === id);
  const tab = f => `<div class="tr-item"><h2><button type="button" class="tr-tab" aria-pressed="false"><span class="tr-ic">${icon(item(f.id).icon)}</span><span>${item(f.id).title}</span></button></h2>
<div class="tr-more"><p>${item(f.id).desc}</p><span class="tr-chip">Planned, not live yet</span><h3>What you’ll get</h3><ul>${f.points.map(p => `<li>${icon('check')}<span>${p}</span></li>`).join('')}</ul></div></div>`;
  const view = f => `<div class="tr-view">${f.id === 'radiology' ? XRAY : `<div class="tr-core" aria-hidden="true"><i></i><i></i><i></i>${icon(item(f.id).icon)}</div>`}
<ol class="tr-path">${f.steps.map((s, i) => `<li><button type="button" class="tr-step"><b>${i + 1}</b><span>${s}</span></button></li>`).join('')}</ol>
<div class="tr-holo">${f.screens.map(([h, x]) => `<div class="tr-s"><h4>${h}</h4>${body(x)}</div>`).join('')}</div></div>`;
  return `<link rel="stylesheet" href="/css/coming.css">
<section class="section" id="coming-soon" aria-labelledby="h-road"><div class="wrap tr-wrap">${head}
<div class="tr reveal"><div class="tr-list">${F.map(tab).join('')}</div>
<div class="tr-stage"><p class="tr-label"><span></span>Preview: planned, not live</p>${F.map(view).join('')}
<div class="tr-ctl"><button type="button" data-d="-1">Back</button><button type="button" class="tr-play" data-m="play"><span class="p">Play</span><span class="s">Pause</span><span class="r">Replay</span></button><button type="button" data-d="1">Next</button></div></div></div>
<p class="tr-note">Plans are subject to change.</p></div></section>
<script src="/js/coming.js" defer></script>`;
};