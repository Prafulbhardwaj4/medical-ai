// Cuts the original home page into partials without retyping anything. Run: node scripts/extract-home.js
const fs = require('fs'), path = require('path');
const ROOT = path.join(__dirname, '..');
const src = fs.readFileSync(path.join(ROOT, 'original/home.html'), 'latin1'); // latin1 keeps every byte
const OUT = path.join(ROOT, 'partials');
fs.mkdirSync(OUT, { recursive: true });
const save = (dir, name, text) => { fs.mkdirSync(dir, { recursive: true }); fs.writeFileSync(path.join(dir, name), text, 'latin1'); };

const blocks = [];
function find(name, re) {
  const all = [...src.matchAll(re)];
  if (all.length !== 1) throw new Error(`${name}: expected 1 match, found ${all.length}`);
  blocks.push({ name, start: all[0].index, end: all[0].index + all[0][0].length });
}
find('header', /<header class="hdr"[\s\S]*?<\/header>/g);
const ids = ['top', 'problem', 'features', 'ai-scribe', 'india', 'why', 'patients', 'security', 'plans', 'coming-soon', 'faq', 'contact'];
for (const id of ids) find('section-' + id, new RegExp(`<section\\b[^>]*\\bid="${id}"[\\s\\S]*?\\r?\\n    </section>`, 'g'));
find('footer', /<footer class="ftr">[\s\S]*?<\/footer>/g);
blocks.sort((a, b) => a.start - b.start);

// Save every block, and also every gap between blocks, so nothing can fall through
const order = [];
let pos = 0, gap = 0;
for (const b of blocks) {
  if (b.start < pos) throw new Error('Overlap at ' + b.name);
  const g = `gap-${gap++}`;
  save(OUT, g + '.html', src.slice(pos, b.start));
  save(OUT, b.name + '.html', src.slice(b.start, b.end));
  order.push(g, b.name);
  pos = b.end;
}
save(OUT, `gap-${gap}.html`, src.slice(pos));
order.push(`gap-${gap}`);

// Verify: partials joined in order must equal the original exactly
const joined = order.map(n => fs.readFileSync(path.join(OUT, n + '.html'), 'latin1')).join('');
if (joined !== src) throw new Error('VERIFY FAILED: partials differ from original');

// Inline CSS and JS into shared files, contents unchanged
const css = [...src.matchAll(/<style[^>]*>([\s\S]*?)<\/style>/g)].map(m => m[1]);
save(path.join(ROOT, 'css'), 'site.css', css.join('\n'));
const js = [...src.matchAll(/<script(?![^>]*(?:src=|ld\+json))[^>]*>([\s\S]*?)<\/script>/g)].map(m => m[1]);
js.forEach((code, i) => save(path.join(ROOT, 'js'), `home-${i + 1}.js`, code));

for (const b of blocks) console.log(b.name.padEnd(20), b.end - b.start, 'bytes');
console.log(`VERIFIED: ${order.length} partials rebuild the original (${src.length} bytes). CSS blocks: ${css.length}, inline scripts: ${js.length}`);