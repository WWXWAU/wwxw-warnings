const { chromium } = require('playwright');
(async () => {
  const b = await chromium.launch({ args: ['--use-gl=swiftshader', '--enable-unsafe-swiftshader'] });
  const pg = await (await b.newContext({ viewport: { width: 1200, height: 800 } })).newPage();
  pg.on('pageerror', e => console.log('pageerror', e.message));
  // a made-up chance grid (1 degree, a blob over the Gulf of Carpentaria) in the page's own format, served by a stand-in Plus sign-in
  await pg.addInitScript(() => {
    const W = 60, H = 40, res = 1, w = 100, my = la => Math.log(Math.tan(Math.PI / 4 + la * Math.PI / 360)), yN = my(0), dy = (yN - my(-35)) / H;
    const lat = yv => 2 * Math.atan(Math.exp(yv)) * 180 / Math.PI - 90;
    let raw = '';
    for (let j = 0; j < H; j++) for (let i = 0; i < W; i++) {
      const lo = w + (i + 0.5) * res, la = lat(yN - (j + 0.5) * dy);
      const d = Math.hypot((lo - 140) / 7, (la + 14) / 4); const v = Math.max(0, Math.round(100 * Math.exp(-d * d)));
      raw += String.fromCharCode(v) + String.fromCharCode(1);
    }
    const g = { W, H, res, w, yN, dy, d: btoa(raw) };
    const CH = { ok: true, made: 'test', w1: g, w2: g, days: [{ a: Date.now(), grid: g }] };
    const fake = new Proxy({ token: () => 'x', call: (q, cb) => setTimeout(() => cb(CH), 100), isPlus: () => true }, { get: (t, k) => k in t ? t[k] : (() => {}) });
    Object.defineProperty(window, 'WWXWPlus', { get: () => fake, set: () => {}, configurable: true });
  });
  await pg.goto('http://localhost:8123/tc/', { waitUntil: 'load' });
  await pg.waitForFunction(() => window.tcMap && window.tcMap.loaded && window.tcMap.loaded(), null, { timeout: 60000 });
  await pg.waitForTimeout(2500);
  await pg.evaluate(() => tcMap.jumpTo({ center: [140, -14], zoom: 5.2 })); await pg.waitForTimeout(2500);
  await pg.screenshot({ path: 'shots/tc-gulf.png' });
  await pg.evaluate(() => tcMap.jumpTo({ center: [125, -18], zoom: 3 })); await pg.waitForTimeout(2500);
  await pg.screenshot({ path: 'shots/tc-wide.png' });
  console.log('RESULT ok', await pg.evaluate(() => !!tcMap.getSource('chance')));
  await b.close();
})();
