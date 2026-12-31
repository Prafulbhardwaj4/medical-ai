// What's coming page. Used by build.js. Items come from ROADMAP, previews from section-coming-soon.html
const WHEN = [['Now', ['plans', 'radiology']], ['Next', ['pay', 'voice', 'mobile']], ['Later', ['abha', 'govt', 'kiosk']]];
const CATS = [['ops', 'Hospital operations', ['plans', 'radiology', 'govt']],
  ['patient', 'Patient experience', ['pay', 'voice', 'mobile', 'kiosk']],
  ['link', 'Integrations', ['abha']]];

// Cuts out one preview scene, matching nested divs
function scene(html, id) {
  const start = html.search(new RegExp(`<div class="rm-scene" data-demo="${id}"`));
  if (start < 0) return '';
  const tags = /<div\b|<\/div>/g;
  tags.lastIndex = start;
  let depth = 0, m;
  while ((m = tags.exec(html))) {
    depth += m[0] === '</div>' ? -1 : 1;
    if (!depth) return html.slice(start, tags.lastIndex).replace(/^<div class="rm-scene"[^>]*>/, '<div class="rm-scene">');
  }
  return '';
}

module.exports = (icon, partial, items) => {
  const head = partial.match(/<div class="sec-head reveal">[\s\S]*?<\/div>/)[0].replace(/<h2 (id="h-road")>([\s\S]*?)<\/h2>/, '<h1 $1>$2</h1>');
  const item = id => items.find(r => r.id === id);
  const cat = id => CATS.find(c => c[2].includes(id))[0];
  const rail = WHEN.map(([name, ids], n) => `<div class="rv-leg rv-leg${n}"><span>${name}</span><div>${ids.map(id =>
    `<button type="button" data-go="${id}" data-cat="${cat(id)}" aria-label="${item(id).title}" title="${item(id).title}">${icon(item(id).icon)}</button>`).join('')}</div></div>`).join('');
  const card = id => {
    const r = item(id);
    return `<li class="rv-item" data-id="${id}" data-cat="${cat(id)}"><details class="rv-d" name="rv"><summary><span class="rv-ic">${icon(r.icon)}</span><span class="rv-tx"><h3>${r.title}</h3><span>${r.desc}</span></span><span class="rv-st">${r.status}</span></summary>
<div class="rv-body"><p>See how it would work</p>${scene(partial, id)}<button type="button" class="btn btn-ghost rv-again">Replay preview</button></div></details></li>`;
  };
  const tabs = WHEN.map(([name, ids], n) => `<button type="button" role="tab" id="rvt${n}" aria-controls="rvp${n}" aria-selected="${!n}"${n ? ' tabindex="-1"' : ''}><span>${name}</span><b class="rv-count">${ids.length}</b></button>`).join('');
  const chips = [['all', 'All'], ...CATS].map(([key, name], n) => `<button type="button" data-chip="${key}" aria-pressed="${!n}">${name}</button>`).join('');
  return `<link rel="stylesheet" href="/css/roadmap.css">
<section class="section" id="coming-soon" aria-labelledby="h-road"><div class="wrap rv-wrap">${head}
<div class="rv-rail reveal" role="group" aria-label="Milestones">${rail}</div>
<div data-tabs><div class="sk-steps" role="tablist" aria-label="Release stage">${tabs}</div>
<div class="sk-filter" role="group" aria-label="Category">${chips}</div>
${WHEN.map(([, ids], n) => `<div role="tabpanel" id="rvp${n}" aria-labelledby="rvt${n}"><ol class="rv-list">${ids.map(card).join('')}</ol><p class="rv-none" hidden>Nothing in this stage for this category.</p></div>`).join('\n')}
</div></div></section>
<script src="/js/roadmap.js" defer></script>`;
};