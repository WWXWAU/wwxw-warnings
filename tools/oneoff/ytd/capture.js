// usage: node capture.js stills|full  (serves on :8123 from tools/oneoff/ytd/web)
const { chromium } = require('playwright'); const fs = require('fs');
(async () => {
  const mode = process.argv[2] || 'stills';
  const b = await chromium.launch({ args: ['--use-gl=angle', '--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist'] });
  const p = await b.newPage({ viewport: { width: 1080, height: 1920 } });
  const errs = []; p.on('pageerror', e => errs.push(e.message)); p.on('console', m => { if (m.type() === 'error') errs.push(m.text()); });
  await p.goto('http://localhost:8123/index.html', { waitUntil: 'networkidle' });
  await p.waitForFunction(() => window.READY === true, null, { timeout: 120000 });
  const S = JSON.parse(fs.readFileSync('tools/oneoff/ytd/web/scene.json'));
  fs.mkdirSync('frames', { recursive: true });
  const times = mode === 'stills' ? [2.0, 2.5, 5, 11.4, 15, 19.6, 23, 33] : Array.from({ length: Math.round(S.T * 30) }, (_, i) => i / 30);
  const t0 = Date.now();
  for (let i = 0; i < times.length; i++) {
    await p.evaluate(t => window.setT(t), times[i]);
    await p.screenshot({ path: `frames/${String(i).padStart(5, '0')}.jpg`, type: 'jpeg', quality: 92 });
    if (i % 100 === 0) console.log('frame', i, '/', times.length, ((Date.now() - t0) / 1000).toFixed(0) + 's');
  }
  console.log('errors:', errs.join(' | ')); await b.close();
})();
