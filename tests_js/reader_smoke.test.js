// Runs reader.js against a tiny fake DOM with plain Node (no browser needed):
//   node tests_js/reader_smoke.test.js
// It checks the logic (dock, progress, scroll memory, account settings, tap to hide,
// read aloud, auto-load next chapter). tests_js/reader.test.js covers the real browser.
const fs = require('fs');
const path = require('path');
const source = fs.readFileSync(path.join(__dirname, '..', 'novel/static/novel/reader.js'), 'utf8');

let failures = 0;
const ok = (cond, msg) => { console.log(cond ? 'ok  :' : 'FAIL:', msg); if (!cond) { failures++; process.exitCode = 1; } };
const wait = ms => new Promise(r => setTimeout(r, ms));

function makeEnv({ store = {}, accountSettings = {}, coarse = false, speech = false } = {}) {
  const listeners = {};
  const mkEl = (extra = {}) => ({
    style: {}, dataset: {}, hidden: false, value: '', checked: false, children: [], l: {},
    classList: { _s: new Set(), toggle(c, on) { (on === undefined ? !this._s.has(c) : on) ? this._s.add(c) : this._s.delete(c); }, add(c) { this._s.add(c); }, remove(c) { this._s.delete(c); }, contains(c) { return this._s.has(c); } },
    addEventListener(t, f) { this.l[t] = f; }, setAttribute(k, v) { this[k] = v; },
    appendChild(c) { this.children.push(c); return c; }, offsetTop: 100, offsetHeight: 2000,
    closest() { return null; }, querySelectorAll() { return []; }, remove() { this.removed = true; }, ...extra,
  });
  const content = mkEl({ dataset: { novel: '5', chapter: '42' } });
  const bar = mkEl({ hidden: true, dataset: { syncUrl: '/reader_settings' } });
  const dock = mkEl(), progress = mkEl(), page = mkEl({ value: '42' }), toggle = mkEl({ hidden: true });
  const next = mkEl({ href: 'http://x/chapter/43' }), prev = mkEl({ href: 'http://x/chapter/41' });
  const defaults = mkEl({ textContent: JSON.stringify(accountSettings) });
  const fields = {};
  ['smaller', 'larger', 'font', 'spacing', 'theme', 'reset', 'autoNext', 'speak'].forEach(n => fields[n] = mkEl({ hidden: n === 'speak' }));
  bar.querySelector = sel => fields[sel.match(/"(.*)"/)[1]];
  const spoken = [];
  const synth = speech ? { speak: u => spoken.push(u), cancel() { spoken.length = 0; } } : undefined;
  const posts = [];
  const env = {
    localStorage: { getItem: k => store[k] ?? null, setItem: (k, v) => { store[k] = v; } },
    location: { hash: '', href: 'http://x/chapter/42' },
    history: { replaceState: (a, b, url) => { env.location.href = url; } },
    requestAnimationFrame: f => f(),
    csrfFetch: (url, opts) => { posts.push({ url, body: opts && opts.body }); return Promise.resolve({ ok: true }); },
    fetch: async () => ({ ok: true, text: async () => 'html' }),
    DOMParser: function () { this.parseFromString = () => ({
      title: 'Chapter 43',
      getElementById: id => ({ content: mkEl({ childNodes: [mkEl()] }), page: mkEl({ value: '43' }), 'next-chapter': mkEl({ href: 'http://x/chapter/44' }) }[id] || null),
      querySelector: () => mkEl({ textContent: 'Chapter 43' }),
    }); },
  };
  let scrollY = 0; const scrolled = [];
  env.window = {
    get scrollY() { return scrollY; }, innerHeight: 800, scrollTo: (x, y) => { scrollY = y; scrolled.push(y); },
    addEventListener: (t, f) => { listeners[t] = f; },
    matchMedia: () => ({ matches: coarse }), getSelection: () => '', location: env.location,
    speechSynthesis: synth, SpeechSynthesisUtterance: speech ? function (t) { this.text = t; } : undefined,
  };
  env.document = {
    readyState: 'complete', documentElement: { scrollHeight: 5000 }, title: 'Chapter 42', createElement: () => mkEl(), importNode: n => n,
    getElementById: id => ({ content, 'reader-bar': bar, 'reader-dock': dock, 'read-progress': progress, page, 'reader-defaults': defaults, 'next-chapter': next.removed ? null : next, 'prev-chapter': prev }[id] || null),
    querySelector: sel => (sel.includes('toggle') ? toggle : null), addEventListener() {},
  };
  const run = () => new Function('window', 'document', 'localStorage', 'location', 'requestAnimationFrame', 'history', 'csrfFetch', 'fetch', 'DOMParser', source)(
    env.window, env.document, env.localStorage, env.location, env.requestAnimationFrame, env.history, env.csrfFetch, env.fetch, env.DOMParser);
  return { env, run, content, bar, dock, toggle, next, prev, fields, listeners, store, posts, spoken, setY: y => { scrollY = y; }, scrolled };
}

