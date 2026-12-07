"""Find BoM's yellow warning area in a warning image and convert it to lng/lat (auto-calibrated against the WA coast)."""
import io, math, json
import numpy as np
from PIL import Image, ImageDraw
from shapely.geometry import box, Polygon
from shapely.ops import unary_union

def mercy(lat):
    return np.log(np.tan(np.pi / 4 + np.radians(lat) / 2))

def wa_raster(wa_rings, step=0.05):
    # land mask of WA on a lng/lat grid (112..130, -36..-13)
    W, H = int((130 - 112) / step), int((36 - 13) / step)
    im = Image.new('L', (W, H), 0); d = ImageDraw.Draw(im)
    for r in wa_rings:
        d.polygon([((x - 112) / step, (-13 - y) / step) for x, y in r], fill=1)
    return np.array(im, dtype=bool), step

def calibrate(rgb, wa_rings):
    """Find px-per-degree (s), lng at x=0 (L0) and Mercator y at row 0 (M0) that best match the image's sea/land to WA."""
    a = rgb.astype(int); R, G, B = a[..., 0], a[..., 1], a[..., 2]
    sea = (B > R + 12) & (B > 200)                         # BoM's light-blue sea
    land = (R > 235) & (G > 225) & (B < 235) & (B > 150)   # BoM's cream land
    known = sea | land
    land_r, st = wa_raster(wa_rings)
    ys, xs = np.nonzero(known[::3, ::3]); ys = ys * 3; xs = xs * 3; obs = land[ys, xs]
    def score(s, L0, M0):
        lng = L0 + xs / s
        lat = np.degrees(2 * np.arctan(np.exp(M0 - ys / (s * 180 / np.pi))) - np.pi / 2)
        ok = (lng > 112.05) & (lng < 128.9) & (lat > -35.95) & (lat < -13.05)   # compare inside WA's longitudes only
        if ok.sum() < 2000: return -1
        gi = ((lng[ok] - 112) / st).astype(int); gj = ((-13 - lat[ok]) / st).astype(int)
        return (land_r[gj, gi] == obs[ok]).mean()
    best = (-1, None)
    for s in np.arange(20, 70, 2.0):                     # coarse search
        for L0 in np.arange(100, 122, 0.5):
            for lat0 in np.arange(-8, -30, -0.5):
                v = score(s, L0, mercy(lat0))
                if v > best[0]: best = (v, (s, L0, lat0))
    s, L0, lat0 = best[1]
    for step in (0.5, 0.15, 0.05):                       # refine
        cand = [(s + i * step * 2, L0 + j * step, lat0 + k * step) for i in (-1, 0, 1) for j in (-2, -1, 0, 1, 2) for k in (-2, -1, 0, 1, 2)]
        for c in cand:
            v = score(c[0], c[1], mercy(c[2]))
            if v > best[0]: best = (v, c)
        s, L0, lat0 = best[1]
    return {'s': s, 'L0': L0, 'M0': float(mercy(lat0)), 'fit': round(best[0], 4)}

FRAMES = None
def cached_calibration(rgb, wa_rings, path=None):
    """Work out an image frame's calibration once, then reuse it (keyed by the frame's sea/land pattern)."""
    import hashlib, os
    global FRAMES
    path = path or os.path.join(os.path.dirname(os.path.abspath(__file__)), 'data', 'frames.json')
    if FRAMES is None:
        FRAMES = json.load(open(path)) if os.path.exists(path) else {}
    a = rgb.astype(int)
    sea = ((a[..., 2] > a[..., 0] + 12) & (a[..., 2] > 200))[::10, ::10]
    key = str(rgb.shape[1]) + 'x' + str(rgb.shape[0]) + ':' + hashlib.md5(np.packbits(sea).tobytes()).hexdigest()[:16]
    if key in FRAMES:
        return FRAMES[key]
    for k, c in FRAMES.items():                      # nearly the same frame (labels/yellow differ): reuse
        if k.split(':')[0] == key.split(':')[0] and 'sea' in c:
            other = np.unpackbits(np.array(c['sea'], dtype=np.uint8))[:sea.size].reshape(sea.shape).astype(bool)
            if (other == sea).mean() > 0.985:
                return c
    cal = calibrate(rgb, wa_rings)
    cal = {k: float(v) for k, v in cal.items()}
    cal['sea'] = np.packbits(sea).tolist()
    FRAMES[key] = cal
    json.dump(FRAMES, open(path, 'w'))
    return cal

