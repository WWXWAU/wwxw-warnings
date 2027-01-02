const { chromium } = require('playwright');
(async () => {
  const b = await chromium.launch({ args: ['--use-gl=swiftshader', '--enable-unsafe-swiftshader'] });
  const geo = { latitude: -31.90, longitude: 115.87 };   // Inglewood-ish
  const res = [];
  async function run(name, url, framed) {
    const ctx = await b.newContext({ viewport: { width: 420, height: 860 }, geolocation: geo, permissions: ['geolocation'] });
    const pg = await ctx.newPage();
    let target = pg;
    try {
      if (framed) {
        // a stand-in for the app: hosts the page in a frame and answers { wwxwLoc } like the real app does
        await pg.goto('http://localhost:8123/loctest/app.html?u=' + encodeURIComponent(url), { waitUntil: 'load' });
        await pg.waitForTimeout(3000);
        target = pg.frames().find(f => f.url().includes(url.split('?')[0].replace('http://localhost:8123', ''))) || pg.frames()[1];
      } else await pg.goto(url, { waitUntil: 'load', timeout: 60000 });
      // Apps Script maps sit two frames deeper
      const deep = async () => { for (const f of pg.frames()) { try { if (await f.$('.wwxw-loc-btn')) return f; } catch (e) {} } return null; };
      let f = null; for (let i = 0; i < 60 && !f; i++) { await pg.waitForTimeout(1000); f = await deep(); }
      if (!f) { res.push(name + ': NO BUTTON'); await pg.screenshot({ path: 'shots/' + name + '.png' }); await ctx.close(); return; }
      await f.click('.wwxw-loc-btn');
      let dot = null; for (let i = 0; i < 20 && !dot; i++) { await pg.waitForTimeout(700); dot = await f.$('.wwxw-loc-dot'); }
      await pg.waitForTimeout(1800);
      const asked = await pg.evaluate(() => window.__asked || 0).catch(() => 0);
      res.push(name + ': button ok, dot ' + (dot ? 'SHOWN' : 'MISSING') + (framed ? ', app asked ' + asked + 'x' : ''));
      await pg.screenshot({ path: 'shots/' + name + '.png' });
    } catch (e) { res.push(name + ': ERROR ' + e.message.split('\n')[0]); }
    await ctx.close();
  }
  const S = 'http://localhost:8123';
  await run('rivers-web', S + '/rivers/', false);
  await run('farm-web', S + '/ag/', false);
  await run('rivers-app', S + '/rivers/?app=1', true);
  await run('rain-web', S + '/rainfall/', false);
  await run('rain-app', S + '/rainfall/?app=1', true);
  await run('obs-app', S + '/obs/?app=1', true);
  await run('cyc-web', S + '/cyclones/', false);
  console.log(res.join('\n'));
  await b.close();
})();
