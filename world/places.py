"""Where a station is, in words people know (25 Dec, Tom: "are these even real places? ... associated with the town").
GeoNames towns of 500+ people (cities500, free, CC-BY 4.0) and their state/province names, cached in the data
branch as places.json.gz (refreshed monthly). where(lat, lon) gives e.g. "Bedourie, QLD" (a town within 12 km),
or "60 km S of Cloncurry, QLD" (the nearest town of 3000+ within 250 km, else the nearest town)."""
import gzip, io, json, math, os, time, urllib.request, zipfile

AU = {'Queensland': 'QLD', 'New South Wales': 'NSW', 'Victoria': 'VIC', 'Tasmania': 'TAS', 'South Australia': 'SA',
      'Western Australia': 'WA', 'Northern Territory': 'NT', 'Australian Capital Territory': 'ACT'}
UA = {'User-Agent': 'westweatherwatchers.com world rankings'}
_P = None

def load(path):
    global _P
    if _P is not None: return _P
    try:
        j = json.load(gzip.open(path, 'rt'))
        if time.time() - j['made'] < 30 * 86400 and j.get('v') == 2: _P = j; return _P
    except Exception: pass
    get = lambda u: urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=180).read()
    adm = {}
    for l in get('https://download.geonames.org/export/dump/admin1CodesASCII.txt').decode('utf-8').splitlines():
        x = l.split('\t')
        if len(x) >= 3: adm[x[0]] = x[2] or x[1]
    z = zipfile.ZipFile(io.BytesIO(get('https://download.geonames.org/export/dump/cities500.zip')))
    rows = []
    for l in z.read('cities500.txt').decode('utf-8').splitlines():
        x = l.split('\t')
        if len(x) < 15: continue
        a = adm.get(x[8] + '.' + x[10], '')
        if x[8] == 'AU': a = AU.get(a, a)
        rows.append([x[2] or x[1], round(float(x[4]), 3), round(float(x[5]), 3), x[8], a, int(x[14] or 0)])
    _P = {'made': time.time(), 'v': 2, 't': rows}
    json.dump(_P, gzip.open(path, 'wt'), separators=(',', ':'))
    return _P

_G = None
def _grid():
    global _G
    if _G is None:
        _G = {}
        for t in _P['t']: _G.setdefault((int(t[1] // 1), int(t[2] // 1)), []).append(t)
    return _G

def _km(a, b, c, d): return 111.2 * math.hypot(c - a, (d - b) * math.cos(math.radians((a + c) / 2)))

def where(lat, lon):
    """Nearby, a big place beats a small one (Sydney Airport is "Sydney", not the suburb next door): among towns
    within 30 km the best is the most people for the distance (people / (km + 3)^2). Within 15 km, or a city of
    500k+ within 35 km, just the name; further out "60 km S of Cloncurry, QLD"; nothing within 30 km: the nearest
    town of 3000+ within 250 km, else the nearest town."""
    if lat is None or lon is None or not _P: return ''
    g = _grid(); near = []; big = None; best = None
    for r in range(0, 4):
        for dy in range(-r, r + 1):
            for dx in range(-r, r + 1):
                if max(abs(dy), abs(dx)) != r: continue
                for t in g.get((int(lat // 1) + dy, int(lon // 1) + dx), []):
                    d = _km(lat, lon, t[1], t[2])
                    if d < 30: near.append((d, t))
                    if best is None or d < best[0]: best = (d, t)
                    if t[5] >= 3000 and (big is None or d < big[0]): big = (d, t)
        if near and r >= 1: break
    if near: d, t = max(near, key=lambda p: max(p[1][5], 100) / (p[0] + 3) ** 2)
    elif big and big[0] < 250: d, t = big
    elif best: d, t = best
    else: return ''
    nm = t[0] + (', ' + t[4] if t[4] else '')
    if d < 15 or (t[5] >= 500000 and d < 35): return nm
    b = math.degrees(math.atan2((lon - t[2]) * math.cos(math.radians(lat)), lat - t[1])) % 360
    return '%d km %s of %s' % (round(d / 5) * 5 if d > 20 else round(d), ['N', 'NE', 'E', 'SE', 'S', 'SW', 'W', 'NW'][int((b + 22.5) // 45) % 8], nm)


def country(lat, lon):
    """ISO country of the nearest town (for networks that don't say which country a station is in)."""
    if lat is None or lon is None or not _P: return ''
    g = _grid(); best = None
    for r in range(0, 4):
        for dy in range(-r, r + 1):
            for dx in range(-r, r + 1):
                if max(abs(dy), abs(dx)) != r: continue
                for t in g.get((int(lat // 1) + dy, int(lon // 1) + dx), []):
                    d = _km(lat, lon, t[1], t[2])
                    if best is None or d < best[0]: best = (d, t)
        if best: break
    return best[1][3] if best else ''
