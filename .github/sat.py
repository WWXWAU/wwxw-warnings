# Sentinel-2 L2A true colour around river gauges: clearest dry-season and flood pictures (Earth Search, AWS open data)
import json, sys, requests, numpy as np, rasterio
from rasterio.windows import from_bounds
from rasterio.enums import Resampling
from pyproj import Transformer
from PIL import Image, ImageDraw, ImageFont
API = 'https://earth-search.aws.element84.com/v1/search'
SITES = [('Fitzroy Crossing', -18.21033, 125.57945), ('Noonkanbah', -18.50843, 124.83974), ('Willare', -17.73615, 123.64621)]
WINDOWS = [('Dry', '2026-08-01', '2026-11-30'), ('Flood', '2023-01-03', '2023-01-25')]
HALF = 6000   # metres either side of the gauge
OUT = 600
def search(lat, lng, a, b):
    r = requests.post(API, json={'collections': ['sentinel-2-l2a'], 'intersects': {'type': 'Point', 'coordinates': [lng, lat]},
                                 'datetime': a + 'T00:00:00Z/' + b + 'T23:59:59Z', 'limit': 100, 'query': {'eo:cloud_cover': {'lt': 80}}}, timeout=60)
    return r.json().get('features', [])
def crop(href, lat, lng, size, resamp=Resampling.bilinear):
    with rasterio.open(href) as src:
        x, y = Transformer.from_crs(4326, src.crs, always_xy=True).transform(lng, lat)
        w = from_bounds(x - HALF, y - HALF, x + HALF, y + HALF, src.transform)
        return src.read(window=w, out_shape=(src.count, size, size), resampling=resamp, boundless=True, fill_value=0)
for name, lat, lng in SITES:
    for lab, a, b in WINDOWS:
        items = search(lat, lng, a, b); best = None
        for it in sorted(items, key=lambda i: i['properties'].get('eo:cloud_cover', 100))[:14]:
            try:
                scl = crop(it['assets']['scl']['href'], lat, lng, 120, Resampling.nearest)[0]
                bad = np.isin(scl, [0, 3, 8, 9, 10]).mean()   # no data, cloud shadow, cloud, cirrus
                if best is None or bad < best[0]: best = (bad, it)
                if bad < 0.02: break
            except Exception as e: print('skip', e)
        if not best: print(name, lab, 'no image'); continue
        bad, it = best
        rgb = crop(it['assets']['visual']['href'], lat, lng, OUT)
        img = Image.fromarray(np.transpose(rgb[:3], (1, 2, 0)).astype('uint8'))
        d = ImageDraw.Draw(img); c = OUT // 2
        d.ellipse([c - 7, c - 7, c + 7, c + 7], outline=(255, 40, 40), width=3)
        day = it['properties']['datetime'][:10]
        d.rectangle([0, OUT - 30, OUT, OUT], fill=(0, 0, 0)); d.text((8, OUT - 24), f'{name} · {lab} · {day} · cloud {bad*100:.0f}% · 12 km wide', fill=(255, 255, 255))
        fn = f"shots/{name.replace(' ', '_')}_{lab}.jpg"; img.save(fn, quality=88)
        print(name, lab, day, 'cloud near gauge', round(bad * 100), '%', it['id'])
