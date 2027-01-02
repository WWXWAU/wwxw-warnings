const { chromium } = require('playwright');
(async () => {
  const b = await chromium.launch({ args: ['--use-gl=swiftshader', '--enable-unsafe-swiftshader'] });
  const pg = await (await b.newContext({ viewport: { width: 420, height: 860 } })).newPage();
  await pg.goto('https://script.google.com/macros/s/AKfycbyoxJApPxqA86gVVXen0USujHH7OAz3_nEwonfV-8j1G4pWAyKU7aIBRCRxsYZ5DcdJ/exec?page=obs', { waitUntil: 'load', timeout: 90000 });
  let f = null;
  for (let i = 0; i < 90 && !f; i++) { await pg.waitForTimeout(1000); for (const fr of pg.frames()) { try { if (await fr.$('.wwxw-flow-btn')) f = fr; } catch (e) {} } }
  if (!f) { console.log('RESULT: no button'); await b.close(); return; }
  const lit = () => f.evaluate(() => { const c = document.getElementById('wwxwFlow'); if (!c || c.style.display === 'none') return 'hidden'; const d = c.getContext('2d').getImageData(0, 0, c.width, c.height).data; let k = 0; for (let i = 3; i < d.length; i += 4) if (d[i] > 40) k++; return k; });
  const btn = () => f.evaluate(() => { const b = document.querySelector('.wwxw-flow-btn'); return b.parentNode.style.display + '/' + (b.classList.contains('off') ? 'off' : 'on'); });
  await f.evaluate(() => pick('temp')); await pg.waitForTimeout(3000);
  console.log('RESULT: temp default', await lit(), await btn());
  await f.click('.wwxw-flow-btn'); await pg.waitForTimeout(4000);
  console.log('RESULT: temp after tap', await lit(), await btn());
  await f.evaluate(() => pick('ws')); await pg.waitForTimeout(4000);
  console.log('RESULT: ws', await lit(), await btn());
  await f.evaluate(() => pick('rh')); await pg.waitForTimeout(2000);
  console.log('RESULT: rh', await lit(), await btn());
  await f.evaluate(() => pick('temp')); await pg.waitForTimeout(4000);
  console.log('RESULT: temp again', await lit(), await btn());
  await b.close();
})();
