"""Rain map from gauges plus satellite rain in the gaps (smooth, blended 8-40 km from the nearest gauge; 22 Dec)

Satellite rain in the gaps between gauges: a SHADOW TEST map for the morning email only (Tom, 22 Dec 2026).

For the newest complete 9am-to-9am day of NASA IMERG Late (imerg-late.json), every 0.1 degree square of WA that has
no rain gauge within GAP_KM is given the satellite total corrected by the gauges around it, the same way as the
'L-adj' test that scored best (satellite x what the gauges 25-200 km away measured / what the satellite showed at
them, clamped 0-4; dry all round = no rain). Squares near a gauge are left blank: the gauges speak there.
Gauge totals come from the public rain map data (rain-live.json: 'daily', 'd2'... are totals back to 9am N days ago).

Usage: python3 sat/shadowmap.py OUT_DIR rain-live.json   (OUT_DIR holds imerg-late.json; writes sat-shadow.png/.json)
"""
import base64, datetime as dt, gzip, json, math, os, sys
import numpy as np
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
GAP_KM, NEAR_KM, FAR_KM = 25, 25, 200
BLEND_KM = (8, 40)
# How much the raw NASA Late satellite over-reads, by region, measured against real gauges (rainfall SatRain.gs tests,
# 25 days to 21 Dec, 'L-raw' amount ratio: satellite total / gauge total). Used where few or no gauges are near.
RAW_BIAS = {'North': 1.13, 'Interior': 1.53, 'South-west': 1.79, 'South coast': 1.98}
REGIONS = {'North': ['Kimberley', 'Pilbara', 'North Interior'], 'Interior': ['Gascoyne', 'South Interior', 'Goldfields', 'Central West', 'Eucla'],
           'South-west': ['Lower West', 'South West', 'Central Wheat Belt', 'Great Southern'], 'South coast': ['South Coastal', 'South East Coastal']}
FULL_LOCAL = 5   # gauges 25-200 km away needed for the local correction alone; fewer = part regional   # all gauge within 8 km, all satellite beyond 40 km
BANDS = [1, 2, 5, 10, 15, 25, 35, 50, 75, 100, 150, 200]
COLS = ["#a9c9f2", "#6ea6ea", "#3a78d0", "#159a95", "#33bd62", "#9fdc4f", "#f3df3f", "#f6a524", "#e5502a", "#b51c2e", "#7a1f70", "#4a0f45"]
AWST = dt.timezone(dt.timedelta(hours=8))


def rgb(h): return tuple(int(h[i:i + 2], 16) for i in (1, 3, 5))


def col(v):
    c = None
    for b, h in zip(BANDS, COLS):
        if v >= b: c = h
    return c


