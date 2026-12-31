// What's coming page. Used by build.js. Items come from ROADMAP, previews from section-coming-soon.html
const WHEN = [['Now', ['plans', 'radiology']], ['Next', ['pay', 'voice', 'mobile']], ['Later', ['abha', 'govt', 'kiosk']]];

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

module.exports = (icon, partial, items, filter) => {
  const head = partial.match(/<div class="sec-head reveal">[\s\S]*?<\/div>/)[0].replace(/<h2 (id="h-road")>([\s\S]*?)<\/h2>/, '<h1 $1>$2</h1>');
  // data-items in the role filter are positions in ROADMAP, so each card keeps its position
  const card = id => {
    const i = items.findIndex(r => r.id === id), r = items[i];
    return `<li class="rv-item reveal" data-i="${i}"><span class="rv-ic">${icon(r.icon)}</span><div class="rv-card"><span class="rv-st">${r.status}</span><h3>${r.title}</h3><p>${r.desc}</p>
<details class="rv"><summary>See how it would work</summary>${scene(partial, id)}</details></div></li>`;
  };
  return `<link rel="stylesheet" href="/css/road.css">
<section class="section" id="coming-soon" aria-labelledby="h-road"><div class="wrap rv-wrap">${head}${filter}
${WHEN.map(([name, ids], n) => `<section class="rv-phase rv-${n}"><h2>${name}</h2><ol>${ids.map(card).join('')}</ol></section>`).join('\n')}
</div></section>`;
};