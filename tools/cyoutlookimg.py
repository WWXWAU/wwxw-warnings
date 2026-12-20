"""Shareable map of the cyclone outlook (14 Dec 2026, Tom): the chance of a tropical low or cyclone passing within 300 km,
days 1-7 and days 8-15, from our blended outlook (ECMWF, AIFS, GFS, Canadian and US Navy ensembles plus Google DeepMind's
experimental model; chances only, no tracks). Branded like the warning images, 1080 x 1080, for Facebook posts.

python tools/cyoutlookimg.py grid.json ne_50m_land.geojson outdir
  grid.json from the outlook web app (?page=snapjson&kind=cygrid); writes outdir/cy-outlook-days1-7.png and -days8-15.png
"""
import base64
import datetime as dt
import json
import math
import os
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
ASSETS = os.path.join(HERE, '..', 'wxvideo')
SZ = 1080
HEAD, LEG, CAP = 150, 64, 190          # header, legend strip, caption box heights
MAP_H = SZ - HEAD - LEG - CAP
LON0, LON1, LAT_TOP = 100.0, 160.0, -3.0
INK = (18, 35, 43)
MUTED = (96, 118, 126)
OCEAN, LAND, OTHER, COAST, STATE = (214, 228, 233), (250, 248, 243), (236, 238, 236), (70, 88, 96), (178, 186, 188)
# the site's chance colours (cyclones.gs CYP_STOPS), one per band
STOPS = [(5, (222, 244, 240)), (15, (170, 226, 218)), (25, (104, 200, 196)), (35, (44, 163, 172)), (45, (24, 124, 150)),
         (55, (44, 92, 160)), (65, (88, 70, 168)), (75, (136, 58, 160)), (88, (190, 48, 128)), (100, (226, 56, 92))]
BANDS = [(5, 10), (10, 20), (20, 30), (30, 40), (40, 50), (50, 60), (60, 70), (70, 80), (80, 90), (90, 101)]
TOWNS = [('Perth', -31.95, 115.86), ('Exmouth', -21.93, 114.13), ('Port Hedland', -20.31, 118.6), ('Broome', -17.96, 122.24),
         ('Karratha', -20.74, 116.85), ('Onslow', -21.64, 115.11), ('Carnarvon', -24.88, 113.66), ('Derby', -17.3, 123.63), ('Wyndham', -15.49, 128.12),
         ('Kalumburu', -14.29, 126.64), ('Katherine', -14.47, 132.26), ('Nhulunbuy', -12.18, 136.78), ('Fitzroy Crossing', -18.19, 125.56),
         ('Newman', -23.36, 119.73), ('Christmas Island', -10.49, 105.64), ('Geraldton', -28.78, 114.61),
         ('Kununurra', -15.77, 128.74), ('Darwin', -12.46, 130.84), ('Weipa', -12.63, 141.86), ('Cairns', -16.92, 145.77),
         ('Townsville', -19.26, 146.82), ('Alice Springs', -23.7, 133.88), ('Port Moresby', -9.44, 147.18)]


def font(wt, size):
    f = ImageFont.truetype(os.path.join(ASSETS, 'Lexend.ttf'), size)
    try:
        f.set_variation_by_axes([wt])
    except Exception:  # noqa: BLE001
        pass
    return f


merc = lambda la: math.log(math.tan(math.pi / 4 + math.radians(la) / 2))
KX = SZ / (LON1 - LON0)                       # px per degree of longitude
KY = KX * 180 / math.pi                       # px per Mercator radian (same scale)
Y_TOP = merc(LAT_TOP)
# 14 Dec (Tom): the same map cropped to an area: [key, name, west, east, top latitude]
AREAS = [('aus', 'Northern Australia', 100.0, 160.0, -3.0), ('wa', 'Western Australia', 104.0, 132.0, -7.0),
         ('kimtop', 'Kimberley & Top End', 117.0, 143.0, -7.5), ('pilgas', 'Pilbara & Gascoyne', 106.0, 126.0, -13.0)]


