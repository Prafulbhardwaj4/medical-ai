const F = [
  { id: 'radiology', steps: ['Doctor orders a scan', 'Radiology receives it', 'Report is added', 'Patient sees it'],
    points: ['Order a scan for a patient', 'The radiology desk receives the order', 'The report stays in the same patient record', 'The patient sees the result in the portal'],
    screens: [
      ['Doctor’s screen', [['Patient', 'Sample patient'], ['Study', 'Chest X-ray'], ['Status', 'Order placed']]],
      ['Radiology desk', [['New order', 'Chest X-ray'], ['Status', 'Scan attached to the order']]],
      ['Radiology report', [['Study', 'Chest X-ray'], ['Status', 'Report added']]],
      ['Patient record and portal', [['Result', 'Available'], ['Report', 'QR to verify']]]] },
  { id: 'voice', steps: ['Patient speaks', 'Assistant offers a slot', 'Patient confirms', 'Booked'],
    points: ['Book an appointment by talking', 'Change an appointment the same way', 'Speak in your own language', 'The booked slot shows on the schedule'],
    screens: [
      ['Patient speaks', 'मुझे कल सुबह Dr. Sharma से appointment चाहिए।'],
      ['Assistant offers a slot', 'कल सुबह 10:30 का slot खाली है। Book कर दूँ?'],
      ['Patient confirms', 'हाँ, कर दीजिए।'],
      ['Doctor’s schedule', [['10:00', 'Booked'], ['10:30', 'Sample patient'], ['11:00', 'Free']]]] }
];
const WAVE = `<div class="cm-wave" aria-hidden="true">${'<i></i>'.repeat(18)}</div>`;
const body = x => typeof x === 'string'
  ? `${WAVE}<p class="cm-say" lang="hi" translate="no">${x}</p>`
  : x.map(([a, b]) => `<p class="cm-row"><span>${a}</span><b>${b}</b></p>`).join('');

module.exports = (icon, partial, items) => {
  const head = partial.match(/<div class="sec-head reveal">[\s\S]*?<\/div>/)[0].replace(/<h2 (id="h-road")>([\s\S]*?)<\/h2>/, '<h1 $1>$2</h1>');
  const item = id => items.find(r => r.id === id);
  const tab = f => `<div class="tr-item"><h2><button type="button" class="tr-tab" aria-pressed="false"><span class="tr-ic">${icon(item(f.id).icon)}</span><span>${item(f.id).title}</span></button></h2>
<div class="tr-more"><p>${item(f.id).desc}</p><span class="tr-chip">Planned, not live yet</span><h3>What you’ll get</h3><ul>${f.points.map(p => `<li>${icon('check')}<span>${p}</span></li>`).join('')}</ul></div></div>`;
  const view = f => `<div class="tr-view"><div class="tr-core" aria-hidden="true"><i></i><i></i><i></i>${icon(item(f.id).icon)}</div>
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