def yellow_area(png_bytes, wa_rings):
    rgb = np.array(Image.open(io.BytesIO(png_bytes)).convert('RGB'))
    H, W, _ = rgb.shape
    a = rgb.astype(int)
    yel = (a[..., 0] > 225) & (a[..., 1] > 185) & (a[..., 1] < 235) & (a[..., 2] < 90)
    cal = cached_calibration(rgb, wa_rings)
    if cal['fit'] < 0.93: return None, cal
    # connected yellow regions; drop the legend swatch (a filled rectangle in the bottom-left corner)
    lab = np.zeros(yel.shape, int); n = 0; regions = []
    for y0, x0 in zip(*np.nonzero(yel)):
        if lab[y0, x0]: continue
        n += 1; st = [(y0, x0)]; lab[y0, x0] = n; pix = []
        while st:
            y, x = st.pop(); pix.append((y, x))
            for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                yy, xx = y + dy, x + dx
                if 0 <= yy < H and 0 <= xx < W and yel[yy, xx] and not lab[yy, xx]:
                    lab[yy, xx] = n; st.append((yy, xx))
        ys = [p[0] for p in pix]; xs = [p[1] for p in pix]
        fill = len(pix) / ((max(ys) - min(ys) + 1) * (max(xs) - min(xs) + 1))
        if min(ys) > H * 0.88 and max(xs) < W * 0.3 and fill > 0.9: continue     # legend swatch
        if len(pix) < 30: continue
        regions.append(pix)
    if not regions: return None, cal
    s, L0, M0 = cal['s'], cal['L0'], cal['M0']
    def ll(x, y):
        return (L0 + x / s, math.degrees(2 * math.atan(math.exp(M0 - y / (s * 180 / math.pi))) - math.pi / 2))
    polys = []
    for pix in regions:
        rows = {}
        for y, x in pix: rows.setdefault(y, []).append(x)
        boxes = []
        for y, xl in rows.items():                       # one box per run of pixels in each row
            xl.sort(); a0 = xl[0]; prev = a0
            for x in xl[1:] + [None]:
                if x is None or x != prev + 1:
                    boxes.append(box(a0, y, prev + 1, y + 1)); a0 = x
                if x is not None: prev = x
        g = unary_union(boxes).buffer(1.5).buffer(-1.5)  # close the gaps left by labels on top of the yellow
        for p in (g.geoms if g.geom_type == 'MultiPolygon' else [g]):
            polys.append(Polygon([ll(x, y) for x, y in p.exterior.coords]))
    return unary_union(polys), cal


# ---------------------------------------------------------------- the Perth thunderstorm tracker map (IDW21047)
# The Perth-area warning (IDW21035) comes with its own zoomed map: the warning area (yellow), each severe storm now
# (red), its immediate threat over the next hour (orange hatching) and its track (dark red arrow, with arcs for the
# 60-minute forecast). The frame is fixed, so its position was worked out once (7 Dec 2026, from the 2:42 pm map:
# town dots within ~5 px) rather than searched for each time; the search range for the state maps doesn't reach this zoom.
PERTH_CAL = {'s': 378.0, 'L0': 114.92625, 'M0': -0.57277, 'fit': 0.982}


def _ll(cal, x, y):
    s, L0, M0 = cal['s'], cal['L0'], cal['M0']
    return (L0 + x / s, math.degrees(2 * math.atan(math.exp(M0 - y / (s * 180 / math.pi))) - math.pi / 2))


def _mask_poly(mask, cal, close=1.5):
    """A pixel mask -> a lng/lat (Multi)Polygon, or None."""
    boxes = []
    for y in range(mask.shape[0]):
        xs = np.nonzero(mask[y])[0]
        if not xs.size: continue
        a0 = prev = xs[0]
        for x in list(xs[1:]) + [None]:
            if x is None or x != prev + 1:
                boxes.append(box(a0, y, prev + 1, y + 1))
                if x is not None: a0 = x
            if x is not None: prev = x
    if not boxes: return None
    g = unary_union(boxes).buffer(close).buffer(-close)
    out = []
    for p in (g.geoms if g.geom_type == 'MultiPolygon' else [g]):
        if p.area < 40: continue
        out.append(Polygon([_ll(cal, x, y) for x, y in p.exterior.coords]))
    return unary_union(out) if out else None


