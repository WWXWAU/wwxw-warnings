# iPhone App Store screenshots (6.9-inch, 1290 x 2796) of the app's main screens, with live data
import asyncio, os, sys
from playwright.async_api import async_playwright
OUT = sys.argv[1] if len(sys.argv) > 1 else 'shots'
SHOTS = [('1-rainfall', 'rain', '/rainfall/', 14000), ('2-obs', 'obs', '/obs/', 14000), ('3-alerts', 'alerts', '', 3000),
         ('4-rivers', 'rivers', '/rivers/', 12000), ('5-cyclones', 'tc', '/tc/', 14000), ('6-ripper', 'ripper', '/ripper/', 10000),
         ('7-farm', 'farm', '/ag/', 14000), ('8-home', 'home', '/', 8000)]
async def main():
    os.makedirs(OUT, exist_ok=True)
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path='/usr/bin/google-chrome')
        for name, tab, path, wait in SHOTS:
            pg = await b.new_page(viewport={'width': 430, 'height': 932}, device_scale_factor=3, is_mobile=True, has_touch=True,
                                  user_agent='Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Mobile/15E148')
            pg.on('pageerror', lambda e: print('page error', e))
            await pg.goto('http://127.0.0.1:8000/index.html')
            await pg.wait_for_timeout(1500)
            await pg.evaluate("([t,p])=>showTab(t,p)", [tab, path])
            await pg.wait_for_timeout(wait)
            await pg.screenshot(path=f'{OUT}/{name}.png')
            print('saved', name); await pg.close()
        await b.close()
asyncio.run(main())
