"""Textures for the flyover: height.png (sqrt of rain, WA land only), color.png (rain colours + baked shading,
coast and WA border), from ytd.npz + site/js/basemap.json. usage: make_assets.py DATA_DIR OUT_DIR"""
import json, math, os, sys
import numpy as np
from PIL import Image, ImageDraw, ImageFilter
from scipy import ndimage
D, OUT = sys.argv[1], sys.argv[2]; os.makedirs(OUT, exist_ok=True)
z = np.load(os.path.join(D, 'ytd.npz')); B = z['B'].astype('float64')
NLAT, NLON = B.shape; K = 8
W, H = NLON * K, NLAT * K
lon0, lat0, d = 112.05 - 0.05, -35.95 - 0.05, 0.1   # cell edges
lon1, lat1 = lon0 + NLON * d, lat0 + NLAT * d
Bu = ndimage.zoom(np.clip(B, 0, 4000), K, order=3)
Bu = ndimage.gaussian_filter(Bu, 5)[::-1]   # north up (row 0 = north)
# land mask
bm = json.load(open('site/js/basemap.json'))
def dec(list_):
    out = []
    for e in list_:
        x, y = e[0], e[1]; pts = [(x / bm['s'], y / bm['s'])]
        for i in range(2, len(e), 2): x += e[i]; y += e[i + 1]; pts.append((x / bm['s'], y / bm['s']))
        out.append(pts)
    return out
px = lambda lo, la: ((lo - lon0) / (lon1 - lon0) * W, (lat1 - la) / (lat1 - lat0) * H)
land = Image.new('L', (W, H), 0); dl = ImageDraw.Draw(land)
for r in dec(bm['land']):
    if max(p[0] for p in r) < lon0 - 1 or min(p[0] for p in r) > lon1 + 1 or max(p[1] for p in r) < lat0 - 1 or min(p[1] for p in r) > lat1 + 1: continue
    dl.polygon([px(*p) for p in r], fill=255)
L = np.array(land) > 127
xw = int(px(129.0, 0)[0])
WA = L.copy(); WA[:, xw:] = False
# height
h = np.sqrt(np.clip(Bu, 0, 2500) / 2500.0)
h = np.where(WA, h, 0)
dist = ndimage.distance_transform_edt(WA)
hs = ndimage.gaussian_filter(h, 4) * np.clip(dist / 45.0, 0, 1) ** 0.7   # ramps down to sea level at the coast: no cliffs
Image.fromarray(np.clip(hs * 255, 0, 255).astype('uint8')).save(os.path.join(OUT, 'height.png'))
# colours (mm): tan -> yellow -> green -> teal -> blue -> violet
st = [(0, (150, 112, 74)), (100, (196, 160, 102)), (200, (231, 205, 120)), (300, (190, 214, 112)), (450, (104, 186, 104)),
      (600, (40, 160, 130)), (800, (25, 128, 178)), (1000, (40, 86, 200)), (1300, (106, 64, 200)), (1700, (170, 70, 190))]
xs = [s[0] for s in st]
col = np.stack([np.interp(Bu, xs, [s[1][c] for s in st]) for c in range(3)], 2)
# baked shading from the height
gy, gx = np.gradient(hs * 260)
shade = np.clip(1.0 + (-gx * 0.7 + gy * 0.7) * 0.9, 0.55, 1.45)[..., None]
col = col * shade
ocean = np.array([12, 38, 50], 'float64'); other = np.array([46, 60, 66], 'float64')
img = np.where(WA[..., None], col, np.where(L[..., None], other, ocean))
im = Image.fromarray(np.clip(img, 0, 255).astype('uint8'))
dr = ImageDraw.Draw(im)
for r in dec(bm['land']):
    if max(p[0] for p in r) < lon0 - 1 or min(p[0] for p in r) > lon1 + 1 or max(p[1] for p in r) < lat0 - 1 or min(p[1] for p in r) > lat1 + 1: continue
    dr.line([px(*p) for p in r] + [px(*r[0])], fill=(200, 222, 228), width=2)
x0, y0 = px(129.0, -14.9); x1, y1 = px(129.0, -31.7)
dr.line([(x0, y0), (x1, y1)], fill=(200, 222, 228), width=2)
im.save(os.path.join(OUT, 'color.png'))
json.dump({'lon0': lon0, 'lon1': lon1, 'lat0': lat0, 'lat1': lat1, 'W': W, 'H': H, 'hmax_mm': 2500}, open(os.path.join(OUT, 'geo.json'), 'w'))
# a flat preview for checking
im.resize((W // 4, H // 4)).save(os.path.join(OUT, 'preview.png'))
print('textures', W, H)