def perth_storms(png_bytes, cal=None):
    """The Perth tracker map -> {'area', 'cells', 'threat'} as lng/lat geometries and 'tracks': one per red storm,
    {'now': [lng, lat], 'to': [lng, lat] (the arrow tip, about 60 min ahead), 'heading', 'kmh'}."""
    cal = cal or PERTH_CAL
    rgb = np.array(Image.open(io.BytesIO(png_bytes)).convert('RGB'))
    H, W, _ = rgb.shape
    a = rgb.astype(int); R, G, B = a[..., 0], a[..., 1], a[..., 2]
    body = np.zeros((H, W), bool); body[:int(H * 0.935), :] = True             # the legend bar along the bottom is left out
    body[:int(H * 0.06), int(W * 0.65):] = False                                 # the issued/valid box, top right
    red = (R > 205) & (G < 70) & (B < 70) & body                                 # severe storm now (filled bright red; the track's arcs are darker)
    dark = (R > 110) & (R < 200) & (G < 40) & (B < 40) & body                    # track arrow and forecast arcs
    orange = (R > 225) & (G > 110) & (G < 190) & (B < 90) & body                 # immediate threat (orange hatching)
    yel = (R > 225) & (G > 185) & (G < 235) & (B < 90) & body                    # warning area
    out = {'area': _mask_poly(yel | orange | red | dark, cal, 2.5), 'threat': _mask_poly(orange, cal, 4), 'cells': None, 'tracks': []}
    try:
        from scipy import ndimage as nd
        lab, n = nd.label(nd.binary_closing(red, structure=np.ones((19, 19)), iterations=1) | red)   # town names printed across a storm split it: join the pieces first
    except Exception:   # noqa: BLE001  (scipy missing: one cell from all the red)
        lab, n = red.astype(int), 1
    cells = []
    dy_, dx_ = np.nonzero(dark)
    for i in range(1, n + 1):
        m = lab == i
        ys_, xs_ = np.nonzero(m)
        if m.sum() < 150 or m.sum() < 0.45 * (np.ptp(ys_) + 1) * (np.ptp(xs_) + 1): continue   # a storm is a filled blob, not a thin arc
        cp = _mask_poly(m, cal, 7)
        cells.append(cp.convex_hull if cp is not None else None)   # the Bureau's storms are rounded shapes: town names printed across one leave notches, so its outline is rounded off
        cy, cx = [float(v.mean()) for v in np.nonzero(m)]
        if dx_.size:   # the arrow tip: the dark-red pixel farthest from this storm (within ~150 px)
            d2 = (dx_ - cx) ** 2 + (dy_ - cy) ** 2; ok = d2 < 150 ** 2
            if ok.any():
                k = np.argmax(np.where(ok, d2, -1)); tx, ty = float(dx_[k]), float(dy_[k])
                p0, p1 = _ll(cal, cx, cy), _ll(cal, tx, ty)
                km = math.hypot((p1[0] - p0[0]) * 111.32 * math.cos(math.radians(p0[1])), (p1[1] - p0[1]) * 110.57)
                brg = (math.degrees(math.atan2((p1[0] - p0[0]) * math.cos(math.radians(p0[1])), p1[1] - p0[1])) + 360) % 360
                names = ['north', 'north-northeast', 'northeast', 'east-northeast', 'east', 'east-southeast', 'southeast', 'south-southeast',
                         'south', 'south-southwest', 'southwest', 'west-southwest', 'west', 'west-northwest', 'northwest', 'north-northwest']
                out['tracks'].append({'now': [round(p0[0], 3), round(p0[1], 3)], 'to': [round(p1[0], 3), round(p1[1], 3)],
                                      'heading': names[int((brg + 11.25) // 22.5) % 16], 'kmh': int(round(km / 5.0) * 5)})
    cells = [c for c in cells if c is not None]
    out['cells'] = unary_union(cells) if cells else None
    # The next hour as a cyclone-style cone (Tom, 7 Dec: "clean crisp with a cyclone type warning cone"): circles along
    # each storm's track, from the storm's own size now to wider at the arrow tip (~60 min), joined smoothly. Worked
    # in a local frame (longitude scaled by cos(latitude)) so the circles are round on the ground.
    from shapely.geometry import Point
    from shapely import affinity
    cones = []
    cell_list = [c for c in cells if c is not None]
    for t in out['tracks']:
        c0 = math.cos(math.radians(t['now'][1]))
        (x0, y0), (x1, y1) = (t['now'][0] * c0, t['now'][1]), (t['to'][0] * c0, t['to'][1])
        L = math.hypot(x1 - x0, y1 - y0)
        near = [c for c in cell_list if c.distance(Point(t['now'])) < 0.05]
        r0 = max(0.03, math.sqrt(affinity.scale(near[0], c0, 1, origin=(0, 0)).area / math.pi)) if near else 0.04
        r1 = r0 + 0.22 * L   # opens out gently, like a cyclone track's cone
        circ = [Point(x0 + (x1 - x0) * f, y0 + (y1 - y0) * f).buffer(r0 + (r1 - r0) * f, 32) for f in [i / 10 for i in range(11)]]
        cone = unary_union([unary_union([circ[i], circ[i + 1]]).convex_hull for i in range(10)])
        cones.append(affinity.scale(cone, 1 / c0, 1, origin=(0, 0)))
        t['mid'] = [round(t['now'][0] + (t['to'][0] - t['now'][0]) / 2, 3), round(t['now'][1] + (t['to'][1] - t['now'][1]) / 2, 3)]   # ~30 min
    out['zone'] = unary_union(cones) if cones else None
    return out
