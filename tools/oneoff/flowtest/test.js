const { chromium } = require('playwright');
(async () => {
  const b = await chromium.launch({ args: ['--use-gl=swiftshader', '--enable-unsafe-swiftshader'] });
  const ctx = await b.newContext({ viewport: { width: 420, height: 860 }, deviceScaleFactor: 2 });
  const pg = await ctx.newPage();
  pg.on('console', m => { if (/flow|error/i.test(m.text())) console.log('console:', m.text().slice(0, 200)); });
  await pg.goto('https://script.google.com/macros/s/AKfycbyoxJApPxqA86gVVXen0USujHH7OAz3_nEwonfV-8j1G4pWAyKU7aIBRCRxsYZ5DcdJ/exec?page=obs', { waitUntil: 'load', timeout: 90000 });
  let f = null;
  for (let i = 0; i < 90 && !f; i++) { await pg.waitForTimeout(1000); for (const fr of pg.frames()) { try { if (await fr.$('.wwxw-flow-btn')) f = fr; } catch (e) {} } }
  if (!f) { console.log('RESULT: no flow button'); await pg.screenshot({ path: 'shots/none.png' }); await b.close(); return; }
  for (const v of ['ws', 'wd', 'wg']) {
    await f.evaluate(v => pick(v), v);
    await pg.waitForTimeout(4000);
    const n = await f.evaluate(() => { const c = document.getElementById('wwxwFlow'); if (!c || c.style.display === 'none') return -1; const d = c.getContext('2d').getImageData(0, 0, c.width, c.height).data; let k = 0; for (let i = 3; i < d.length; i += 4) if (d[i] > 40) k++; return k; });
    console.log('RESULT:', v, 'lit pixels', n);
    await pg.screenshot({ path: 'shots/' + v + '.png' });
  }
  await f.evaluate(() => pick('temp')); await pg.waitForTimeout(1500);
  const hid = await f.evaluate(() => { const c = document.getElementById('wwxwFlow'); return c ? c.style.display : 'none'; });
  console.log('RESULT: temp view canvas display =', JSON.stringify(hid));
  // zoom into Perth and check again
  await f.evaluate(() => pick('ws')); await pg.waitForTimeout(1500); await f.evaluate(() => map.jumpTo({ center: [116.0, -31.9], zoom: 7.5 })); await pg.waitForTimeout(6000);
  await pg.screenshot({ path: 'shots/ws-perth.png' });
  await b.close();
})();
