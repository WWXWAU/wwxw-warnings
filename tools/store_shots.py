# iPhone App Store screenshots (6.9-inch, 1290 x 2796) of the app's main screens, with live data
import asyncio, os, sys
from playwright.async_api import async_playwright
OUT = sys.argv[1] if len(sys.argv) > 1 else 'shots'
SHOTS = [('1-rainfall', 'rain', '/rainfall/', 14000), ('2-obs', 'obs', '/obs/', 14000), ('3-alerts', 'alerts', '', 3000),
         ('4-rivers', 'rivers', '/rivers/', 12000), ('5-ripper', 'ripper', '/ripper/', 10000),
         ('6-farm', 'farm', '/ag/', 14000), ('7-home', 'home', '/', 8000)]
async def main():
    os.makedirs(OUT, exist_ok=True)
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path='/usr/bin/google-chrome')
        for name, tab, path, wait in SHOTS:
            pg = await b.new_page(viewport={'width': 430, 'height': 932}, device_scale_factor=3, is_mobile=True, has_touch=True,
                                  user_agent='Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Mobile/15E148')
            pg.on('pageerror', lambda e: print('page error', e)); pg.on('requestfailed', lambda r: print('failed', r.url[:90], r.failure) if 'westweather' in r.url else None)
            await pg.goto('http://127.0.0.1:8000/index.html')
            await pg.evaluate("()=>{try{localStorage.setItem('wwxw-ok','1')}catch(e){}}")   # the first-open notice, already accepted
            await pg.reload()
            await pg.wait_for_timeout(1500)
            await pg.evaluate("()=>{PLUS_TABS={};if(window.renderTabs)renderTabs();document.querySelectorAll('#tabs .plus').forEach(function(x){x.remove();});}")   # as on iPhone: no Plus badge
            await pg.evaluate("([t,p])=>showTab(t,p)", [tab, path])
            await pg.wait_for_timeout(wait)
            if tab == 'alerts':
                await pg.evaluate("()=>{var m=document.getElementById('msg');if(m)m.style.display='none';}")   # the website-only note
                try:
                    await pg.get_by_placeholder('WA postcode', exact=False).first.fill('6401'); await pg.get_by_role('button', name='Add').first.click(); await pg.wait_for_timeout(4000)
                    await pg.evaluate("()=>{var m=document.getElementById('msg');if(m)m.style.display='none';window.scrollTo(0,0);}")
                except Exception as e: print('alerts place', e)
            if tab == 'rain':
                done = False
                for fr in pg.frames:   # the rainfall page shows its copy in a frame of its own
                    try:
                        if await fr.locator('#perSel').count(): await fr.locator('#perSel').select_option('weekly'); done = True; break
                    except Exception as e: print('rain period', e)
                print('rain period set', done); await pg.wait_for_timeout(6000)
            if tab == 'farm':
                try:
                    await pg.frame_locator('#web').locator('#layerSel').select_option('et'); await pg.wait_for_timeout(5000)
                except Exception as e: print('farm layer', e)
            print('frame', await pg.evaluate("()=>document.getElementById('web').src"), [f.url[:80] for f in pg.frames])
            print('tab bar', await pg.evaluate("()=>{var t=document.getElementById('tabs').getBoundingClientRect();return [Math.round(t.top),Math.round(t.height),innerHeight]}"))
            await pg.screenshot(path=f'{OUT}/{name}.png')
            print('saved', name); await pg.close()
        await b.close()
asyncio.run(main())