def set_view(lon0, lon1, lat_top):
    global LON0, LON1, LAT_TOP, KX, KY, Y_TOP
    LON0, LON1, LAT_TOP = lon0, lon1, lat_top
    KX = SZ / (LON1 - LON0); KY = KX * 180 / math.pi; Y_TOP = merc(LAT_TOP)


def px(lo, la):
    return (lo - LON0) * KX, (Y_TOP - merc(la)) * KY


def colour(p):
    for i in range(1, len(STOPS)):
        if p <= STOPS[i][0]:
            a, b = STOPS[i - 1], STOPS[i]
            f = (p - a[0]) / (b[0] - a[0])
            return tuple(round(a[1][k] + f * (b[1][k] - a[1][k])) for k in range(3))
    return STOPS[-1][1]


def decode(g):
    raw = base64.b64decode(g['d'])
    vals = np.zeros(g['W'] * g['H'], np.float32)
    j = 0
    for i in range(0, len(raw) - 1, 2):
        v, n = raw[i], raw[i + 1]
        vals[j:j + n] = v
        j += n
    return vals.reshape(g['H'], g['W'])


def chance_raster(g, W, H, k=1):
    """The grid's % at every map pixel (bilinear), smoothed a little so the band edges are clean."""
    v = decode(g)
    xs = (np.arange(W * k) + 0.5) / k
    ys = (np.arange(H * k) + 0.5) / k
    lon = LON0 + xs / KX
    my = Y_TOP - ys / KY
    c = (lon - g['w']) / g['res'] - 0.5
    r = (g['yN'] - my) / g['dy'] - 0.5
    C, R = np.meshgrid(c, r)
    c0 = np.clip(np.floor(C).astype(int), 0, g['W'] - 2); r0 = np.clip(np.floor(R).astype(int), 0, g['H'] - 2)
    fc = np.clip(C - c0, 0, 1); fr = np.clip(R - r0, 0, 1)
    out = (v[r0, c0] * (1 - fc) * (1 - fr) + v[r0, c0 + 1] * fc * (1 - fr) + v[r0 + 1, c0] * (1 - fc) * fr + v[r0 + 1, c0 + 1] * fc * fr)
    outside = (C < -0.5) | (C > g['W'] - 0.5) | (R < -0.5) | (R > g['H'] - 0.5)
    out[outside] = 0
    im = Image.fromarray(np.clip(out * 2.5, 0, 255).astype(np.uint8), 'L').filter(ImageFilter.GaussianBlur(max(1.6, 0.6 * g['res'] * KX) * k))   # blur works on 8-bit; about a third of a grid cell
    return np.array(im).astype(np.float32) / 2.5


def polys(geo):
    for f in geo['features'] if 'features' in geo else [geo]:
        gm = f.get('geometry', f)
        cs = gm['coordinates'] if gm['type'] == 'MultiPolygon' else [gm['coordinates']]
        for poly in cs:
            yield poly


