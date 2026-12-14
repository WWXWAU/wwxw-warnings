"""Satellite pictures of river gauges, dry and in flood (14 Dec 2026, Tom).

For each northern WA gauge (Kimberley and Pilbara), two Copernicus Sentinel-2 true-colour pictures, 5 km wide at full
10 m detail, with the gauge ringed:
  dry   - the clearest picture from the last dry season (August to November)
  flood - the clearest picture soonest after one of the gauge's biggest floods since 2017 (its record, if that was since
          2017, or the biggest rises in rivers-travel.json), as close to the peak as the cloud allows
Pictures come from Earth Search (AWS open data, no key). Writes out/<id>_dry.jpg, out/<id>_flood.jpg and out/index.json;
the river-pics workflow publishes them on the river-pics branch, where the Rivers page's gauge cards read them.
Run: python rivers/satpics.py rivers.json data/rivers-travel.json out [ids...]
"""
import datetime as dt
import json
import os
import sys

import numpy as np
import rasterio
import requests
from PIL import Image, ImageDraw, ImageFilter
from pyproj import Transformer
from rasterio.enums import Resampling
from rasterio.windows import from_bounds

API = 'https://earth-search.aws.element84.com/v1/search'
HALF = 2500          # metres either side of the gauge: 5 km wide
NATIVE = 500         # 10 m pixels
OUT_PX = 800
S2_FROM = dt.date(2017, 3, 1)   # both Sentinel-2 satellites flying from here
NORTH = -23.5        # Kimberley and Pilbara
BAD = [0, 3, 8, 9, 10]          # scene classes: no data, cloud shadow, cloud (medium, high), cirrus
TF = {}


def log(*a):
    print(*a, flush=True)


def search(lat, lng, a, b):
    out, body = [], {'collections': ['sentinel-2-l2a'], 'intersects': {'type': 'Point', 'coordinates': [lng, lat]},
                     'datetime': '%sT00:00:00Z/%sT23:59:59Z' % (a, b), 'limit': 100, 'query': {'eo:cloud_cover': {'lt': 90}}}
    try:
        r = requests.post(API, json=body, timeout=90)
        out = r.json().get('features', [])
    except Exception as e:  # noqa: BLE001
        log('  search failed:', e)
    return sorted(out, key=lambda i: i['properties']['datetime'])


def crop(href, lat, lng, size, half=HALF, resamp=Resampling.nearest):
    with rasterio.open(href) as src:
        key = str(src.crs)
        if key not in TF:
            TF[key] = Transformer.from_crs(4326, src.crs, always_xy=True)
        x, y = TF[key].transform(lng, lat)
        w = from_bounds(x - half, y - half, x + half, y + half, src.transform)
        return src.read(window=w, out_shape=(src.count, size, size), resampling=resamp, boundless=True, fill_value=0)


def clear_frac(it, lat, lng):
    """Share of the 5 km box that's cloudy, shadowed or empty (scene classification at 20 m)."""
    try:
        scl = crop(it['assets']['scl']['href'], lat, lng, 125)[0]
        return float(np.isin(scl, BAD).mean())
    except Exception as e:  # noqa: BLE001
        log('  scl read failed:', e)
        return 1.0


def save(it, lat, lng, fn):
    rgb = crop(it['assets']['visual']['href'], lat, lng, NATIVE)[:3]
    img = Image.fromarray(np.transpose(rgb, (1, 2, 0)).astype('uint8'))
    img = img.resize((OUT_PX, OUT_PX), Image.LANCZOS).filter(ImageFilter.UnsharpMask(radius=2, percent=80, threshold=2))
    d, c = ImageDraw.Draw(img), OUT_PX // 2
    d.ellipse([c - 11, c - 11, c + 11, c + 11], outline=(255, 255, 255), width=5)
    d.ellipse([c - 11, c - 11, c + 11, c + 11], outline=(226, 40, 40), width=3)
    img.save(fn, quality=86, optimize=False)


def best_dry(lat, lng, today):
    y = today.year if today.month >= 12 else today.year - 1
    items = search(lat, lng, '%d-08-01' % y, '%d-11-30' % y)
    best = None
    for it in sorted(items, key=lambda i: i['properties'].get('eo:cloud_cover', 100))[:10]:
        f = clear_frac(it, lat, lng)
        if f < 0.01:
            return it
        if best is None or f < best[0]:
            best = (f, it)
    return best[1] if best and best[0] < 0.1 else None


