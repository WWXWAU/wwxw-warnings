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

_T = None
def _tree():
    """25 Dec: a k-d tree over the towns (the cell-by-cell search took minutes for 10,000 stations)."""
    global _T
    if _T is None:
        import numpy as np
        from scipy.spatial import cKDTree
        t = _P['t']; la = np.radians([x[1] for x in t]); lo = np.radians([x[2] for x in t])
        _T = (cKDTree(np.c_[np.cos(la) * np.cos(lo), np.cos(la) * np.sin(lo), np.sin(la)]), np)
    return _T

def _xyz(lat, lon):
    la, lo = math.radians(lat), math.radians(lon)
    return [math.cos(la) * math.cos(lo), math.cos(la) * math.sin(lo), math.sin(la)]

def _km(a, b, c, d): return 111.2 * math.hypot(c - a, (d - b) * math.cos(math.radians((a + c) / 2)))

_W = {}
def where(lat, lon):
    """Nearby, a big place beats a small one (Sydney Airport is "Sydney", not the suburb next door): among towns
    within 30 km the best is the most people for the distance (people / (km + 3)^2). Within 15 km, or a city of
    500k+ within 35 km, just the name; further out "60 km S of Cloncurry, QLD"; nothing within 30 km: the nearest
    town of 3000+ within 250 km, else the nearest town."""
    if lat is None or lon is None or not _P: return ''
    key = (round(lat, 3), round(lon, 3))
    if key in _W: return _W[key]
    tr, np = _tree(); T = _P['t']; q = _xyz(lat, lon)
    near = [(_km(lat, lon, T[i][1], T[i][2]), T[i]) for i in tr.query_ball_point(q, 30 / 6371.0)]
    if near: d, t = max(near, key=lambda p: max(p[1][5], 100) / (p[0] + 3) ** 2)
    else:
        dd, ii = tr.query(q, k=300); cand = [(_km(lat, lon, T[i][1], T[i][2]), T[i]) for i in np.atleast_1d(ii) if i < len(T)]
        big = [c for c in cand if c[1][5] >= 3000 and c[0] < 250]
        if big: d, t = big[0]
        elif cand: d, t = cand[0]
        else: _W[key] = ''; return ''
    nm = t[0] + (', ' + t[4] if t[4] else '')
    if d < 15 or (t[5] >= 500000 and d < 35): out = nm
    else:
        b = math.degrees(math.atan2((lon - t[2]) * math.cos(math.radians(lat)), lat - t[1])) % 360
        out = '%d km %s of %s' % (round(d / 5) * 5 if d > 20 else round(d), ['N', 'NE', 'E', 'SE', 'S', 'SW', 'W', 'NW'][int((b + 22.5) // 45) % 8], nm)
    _W[key] = out; return out


def country(lat, lon):
    """ISO country of the nearest town (for networks that don't say which country a station is in)."""
    if lat is None or lon is None or not _P: return ''
    tr, np = _tree(); d, i = tr.query(_xyz(lat, lon))
    return _P['t'][int(i)][3] if i < len(_P['t']) else ''
