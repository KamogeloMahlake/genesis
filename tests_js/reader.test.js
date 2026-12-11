// Browser test for the reading settings (reader.js) and csrfFetch (common.js).
// Needs Node and Playwright:  npm i playwright && npx playwright install chromium
// From the project root:
//   python -m http.server 8099 &        (serves the static files)
//   node tests_js/reader.test.js
const { chromium } = require('playwright'); const path = require('path');
const assert = (c, m) => { if (!c) { console.log('FAIL:', m); process.exitCode = 1; } else console.log('ok  :', m); };
(async () => {
  const b = await chromium.launch(); const ctx = await b.newContext(); const p = await ctx.newPage();
  const errs = []; p.on('pageerror', e => errs.push(e.message));
  const url = 'http://127.0.0.1:8099/tests_js/chapter_stub.html';
  await p.goto(url);
  assert(!(await p.isVisible('#reader-bar')), 'settings sheet starts closed');
  await p.click('[data-reader=toggle]');
  assert(await p.isVisible('#reader-bar'), 'Aa opens the settings sheet');
  const st = () => p.$eval('#content', e => ({ fs: e.style.fontSize, lh: e.style.lineHeight, font: e.dataset.font, theme: e.dataset.theme }));
  assert((await st()).fs === '100%', 'default size 100%');
  await p.click('[data-reader=larger]'); await p.click('[data-reader=larger]');
  assert((await st()).fs === '120%', 'A+ twice -> 120%');
  for (let i = 0; i < 20; i++) await p.click('[data-reader=smaller]');
  assert((await st()).fs === '70%', 'size stops at the 70% minimum');
  await p.selectOption('[data-reader=font]', 'serif'); await p.selectOption('[data-reader=theme]', 'sepia'); await p.selectOption('[data-reader=spacing]', '1.8');
  let s = await st(); assert(s.font === 'serif' && s.theme === 'sepia' && s.lh === '1.8', 'font, theme and spacing apply');
  await p.reload(); await p.click('[data-reader=toggle]');
  s = await st(); assert(s.font === 'serif' && s.theme === 'sepia' && s.fs === '70%', 'choices survive a reload');
  assert(await p.$eval('[data-reader=theme]', e => e.value) === 'sepia', 'controls show the saved choice');
  await p.click('[data-reader=reset]'); s = await st(); assert(s.fs === '100%' && s.theme === 'default', 'reset restores defaults');
  await p.evaluate(() => localStorage.setItem('genesis.reader', JSON.stringify({ size: '9999', font: '<x>', spacing: 'evil', theme: 'url(x)' })));
  await p.reload(); s = await st(); assert(s.fs === '200%' && s.font === 'sans' && s.lh === '1.5' && s.theme === 'default', 'tampered storage is cleaned');
  await p.evaluate(() => localStorage.setItem('genesis.reader', 'not json')); await p.reload();
  assert((await st()).fs === '100%', 'corrupt storage falls back to defaults');
  await p.click('[data-reader=toggle]'); // close the sheet again
  await p.evaluate(() => window.scrollTo(0, 800)); await p.waitForTimeout(150);
  assert(await p.$eval('#reader-dock', e => e.classList.contains('is-hidden')), 'dock hides when scrolling down');
  await p.evaluate(() => window.scrollTo(0, 500)); await p.waitForTimeout(150);
  assert(!(await p.$eval('#reader-dock', e => e.classList.contains('is-hidden'))), 'dock returns when scrolling up');
  assert((await p.$eval('#read-progress', e => e.style.transform)).startsWith('scaleX('), 'progress line moves');
  await p.evaluate(() => window.scrollTo(0, 900)); await p.waitForTimeout(700);
  await p.reload(); await p.waitForTimeout(200);
  assert(Math.abs(await p.evaluate(() => window.scrollY) - 900) < 5, 'scroll position is restored after reload');
  await p.evaluate(() => window.scrollTo(0, 0));
  await p.click('#content p');
  assert(await p.$eval('#reader-dock', e => e.classList.contains('is-hidden')), 'clicking the text hides the controls');
  await p.click('#content p');
  assert(!(await p.$eval('#reader-dock', e => e.classList.contains('is-hidden'))), 'clicking the text again shows them');
  await p.keyboard.press('ArrowRight'); assert(p.url().endsWith('#next'), 'right arrow goes to next chapter');
  await p.keyboard.press('ArrowLeft'); assert(p.url().endsWith('#prev'), 'left arrow goes to previous chapter');
  await p.focus('[data-reader=font]'); const before = p.url(); await p.keyboard.press('ArrowRight'); assert(p.url() === before, 'arrow keys inside a select do not navigate');
  // csrfFetch: adds the cookie value as X-CSRFToken on POST only
  const out = await p.evaluate(async () => {
    document.cookie = 'csrftoken=tok%20123; path=/';
    const g = await getCookie('csrftoken');
    return { g };
  });
  assert(out.g === 'tok 123', 'getCookie decodes values');
  const hdr = await p.evaluate(() => { const o = []; const orig = window.fetch; window.fetch = (u, opt) => { o.push([...opt.headers.entries()]); return Promise.resolve(new Response('{}')); };
    csrfFetch('/x', { method: 'POST', body: '{}' }); csrfFetch('/y'); window.fetch = orig; return o; });
  const post = Object.fromEntries(hdr[0]), get = Object.fromEntries(hdr[1]);
  assert(post['x-csrftoken'] === 'tok 123' && post['content-type'] === 'application/json', 'POST carries token and JSON content type');
  assert(!('x-csrftoken' in get), 'GET carries no token');
  assert(errs.length === 0, 'no page errors ' + errs.join('|'));
  await b.close();
})();
