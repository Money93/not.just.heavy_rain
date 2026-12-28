// Deterministic simulation of the actual animation, with a minimal browser adapter.
// Run: node standby/verify.cjs
const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const listeners = {};
let imageDraws = 0;
const images = [];
// No path APIs: the animation must draw PNGs, never redraw the silhouette.
const context = { setTransform() {}, save() {}, restore() {}, translate() {}, rotate() {},
  fillRect() {}, drawImage() { imageDraws++; } };
function element() {
  const classes = new Set();
  return { style: {}, dataset: {}, children: [], classList: { add(x) { classes.add(x); },
    remove(x) { classes.delete(x); }, contains(x) { return classes.has(x); } },
    append(...x) { this.children.push(...x); }, replaceChildren(...x) { this.children = x; },
    setAttribute() {}, addEventListener() {}, getContext() { return context; },
    querySelectorAll() { return []; }, remove() {} };
}
const host = element();
let callback, observer;
const sandbox = { URL, URLSearchParams, Image: function() { const image = element(); images.push(image); return image; },
  document: { currentScript: { src: 'http://localhost/standby/standby.js' },
    getElementById() { return host; }, createElement: element, body: element(),
    hidden: false, addEventListener(name, cb) { listeners[name] = cb; }, removeEventListener() {} },
  location: { search: '' }, innerWidth: 1920, innerHeight: 1080,
  requestAnimationFrame(cb) { callback = cb; return 1; }, cancelAnimationFrame() { callback = null; },
  MutationObserver: function(cb) { observer = cb; this.observe = () => {}; this.disconnect = () => {}; },
  window: { devicePixelRatio: 2, addEventListener(name, cb) { listeners[name] = cb; }, removeEventListener() {} },
};
let source = fs.readFileSync(__dirname + '/standby.js', 'utf8');
source = source.replace('resize(); schedule();', 'window.test = { drops, stage, canvas, tick, dropCenter }; resize(); schedule();');
vm.runInNewContext(source, sandbox);
const png = images.find(image => image.src.endsWith('/assets/raindrop.png'));
assert.ok(png, 'Use the supplied PNG');
assert.equal(imageDraws, 0, 'Wait for the PNG before drawing');
png.onload();
assert.ok(imageDraws >= 6, 'Cache PNG variants after load');
const { drops, stage, canvas } = sandbox.window.test;
assert.equal(drops.length, 110);
assert.equal(canvas.width, 3840);
assert.equal(drops.filter(d => d.layer === 0).length, 78);
assert.equal(drops.filter(d => d.layer === 1).length, 28);
assert.equal(drops.filter(d => d.layer === 2).length, 4);
assert.ok(drops.every(d => Math.abs(d.w / d.h - 1024 / 1536) < 1e-12), 'Preserve PNG aspect ratio');
assert.ok(drops.some(d => d.x < 0) && drops.some(d => d.x > 960));
assert.ok(drops.filter(d => d.layer === 2).every(d => d.x < 960 * 0.29 || d.x > 960 * 0.71));
assert.equal(host.children[0].children[1].style.width, '79%');
callback(0);
const before = drops.map(d => ({ ...d }));
const centers = drops.map(sandbox.window.test.dropCenter);
callback(10);
for (let i = 0; i < drops.length; i++) {
  const period = 540 + drops[i].h + drops[i].gap;
  assert.ok(Math.abs(((drops[i].y - before[i].y + period) % period) - 5.8 * drops[i].vertical) < 1e-9);
  if (drops[i].y >= before[i].y) {
    const center = sandbox.window.test.dropCenter(drops[i]);
    assert.ok(center.x < centers[i].x, 'Falls left');
    assert.ok(Math.abs(Math.hypot(center.x - centers[i].x, center.y - centers[i].y) - 5.8) < 1e-9);
  }
}
// Two simulated hours at 60 fps: no object replacements, shape changes, or count drift.
for (let i = 1; i <= 432000; i++) callback(10 + i * 1000 / 60);
for (let i = 0; i < drops.length; i++) {
  assert.ok(drops[i].y >= -drops[i].h - drops[i].gap && drops[i].y < 540);
  for (const key of ['angle', 'slope', 'vertical', 'gap', 'layer', 'x', 'w', 'h', 'sprite', 'alpha', 'blur']) assert.equal(drops[i][key], before[i][key]);
}
const y = drops[0].y;
callback(100000000);
assert.ok(Math.abs(((drops[0].y - y + 540 + drops[0].h + drops[0].gap) % (540 + drops[0].h + drops[0].gap)) - 29 * drops[0].vertical) < 1e-8);
for (const [w, h] of [[960,540], [1920,1080], [1024,768], [1080,1920], [2560,1080]]) {
  sandbox.innerWidth = w; sandbox.innerHeight = h; listeners.resize();
  const width = parseFloat(stage.style.width), height = parseFloat(stage.style.height);
  assert.ok(Math.abs(width / height - 16 / 9) < 1e-10);
  assert.ok(width <= w && height <= h);
}
sandbox.window.LiyuStandby.hide(); observer(); assert.equal(callback, null);
sandbox.window.LiyuStandby.show(); observer();
const previous = drops[0].y; callback(200000000); assert.equal(drops[0].y, previous);
sandbox.window.LiyuStandby.pause(); assert.equal(callback, null);
sandbox.window.LiyuStandby.resume(); assert.equal(typeof callback, 'function');
sandbox.document.hidden = true; listeners.visibilitychange(); assert.equal(callback, null);
sandbox.document.hidden = false; listeners.visibilitychange(); assert.equal(typeof callback, 'function');
console.log('PASS: constant speed, independent wrap, 2 simulated hours, DPR, 5 aspect ratios, pause and visibility resume.');
