const test = require("node:test");
const assert = require("node:assert");
const { JSDOM } = require("jsdom");
const { read, runScript } = require("./helpers");

// The real code is cut out of consultation.html (so this test fails if the page changes), then run against a stub page.
const page = read("pages/consultation.html");
function between(start, end) {
  const a = page.indexOf(start), b = page.indexOf(end, a);
  assert.ok(a > 0 && b > a, `marker not found: ${start}`);
  return page.slice(a, b);
}

function dictationPage() {
  const dom = new JSDOM(`<div><textarea id="transcript"></textarea></div><div><button id="btn-structure"></button></div><span id="timer">00:00</span><p id="dictation-note" style="display:none"></p>`,
    { runScripts: "dangerously", url: "https://example.test/" });
  const w = dom.window;
  w.stops = 0; w.tick = null;
  runScript(dom, `
    let timerInterval = null, seconds = 0;
    function stopRecording() { window.stops++; clearInterval(timerInterval); timerInterval = null; }
    window.setInterval = (fn) => { window.tick = fn; return 1; };
    window.clearInterval = () => {};
    ${between("let dictationMode = false;", "function showDictationCheck")}
    ${between("function startTimer()", "function pauseRecording")}
    window.api = { start: startTimer, apply: applyDictationUI, resetSeconds() { seconds = 0; }, get seconds() { return seconds; } };
  `);
  return w;
}
const clock = (w) => w.document.getElementById("timer").textContent;

test("dictation timer starts at 02:00, counts DOWN every second and auto-stops at 00:00", () => {
  const w = dictationPage();
  w.api.apply(120);
  assert.equal(clock(w), "02:00");
  assert.equal(w.document.getElementById("dictation-note").style.display, "", "the charging note is shown");
  w.api.start();
  const seen = [];
  for (let i = 0; i < 120; i++) { w.tick(); seen.push(clock(w)); }
  assert.equal(seen[0], "01:59");
  assert.equal(seen[59], "01:00");
  assert.equal(seen[118], "00:01");
  assert.equal(seen[119], "00:00");
  for (let i = 1; i < seen.length; i++) assert.ok(seen[i] < seen[i - 1], "never counts up");
  assert.equal(w.stops, 1, "stopped exactly once, at zero");
});

test("with no limit from the server the countdown is still 2 minutes", () => {
  const w = dictationPage();
  w.api.apply();
  assert.equal(clock(w), "02:00");
});

test("it does not stop early and a custom limit is respected", () => {
  const w = dictationPage();
  w.api.apply(10);
  w.api.start();
  for (let i = 0; i < 9; i++) w.tick();
  assert.equal(w.stops, 0);
  assert.equal(clock(w), "00:01");
  w.tick();
  assert.equal(w.stops, 1);
  assert.equal(clock(w), "00:00");
});