const { chromium } = require('playwright');
(async () => {
  const b = await chromium.launch({ args: ['--use-gl=swiftshader', '--enable-unsafe-swiftshader'] });
  const pg = await (await b.newContext({ viewport: { width: 420, height: 860 }, deviceScaleFactor: 2 })).newPage();
  pg.on('console', m => { if (/isobar|error/i.test(m.text())) console.log('console:', m.text().slice(0, 200)); });
  await pg.goto('https://script.google.com/macros/s/AKfycbyoxJApPxqA86gVVXen0USujHH7OAz3_nEwonfV-8j1G4pWAyKU7aIBRCRxsYZ5DcdJ/exec?page=obs', { waitUntil: 'load', timeout: 90000 });
  let f = null;
  for (let i = 0; i < 90 && !f; i++) { await pg.waitForTimeout(1000); for (const fr of pg.frames()) { try { if (await fr.$('.wwxw-flow-btn')) f = fr; } catch (e) {} } }
  if (!f) { console.log('RESULT: page not ready'); await b.close(); return; }
  const opt = await f.evaluate(() => !!document.querySelector('select option[value="p"]'));
  await f.evaluate(() => pick('p')); await pg.waitForTimeout(4000);
  const info = await f.evaluate(() => { const s = map.getSource('iso'), h = map.getSource('isohl'); return { layer: !!map.getLayer('iso-line'), lines: s && s._data ? s._data.features.length : -1, hl: h && h._data ? h._data.features.map(x => x.properties.t.replace('\n', ' ')) : [] }; });
  console.log('RESULT: option', opt, JSON.stringify(info));
  await pg.screenshot({ path: 'shots/p.png' });
  await f.evaluate(() => map.jumpTo({ center: [116.5, -31.5], zoom: 6 })); await pg.waitForTimeout(4000); await pg.screenshot({ path: 'shots/p-sw.png' });
  await f.evaluate(() => pick('temp')); await pg.waitForTimeout(2000);
  console.log('RESULT: temp view iso visibility', await f.evaluate(() => map.getLayer('iso-line') ? map.getLayoutProperty('iso-line', 'visibility') : 'none'));
  await b.close();
})();