def best_flood(lat, lng, cands):
    """cands: [(peak date, size m, kind)], biggest first. The clearest picture soonest after a big peak."""
    best = None
    for pk, size, kind in cands[:4]:
        items = search(lat, lng, (pk - dt.timedelta(days=1)).isoformat(), (pk + dt.timedelta(days=12)).isoformat())
        for it in items:
            day = dt.date.fromisoformat(it['properties']['datetime'][:10])
            after = (day - pk).days
            if it['properties'].get('eo:cloud_cover', 100) > 85:
                continue
            f = clear_frac(it, lat, lng)
            if f > 0.04:
                continue
            if kind == 'record':   # the record flood wins whenever it has a clear picture (record levels and rises aren't comparable)
                return (1e9, it, pk, size, kind, after)
            score = size / (1 + max(0, after) / 4.0)
            if best is None or score > best[0]:
                best = (score, it, pk, size, kind, after)
            break   # the first clear picture after this peak is the best one for it
    return best


def candidates(g, pairs):
    """A gauge's biggest floods since 2017: its record, and the biggest rises in the travel records."""
    out = []
    if g.get('rec') and g.get('recd') and g['recd'] >= S2_FROM.isoformat():
        out.append((dt.date.fromisoformat(g['recd'][:10]), float(g['rec']), 'record'))
    for gid, r in pairs.items():
        for e in r.get('ev', []):   # [delay h, rise m, upstream peak hour, days since the last flood]
            if gid == g['id']:
                h = e[2]
            elif r.get('to') == g['id']:
                h = e[2] + e[0]
            else:
                continue
            day = dt.datetime.fromtimestamp(h * 3600, dt.timezone.utc).date()
            if day >= S2_FROM:
                out.append((day, float(e[1]), 'flood'))
    out.sort(key=lambda c: (-(c[1] + (100 if c[2] == 'record' else 0))))
    seen, uniq = set(), []
    for c in out:   # one per flood
        if any(abs((c[0] - s).days) <= 5 for s in seen):
            continue
        seen.add(c[0]); uniq.append(c)
    return uniq


def main():
    rj, tj, outd = sys.argv[1], sys.argv[2], sys.argv[3]
    only = set(sys.argv[4:])
    os.makedirs(outd, exist_ok=True)
    G = json.load(open(rj)); G = G['gauges'] if isinstance(G, dict) and 'gauges' in G else G
    pairs = json.load(open(tj)).get('pairs', {})
    old = {}
    try:
        old = json.load(open(os.path.join(outd, 'index.json'))).get('g', {})
    except Exception:  # noqa: BLE001
        pass
    today = dt.date.today()
    idx, done = {}, {}
    for g in G:
        if g.get('lat') is None or g['lat'] < NORTH or g.get('tidal') or g.get('still'):
            continue
        if only and g['id'] not in only:
            continue
        pos = '%.3f,%.3f' % (g['lat'], g['lng'])
        if pos in done:   # a Bureau and a DWER gauge at the same spot share the pictures
            idx[g['id']] = idx[done[pos]]; continue
        log(g['id'], g['river'], g['name'])
        e = {}
        d = best_dry(g['lat'], g['lng'], today)
        if d:
            save(d, g['lat'], g['lng'], os.path.join(outd, g['id'] + '_dry.jpg'))
            e['d'] = {'t': d['properties']['datetime'][:10]}
            log('  dry', e['d']['t'])
        cands = candidates(g, pairs)
        f = best_flood(g['lat'], g['lng'], cands) if cands else None
        if f:
            _, it, pk, size, kind, after = f
            save(it, g['lat'], g['lng'], os.path.join(outd, g['id'] + '_flood.jpg'))
            e['f'] = {'t': it['properties']['datetime'][:10], 'pk': pk.isoformat(), 'k': kind, 'm': round(size, 2), 'after': after}
            log('  flood', e['f'])
        elif g['id'] in old and old[g['id']].get('f'):
            e['f'] = old[g['id']]['f']   # keep last month's (the file is still there)
        if e:
            idx[g['id']] = e; done[pos] = g['id']
    json.dump({'built': today.isoformat(), 'g': idx}, open(os.path.join(outd, 'index.json'), 'w'), separators=(',', ':'))
    log('gauges with pictures:', len(idx), '· with a flood picture:', sum(1 for v in idx.values() if v.get('f')))


if __name__ == '__main__':
    main()