def main(out, live_path, want=None, daily_path=None):
    S = json.load(open(os.path.join(out, 'imerg-late.json')))
    g = S['grid']; nlat, nlon, d = g['nlat'], g['nlon'], g['d']
    done = sorted(p for p, D in S['days'].items() if D['n'] >= 46)
    if not done: print('No complete Late day yet'); return
    L = json.load(open(live_path)); t = dt.datetime.fromtimestamp(L['t'] / 1000, AWST)
    d0 = (t if t.hour >= 9 else t - dt.timedelta(days=1)).date()   # date of the latest 9am
    key = lambda k: 'daily' if k == 1 else ('weekly' if k == 7 else 'd%d' % k)
    days = None
    if want and '..' in want:   # a run of days, e.g. 2026-12-16..2026-12-20: totals over all of them
        a0, a1 = want.split('..'); days = [p for p in done if a0 <= p <= a1]
        if not days: print('No complete days in', want); return
        k, k2 = (d0 - dt.date.fromisoformat(days[0])).days, (d0 - dt.date.fromisoformat(days[-1])).days
        if not daily_path and (k > 6 or k2 < 1): print('Too far back for the gauge data'); return
        period = days[0]
    else:
        period = None
        for p in reversed(done):
            if want and p != want: continue
            k = (d0 - dt.date.fromisoformat(p)).days
            if 1 <= k <= 6 or (daily_path and want): period = p; break
        if not period: print('Newest complete satellite day is too old for the gauge data'); return
        k = k2 = (d0 - dt.date.fromisoformat(period)).days; days = [period]
    gauges = []
    if daily_path:   # the rainfall project's daily record ({end-day date: {gauge key: mm}}), positions from rain-live.json
        DR = json.load(open(daily_path)); pos = {x['k']: x for x in L['points'] if x.get('k') and x.get('lat') is not None}
        rows = [DR.get((dt.date.fromisoformat(p) + dt.timedelta(days=1)).isoformat()) for p in days]
        if any(r is None for r in rows): print('Gauge record missing for', days); return
        for kk in rows[0]:
            if kk not in pos or any(r.get(kk) is None for r in rows): continue
            gauges.append((pos[kk]['lat'], pos[kk]['lng'], round(sum(r[kk] for r in rows), 1), pos[kk].get('name', '')))
    else:
        for x in L['points']:
            a, b = x.get(key(k + 1)), x.get(key(k2))
            if a is None or b is None or x.get('lat') is None: continue
            gauges.append((x['lat'], x['lng'], max(0.0, round(a - b, 1)), x.get('name', '')))
    if len(gauges) < 100: print('Too few gauges:', len(gauges)); return
    sat = sum(np.frombuffer(gzip.decompress(base64.b64decode(S['days'][p]['v'])), dtype='<u2').astype(np.float32).reshape(nlat, nlon) / 10 for p in days)   # rows south to north
    glat = g['lat0'] + d * np.arange(nlat); glon = g['lon0'] + d * np.arange(nlon)
    G = np.array([[a, b, v] for a, b, v, _ in gauges], dtype=np.float64)
    gi = np.clip(np.round((G[:, 0] - g['lat0']) / d).astype(int), 0, nlat - 1); gj = np.clip(np.round((G[:, 1] - g['lon0']) / d).astype(int), 0, nlon - 1)
    gs = sat[gi, gj].astype(np.float64)                                            # the satellite at each gauge

    # WA land mask from the district outlines
    D = json.load(open(os.path.join(ROOT, 'data', 'districts.json')))
    m = Image.new('L', (nlon, nlat), 0); md = ImageDraw.Draw(m)
    rnames = list(RAW_BIAS)
    for dist in D['districts']:
        rg = next((r for r in REGIONS if dist['name'] in REGIONS[r]), 'Interior')
        for ring in dist['rings']:
            md.polygon([((lo - g['lon0']) / d, (la - g['lat0']) / d) for lo, la in ring], fill=1 + rnames.index(rg))
    reg = np.array(m); land = reg > 0
    bias = np.array([1.0] + [RAW_BIAS[r] for r in rnames])[reg]   # per square

    est = np.full((nlat, nlon), np.nan, dtype=np.float32)     # satellite only, gaps only (for the numbers)
    full = np.full((nlat, nlon), np.nan, dtype=np.float32)    # gauges near gauges, satellite in the gaps, blended
    coslat = np.cos(np.radians(G[:, 0]))
    for i in range(nlat):
        row = land[i]
        if not row.any(): continue
        js = np.nonzero(row)[0]
        dy = (glat[i] - G[:, 0])[None, :] * 111.0
        dx = (glon[js][:, None] - G[None, :, 1]) * 111.0 * coslat[None, :]
        km = np.sqrt(dx * dx + dy * dy)                                             # squares x gauges
        dmin = km.min(axis=1); gap = dmin > GAP_KM
        near = (km >= NEAR_KM) & (km <= FAR_KM)
        sg = (near * G[None, :, 2]).sum(axis=1); ss = (near * gs[None, :]).sum(axis=1); nn = near.sum(axis=1)
        s = sat[i, js].astype(np.float64)
        f = np.where(ss >= 0.5, np.clip(sg / np.maximum(ss, 1e-6), 0, 4), np.where(sg < 0.5, 0.0, 1.0))
        prior = s / bias[i, js]                                                        # regional correction (tested)
        wl = np.minimum(nn / FULL_LOCAL, 1.0)                                           # trust in the local correction
        e = wl * (s * f) + (1 - wl) * prior
        est[i, js[gap]] = e[gap]
        wk = np.where(km <= BLEND_KM[1] * 1.5, 1.0 / (km * km + 25.0), 0.0)          # gauges: inverse distance
        sw = wk.sum(axis=1); idw = np.where(sw > 0, (wk * G[None, :, 2]).sum(axis=1) / np.maximum(sw, 1e-12), 0.0)
        ws = np.clip((dmin - BLEND_KM[0]) / (BLEND_KM[1] - BLEND_KM[0]), 0, 1)       # 0 at a gauge, 1 well away
        full[i, js] = (1 - ws) * idw + ws * e

    # ---- picture
    W = 900; lon0, lon1, lat1, lat0 = 112.6, 129.4, -13.4, -35.4
    def merc(la): return math.log(math.tan(math.pi / 4 + math.radians(la) / 2))
    kx = W / (lon1 - lon0); y0 = merc(lat1); ky = kx * 180 / math.pi
    top = 92; H = int((y0 - merc(lat0)) * ky) + top + 120
    P = lambda lo, la: ((lo - lon0) * kx, top + (y0 - merc(la)) * ky)
    img = Image.new('RGB', (W, H), (234, 242, 246)); dr = ImageDraw.Draw(img, 'RGBA')
    st = json.load(open(os.path.join(ROOT, 'wxvideo', 'aus_states.json')))
    for nm, geom in st.items():
        polys = geom['coordinates'] if geom['type'] == 'MultiPolygon' else [geom['coordinates']]
        for poly in polys:
            dr.polygon([P(lo, la) for lo, la in poly[0]], fill=(250, 250, 247) if nm == 'Western Australia' else (238, 238, 234))
    # smooth: soften the 10 km squares (normalised Gaussian, land only), then sample every pixel between squares
    m = (~np.isnan(full)).astype(np.float64); v = np.nan_to_num(full).astype(np.float64)
    k1 = np.exp(-0.5 * (np.arange(-3, 4) / 1.1) ** 2); k1 /= k1.sum()
    def blur(a):
        a = np.apply_along_axis(lambda r: np.convolve(r, k1, mode='same'), 1, a)
        return np.apply_along_axis(lambda c: np.convolve(c, k1, mode='same'), 0, a)
    sm = blur(v * m) / np.maximum(blur(m), 1e-6)
    xs = np.arange(W) + 0.5; ys = np.arange(top, H - 120) + 0.5
    lon_px = lon0 + xs / kx; lat_px = np.degrees(2 * np.arctan(np.exp(y0 - (ys - top) / ky)) - math.pi / 2)
    fi = np.clip((lat_px - g['lat0']) / d, 0, nlat - 1.001); fj = np.clip((lon_px - g['lon0']) / d, 0, nlon - 1.001)
    i0 = fi.astype(int); j0 = fj.astype(int); ti = (fi - i0)[:, None]; tj = (fj - j0)[None, :]
    val = (sm[i0][:, j0] * (1 - ti) * (1 - tj) + sm[i0 + 1][:, j0] * ti * (1 - tj) + sm[i0][:, j0 + 1] * (1 - ti) * tj + sm[i0 + 1][:, j0 + 1] * ti * tj)
    lm = Image.new('L', (W, H), 0); ld = ImageDraw.Draw(lm)
    for dist in D['districts']:
        for ring in dist['rings']: ld.polygon([P(lo, la) for lo, la in ring], fill=255)
    lmask = np.array(lm)[top:H - 120] > 0
    lay = np.zeros((len(ys), W, 4), np.uint8)
    for bnd, h in zip(BANDS, COLS):
        sel = (val >= bnd) & lmask; lay[sel] = rgb(h) + (225,)
    ov = Image.new('RGBA', (W, H), (0, 0, 0, 0)); ov.paste(Image.fromarray(lay, 'RGBA'), (0, top))
    img.paste(ov, (0, 0), ov); dr = ImageDraw.Draw(img, 'RGBA')
    for dist in D['districts']:
        for ring in dist['rings']:
            dr.line([P(lo, la) for lo, la in ring] + [P(*ring[0])], fill=(150, 166, 174, 255), width=1)
    wa = st['Western Australia']; wpolys = wa['coordinates'] if wa['type'] == 'MultiPolygon' else [wa['coordinates']]
    for poly in wpolys:
        if len(poly[0]) > 40: dr.line([P(lo, la) for lo, la in poly[0]], fill=(110, 128, 136, 255), width=2)
    for a, b, v, _ in gauges:   # gauges: small dots, coloured by their own total (white = under 1 mm)
        x, y = P(b, a); c = col(v); dr.ellipse([x - 2.6, y - 2.6, x + 2.6, y + 2.6], fill=rgb(c) if c else (255, 255, 255), outline=(60, 70, 76))
    fp = os.path.join(ROOT, 'wxvideo', 'Lexend.ttf')
    F = lambda s: ImageFont.truetype(fp, s) if os.path.exists(fp) else ImageFont.load_default()
    p0 = dt.date.fromisoformat(period); p1 = dt.date.fromisoformat(days[-1]) + dt.timedelta(days=1)
    dr.text((18, 14), ('Rain: gauges + satellite in the gaps (shadow test)' if len(days) == 1 else '%d-day rain: gauges + satellite in the gaps (shadow test)' % len(days)), font=F(26), fill=(20, 40, 48))
    dr.text((18, 50), '9am %s to 9am %s · gauges, plus NASA satellite (corrected) where there are none' % (p0.strftime('%a %-d %b'), p1.strftime('%a %-d %b')), font=F(14), fill=(80, 96, 104))
    # top gap estimates with the nearest town
    towns = json.load(open(os.path.join(ROOT, 'wxvideo', 'towns.json')))   # the 100 main towns
    T = [(x['lat'], x['lng'], x['n']) for x in towns]
    tops, used = [], []
    order = np.argsort(np.nan_to_num(est, nan=-1).ravel())[::-1]
    for idx in order[:4000]:
        i, j = divmod(int(idx), nlon); v = float(est[i, j])
        if not (v >= 5 * len(days)) or any(abs(glat[i] - a) < 1 and abs(glon[j] - b) < 1 for a, b in used): continue
        used.append((glat[i], glon[j]))
        nearest = min(T, key=lambda t: (t[0] - glat[i]) ** 2 + ((t[1] - glon[j]) * math.cos(math.radians(glat[i]))) ** 2) if T else None
        where = ''
        if nearest:
            kmn = 111 * math.hypot(nearest[0] - glat[i], (nearest[1] - glon[j]) * math.cos(math.radians(glat[i])))
            brg = math.degrees(math.atan2((glon[j] - nearest[1]) * math.cos(math.radians(glat[i])), glat[i] - nearest[0])) % 360
            where = '%d km %s of %s' % (round(kmn / 5) * 5, ['N', 'NE', 'E', 'SE', 'S', 'SW', 'W', 'NW'][int((brg + 22.5) // 45) % 8], nearest[2])
        tops.append({'mm': round(v), 'lat': round(float(glat[i]), 2), 'lng': round(float(glon[j]), 2), 'where': where})
        if len(tops) == 5: break
    # legend
    ly = H - 104; x = 18
    dr.text((x, ly), 'mm', font=F(13), fill=(80, 96, 104)); x += 34
    for b, h in zip(BANDS, COLS):
        dr.rectangle([x, ly + 2, x + 40, ly + 16], fill=rgb(h)); dr.text((x + 2, ly + 19), str(b), font=F(12), fill=(80, 96, 104)); x += 42
    dr.text((18, ly + 44), 'Dots = gauges. Near gauges: the gauges. Away: satellite corrected by nearby gauges, or by its tested regional bias. Not on the website.', font=F(13), fill=(80, 96, 104))
    wet = int(np.nansum(est >= 1)); gapn = int(np.sum(~np.isnan(est)))
    dr.text((18, ly + 66), '%d gauges · %d of %d gap squares (about 10 km) at 1 mm+' % (len(gauges), wet, gapn), font=F(13), fill=(80, 96, 104))
    img.save(os.path.join(out, 'sat-shadow.png' if not want else 'sat-shadow-%s.png' % (period if len(days) == 1 else period + '-%dd' % len(days))))
    json.dump({'period': period, 'made': dt.datetime.now(AWST).isoformat(timespec='minutes'), 'gauges': len(gauges), 'gap': gapn, 'wet': wet, 'top': tops},
              open(os.path.join(out, 'sat-shadow.json' if not want else 'sat-shadow-%s.json' % (period if len(days) == 1 else period + '-%dd' % len(days))), 'w'), separators=(',', ':'))
    print('Shadow map', period, len(gauges), 'gauges,', wet, '/', gapn, 'gap squares wet; top', tops[:3])


if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else None, sys.argv[4] if len(sys.argv) > 4 else None)   # optional period (yyyy-mm-dd), for looking back