(async () => {
  // --- dock, progress, scroll memory
  let t = makeEnv(); t.run();
  ok(t.bar.hidden === true, 'settings sheet starts closed');
  t.toggle.l.click(); ok(t.bar.hidden === false, 'Aa opens the sheet');
  t.toggle.l.click(); ok(t.bar.hidden === true, 'Aa closes the sheet');
  t.setY(600); t.listeners.scroll(); ok(t.dock.classList.contains('is-hidden'), 'dock hides when scrolling down');
  t.setY(400); t.listeners.scroll(); ok(!t.dock.classList.contains('is-hidden'), 'dock returns when scrolling up');
  t.setY(900); t.listeners.scroll(); await wait(600);
  ok(JSON.parse(t.store['genesis.scroll'])['42'] === 900, 'scroll position saved');
  t = makeEnv({ store: t.store }); t.run(); ok(t.scrolled.includes(900), 'scroll position restored');

  // --- settings: account defaults, sync to account
  t = makeEnv({ accountSettings: { size: 130, font: 'serif', theme: 'night', autoNext: true, evil: '<x>' } }); t.run();
  ok(t.content.style.fontSize === '130%' && t.content.dataset.font === 'serif', 'new device uses the account settings');
  ok(t.fields.autoNext.checked === true, 'auto-next checkbox reflects the account setting');
  t = makeEnv({ store: { 'genesis.reader': JSON.stringify({ size: 90 }) }, accountSettings: { size: 130 } }); t.run();
  ok(t.content.style.fontSize === '90%', 'this device\'s own settings win over the account copy');
  t.fields.larger.l.click(); await wait(900);
  ok(t.posts.some(p => p.url === '/reader_settings' && JSON.parse(p.body).size === 100), 'changes are synced to the account');
  t = makeEnv({ store: { 'genesis.reader': '{"size":"<script>","theme":"x"}' } }); t.run();
  ok(t.content.style.fontSize === '100%' && t.content.dataset.theme === 'default', 'bad stored values fall back to defaults');

  // --- click the text to hide / show the dock and the settings sheet (mouse and touch)
  for (const coarse of [false, true]) {
    t = makeEnv({ coarse }); t.run(); const tap = () => t.content.l.click({ target: { closest: () => null } });
    t.toggle.l.click(); // open the settings sheet
    ok(t.bar.hidden === false, (coarse ? 'touch' : 'mouse') + ': settings sheet is open');
    tap();
    ok(t.dock.classList.contains('is-hidden') && t.bar.hidden === true, (coarse ? 'touch' : 'mouse') + ': click hides the dock and the sheet');
    t.setY(100); t.listeners.scroll(); t.setY(500); t.listeners.scroll(); t.setY(200); t.listeners.scroll();
    ok(t.dock.classList.contains('is-hidden'), (coarse ? 'touch' : 'mouse') + ': scrolling does not bring them back while hidden');
    tap();
    ok(!t.dock.classList.contains('is-hidden') && t.bar.hidden === false, (coarse ? 'touch' : 'mouse') + ': click again shows both (sheet was open)');
    tap(); tap();
    ok(!t.dock.classList.contains('is-hidden'), 'hide then show again works repeatedly');
  }
  t = makeEnv(); t.run(); t.content.l.click({ target: { closest: () => ({}) } });
  ok(!t.dock.classList.contains('is-hidden'), 'clicking a link or button does not hide the controls');
  t = makeEnv(); t.run(); t.env.window.getSelection = () => 'selected words'; t.content.l.click({ target: { closest: () => null } });
  ok(!t.dock.classList.contains('is-hidden'), 'selecting text does not hide the controls');
  t = makeEnv(); t.run(); t.content.l.click({ target: { closest: () => null } }); t.content.l.click({ target: { closest: () => null } });
  ok(t.bar.hidden === true, 'sheet stays closed on show if it was closed before hiding');

  // --- read aloud
  t = makeEnv({ speech: false }); t.run(); ok(t.fields.speak.hidden === true, 'read aloud stays hidden without speech support');
  t = makeEnv({ speech: true });
  t.content.querySelectorAll = () => [{ textContent: 'One. Two sentences here.', getBoundingClientRect: () => ({ bottom: 500 }), scrollIntoView() {} }, { textContent: 'Second paragraph.', getBoundingClientRect: () => ({ bottom: 900 }), scrollIntoView() {} }];
  t.run(); ok(t.fields.speak.hidden === false, 'read aloud button appears when supported');
  t.fields.speak.l.click(); ok(t.spoken.length >= 2 && t.fields['speak']['aria-pressed'] === 'true', 'starts speaking');
  t.fields.speak.l.click(); ok(t.spoken.length === 0 && t.fields['speak']['aria-pressed'] === 'false', 'stops speaking');

  // --- auto-load next chapter
  t = makeEnv({ accountSettings: { autoNext: false } }); t.run(); t.setY(4000); t.listeners.scroll(); await wait(50);
  ok(t.content.children.length === 0, 'nothing is appended while auto-next is off');
  t = makeEnv({ accountSettings: { autoNext: true } }); t.run(); t.setY(4000); t.listeners.scroll(); await wait(50);
  ok(t.content.children.length === 1, 'next chapter is appended near the end');
  ok(t.env.location.href === 'http://x/chapter/43', 'address bar moves to the new chapter');
  ok(t.next.href === 'http://x/chapter/44' && t.prev.href === 'http://x/chapter/42', 'Next/Prev links move along');
  ok(t.posts.some(p => p.url === '/last_read/5/43'), 'reading progress is recorded for the new chapter');
  t.setY(4100); t.listeners.scroll(); await wait(50);
  ok(t.content.children.length === 2, 'loads one chapter at a time as you keep reading');

  // --- corrupt scroll storage
  t = makeEnv({ store: { 'genesis.scroll': 'garbage' } }); t.run(); ok(t.scrolled.length === 0, 'corrupt scroll storage is ignored');
  console.log(failures ? failures + ' FAILED' : 'all passed');
})();