def draw_map(g, land, states, k=2):
    W, H = SZ * k, MAP_H * k
    base = Image.new('RGB', (W, H), OCEAN)
    d = ImageDraw.Draw(base)
    pk = lambda lo, la: (px(lo, la)[0] * k, px(lo, la)[1] * k)
    for poly in polys(land):
        ring = poly[0]
        if max(p[0] for p in ring) < LON0 - 5 or min(p[0] for p in ring) > LON1 + 5:
            continue
        d.polygon([pk(*p) for p in ring], fill=OTHER)
    for nm, gm in states.items():
        for poly in polys(gm):
            d.polygon([pk(*p) for p in poly[0]], fill=LAND)
    # chance bands over the map, then the coast and state lines on top
    if g:
        v = chance_raster(g, SZ, MAP_H, k)
        band = np.zeros(v.shape, np.int8) - 1
        for i, (a, b) in enumerate(BANDS):
            band[(v >= a) & (v < b)] = i
        rgba = np.zeros((H, W, 4), np.uint8)
        for i, (a, b) in enumerate(BANDS):
            m = band == i
            rgba[m, :3] = colour((a + min(b, 100)) / 2)
            rgba[m, 3] = 215
        base = Image.alpha_composite(base.convert('RGBA'), Image.fromarray(rgba, 'RGBA')).convert('RGB')
        d = ImageDraw.Draw(base)
    for poly in polys(land):
        ring = poly[0]
        if max(p[0] for p in ring) < LON0 - 5 or min(p[0] for p in ring) > LON1 + 5:
            continue
        d.line([pk(*p) for p in ring] + [pk(*ring[0])], fill=COAST, width=2 * k // 2 + 1)
    for nm, gm in states.items():
        for poly in polys(gm):
            d.line([pk(*p) for p in poly[0]], fill=STATE, width=k)
    img = base.resize((SZ, MAP_H), Image.LANCZOS)
    d = ImageDraw.Draw(img)
    f = font(500, 19)
    wide = LON1 - LON0 > 40
    taken = []   # label boxes already drawn: a town whose name would overlap one is left off
    for nm, la, lo in TOWNS:
        if wide and nm in ('Karratha', 'Onslow', 'Carnarvon', 'Derby', 'Wyndham', 'Kalumburu', 'Katherine', 'Nhulunbuy', 'Fitzroy Crossing', 'Newman', 'Christmas Island', 'Geraldton'):
            continue
        x, y = px(lo, la)
        if not (8 < x < SZ - 8 and 8 < y < MAP_H - 8):
            continue
        right = x < SZ - 170
        tw = d.textlength(nm, font=f)
        bx = (x + 4, y - 13, x + 14 + tw, y + 13) if right else (x - 14 - tw, y - 13, x - 4, y + 13)
        if any(not (bx[2] < t[0] or bx[0] > t[2] or bx[3] < t[1] or bx[1] > t[3]) for t in taken):
            continue
        taken.append(bx)
        d.ellipse([x - 4, y - 4, x + 4, y + 4], fill=INK, outline=(255, 255, 255), width=2)
        d.text((x + 9, y) if right else (x - 9, y), nm, font=f, fill=INK, anchor='lm' if right else 'rm', stroke_width=3, stroke_fill=(255, 255, 255))
    return img


def peak_of(g):
    if not g:
        return None
    v = decode(g).copy()
    lons = g['w'] + (np.arange(g['W']) + 0.5) * g['res']
    lats = np.degrees(2 * np.arctan(np.exp(g['yN'] - (np.arange(g['H']) + 0.5) * g['dy'])) - np.pi / 2)
    v[:, (lons < LON0 + 2) | (lons > LON1 - 2)] = 0          # only what's on the map
    v[(lats > LAT_TOP - 1) | (lats < -36), :] = 0
    r, c = np.unravel_index(np.argmax(v), v.shape)
    lo = g['w'] + (c + 0.5) * g['res']
    la = math.degrees(2 * math.atan(math.exp(g['yN'] - (r + 0.5) * g['dy'])) - math.pi / 2)
    return int(v[r, c]), lo, la


NAMES = [('EN', 'ECMWF'), ('AE', 'ECMWF AI (AIFS)'), ('GE', 'GFS'), ('CE', 'Canadian'), ('NE', 'US Navy')]


def models_text(sets, n):
    """The ensembles that made this week's chances (14 Dec: days 8-15 is only the ones whose runs reach it)."""
    if not sets:
        return 'ECMWF, AIFS, GFS, Canadian and US Navy ensembles + Google DeepMind (experimental)'
    nm = [b for a, b in NAMES if a in sets]
    t = (', '.join(nm[:-1]) + ' and ' + nm[-1] if len(nm) > 1 else (nm[0] if nm else ''))
    if nm: t += ' ensemble' + ('s' if len(nm) > 1 else '')
    if 'GG' in sets: t += (' + ' if nm else '') + 'Google DeepMind (experimental)'
    return t + (' · %d runs' % n if n else '')


def render(g, days, t0, out, land, states, sets=None, n=None, area=None):
    img = Image.new('RGB', (SZ, SZ), (255, 255, 255))
    d = ImageDraw.Draw(img)
    # header
    d.rectangle([0, 0, SZ, HEAD], fill=INK)
    logo = Image.open(os.path.join(ASSETS, 'logo-dark.png')).convert('RGBA')
    lh = 96; logo = logo.resize((int(logo.width * lh / logo.height), lh), Image.LANCZOS)
    img.paste(logo, (28, (HEAD - lh) // 2), logo)
    d.text((SZ - 30, 58), 'Tropical low outlook', font=font(700, 42), fill=(255, 255, 255), anchor='rm')
    d.text((SZ - 30, 108), (area + ' · ' if area and area != 'Northern Australia' else '') + t0.strftime('%A %-d %B'), font=font(400, 26), fill=(150, 190, 198), anchor='rm')
    # legend strip
    y0 = HEAD
    d.rectangle([0, y0, SZ, y0 + LEG], fill=(255, 255, 255))
    bw = (SZ - 60) / len(BANDS)
    for i, (a, b) in enumerate(BANDS):
        x = 30 + i * bw
        d.rounded_rectangle([x + 3, y0 + 14, x + bw - 3, y0 + 34], radius=5, fill=colour((a + min(b, 100)) / 2))
        d.text((x + bw / 2, y0 + 49), '%d–%d%%' % (a, min(b, 100)), font=font(500, 16), fill=MUTED, anchor='mm')
    # map
    m = draw_map(g, land, states)
    img.paste(m, (0, HEAD + LEG))
    d = ImageDraw.Draw(img)
    pk = peak_of(g)
    if pk and pk[0] >= 5:
        x, y = px(pk[1], pk[2]); y += HEAD + LEG
        if 0 < x < SZ and HEAD + LEG < y < HEAD + LEG + MAP_H:
            tx = 'Highest %d%%' % pk[0]
            f = font(700, 22); w = d.textlength(tx, font=f)
            bx = min(max(x - w / 2 - 12, 10), SZ - w - 34)
            d.rounded_rectangle([bx, y - 50, bx + w + 24, y - 16], radius=17, fill=INK)
            d.text((bx + 12 + w / 2, y - 33), tx, font=f, fill=(255, 255, 255), anchor='mm')
    if not g:
        d.text((SZ / 2, HEAD + LEG + MAP_H / 2), 'No tropical lows in the models for these days', font=font(600, 30), fill=INK, anchor='mm')
    # caption
    y0 = HEAD + LEG + MAP_H
    d.rectangle([0, y0, SZ, SZ], fill=(236, 241, 242))
    a = t0 + dt.timedelta(days=days[0] - 1); b = t0 + dt.timedelta(days=days[1] - 1)
    d.text((36, y0 + 40), '% chance of a tropical low or cyclone passing within 300 km', font=font(600, 27), fill=INK, anchor='lm')
    d.text((36, y0 + 82), 'Days %d–%d: %s – %s' % (days[0], days[1], a.strftime('%a %-d %b'), b.strftime('%a %-d %b %Y')), font=font(600, 27), fill=INK, anchor='lm')
    d.line([36, y0 + 118, SZ - 36, y0 + 118], fill=(205, 214, 217), width=2)
    d.text((SZ / 2, y0 + 150), 'West WX Watchers outlook: ' + models_text(sets, n), font=font(400, 17), fill=MUTED, anchor='mm')
    img.save(out, optimize=False)
    print('saved', out, 'peak', pk)


def overlay(g, out):
    """18 Dec (Tom): the chance shading for the app's cyclone map: a see-through PNG on the grid's own corners (rows are
    even in Mercator, so a map image source places it exactly). Returns its corners [[w,n],[e,n],[e,s],[w,s]] and the peak."""
    if not g or not g.get('d'):
        return None
    v = decode(g); H, W = v.shape; k = max(1, min(6, 1800 // max(W, H)))
    im = Image.fromarray(np.clip(v * 2.5, 0, 255).astype(np.uint8), 'L').resize((W * k, H * k), Image.BICUBIC).filter(ImageFilter.GaussianBlur(0.9 * k))   # 18 Dec: about a grid cell, so band edges are smooth, not stepped
    p = np.array(im).astype(np.float32) / 2.5
    rgba = np.zeros((H * k, W * k, 4), np.uint8)
    for lo, hi in [(5, 10), (10, 20), (20, 30), (30, 40), (40, 50), (50, 60), (60, 70), (70, 80), (80, 90), (90, 101)]:
        m = (p >= lo) & (p < hi)
        if m.any():
            rgba[m, :3] = colour((lo + min(hi, 100)) / 2); rgba[m, 3] = 175
    Image.fromarray(rgba, 'RGBA').save(out, optimize=False)
    lat = lambda y: math.degrees(2 * math.atan(math.exp(y)) - math.pi / 2)
    w, e, n, s = g['w'], g['w'] + W * g['res'], lat(g['yN']), lat(g['yN'] - H * g['dy'])
    r, c = np.unravel_index(np.argmax(v), v.shape)
    pk = [int(v[r, c]), round(g['w'] + (c + 0.5) * g['res'], 2), round(lat(g['yN'] - (r + 0.5) * g['dy']), 2)]
    return {'coords': [[w, n], [e, n], [e, s], [w, s]], 'peak': pk}


def wa_peak(g):
    """The top chance (%) in WA waters and land: west of the WA/NT border (129 E), 8-36 S."""
    if not g or not g.get('d'):
        return 0
    v = decode(g).copy()
    lons = g['w'] + (np.arange(g['W']) + 0.5) * g['res']
    lats = np.degrees(2 * np.arctan(np.exp(g['yN'] - (np.arange(g['H']) + 0.5) * g['dy'])) - np.pi / 2)
    v[:, (lons < 105) | (lons > 129)] = 0
    v[(lats > -8) | (lats < -36), :] = 0
    return int(v.max())


def main():
    G = json.load(open(sys.argv[1]))
    land = json.load(open(sys.argv[2]))
    states = json.load(open(os.path.join(ASSETS, 'aus_states.json')))
    outd = sys.argv[3]; os.makedirs(outd, exist_ok=True)
    t0 = dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).replace(tzinfo=None)
    for key, name, w, e, top in AREAS:
        set_view(w, e, top)
        sfx = '' if key == 'aus' else '-' + key   # the Northern Australia ones keep their first names
        render(G.get('g1'), (1, 7), t0, os.path.join(outd, 'cy-outlook%s-days1-7.png' % sfx), land, states, G.get('s1'), G.get('n'), name)
        render(G.get('g2'), (8, 15), t0, os.path.join(outd, 'cy-outlook%s-days8-15.png' % sfx), land, states, G.get('s2'), G.get('n2'), name)
    meta = {'made': t0.strftime('%Y-%m-%dT%H:%M'), 'w1': overlay(G.get('g1'), os.path.join(outd, 'cy-chance-days1-7.png')),
            'w2': overlay(G.get('g2'), os.path.join(outd, 'cy-chance-days8-15.png')), 'models1': models_text(G.get('s1'), G.get('n')) if G.get('s1') else '',
            'models2': models_text(G.get('s2'), G.get('n2')) if G.get('s2') else '', 'n': G.get('n'), 'n2': G.get('n2')}
    # 20 Dec (Tom): one overlay per day, with the day's top chance in WA waters (west of the WA/NT border) for its button
    days = []
    for i, wn in enumerate(G.get('wins') or []):
        g = wn.get('grid'); ov = overlay(g, os.path.join(outd, 'cy-chance-d%d.png' % (i + 1))) if g else None
        day = dt.datetime.utcfromtimestamp(wn['a'] / 1000) + dt.timedelta(hours=8)
        days.append({'d': i + 1, 'date': day.strftime('%Y-%m-%d'), 'wa': wa_peak(g), 'n': wn.get('n'),
                     'coords': ov['coords'] if ov else None, 'peak': ov['peak'] if ov else None})
    meta['days'] = days
    json.dump(meta, open(os.path.join(outd, 'cy-chance.json'), 'w'))


if __name__ == '__main__':
    main()
