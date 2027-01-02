// What's coming page: two planned features with simulated previews. Used by build.js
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
  const panel = f => {
    const r = item(f.id);
    return `<article class="card cm reveal" aria-labelledby="cm-${f.id}"><div class="cm-info">
<span class="cm-chip">Planned, not live yet</span><h2 id="cm-${f.id}">${r.title}</h2><p>${r.desc}</p><h3>What you’ll get</h3>
<ul>${f.points.map(p => `<li>${icon('check')}<span>${p}</span></li>`).join('')}</ul></div>
<div class="cm-demo"><p class="cm-label">${icon(r.icon)}<span>Preview: planned, not live</span></p>
<ol class="cm-steps">${f.steps.map((s, i) => `<li><button type="button" class="cm-step"><b>${i + 1}</b><span>${s}</span></button></li>`).join('')}</ol>
<div class="cm-screen" aria-live="polite">${f.screens.map(([h, x]) => `<div class="cm-s"><h4>${h}</h4>${body(x)}</div>`).join('')}</div>
<button type="button" class="btn btn-ghost cm-play" data-m="play"><span class="p">Play</span><span class="s">Pause</span><span class="r">Replay</span></button></div></article>`;
  };
  return `<link rel="stylesheet" href="/css/coming.css">
<section class="section" id="coming-soon" aria-labelledby="h-road"><div class="wrap cm-wrap">${head}
${F.map(panel).join('\n')}
<p class="cm-note">Plans are subject to change.</p></div></section>
<script src="/js/coming.js" defer></script>`;
};