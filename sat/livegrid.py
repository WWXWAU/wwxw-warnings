"""Satellite rain for the website's Rainfall map (Tom, 22 Dec 2026: "turn it on now", always on, Early then Late).

For each multi-day period on the map (2-6 days, 7 days, month to date), the satellite total over the same 9am days is
corrected the way the shadow test showed works (sat/shadowmap.py): by the gauges 25-200 km around (local), mixed with
the satellite / its region's tested over-read where gauges are few (fully regional with none, fully local with 5+).
Each 9am day uses NASA IMERG Late when Late has the whole day, else Early (today's part-day is always Early).
The browser blends it in: gauges within 8 km, satellite beyond 40 km of the nearest gauge.

Writes OUT/sat-live-<period>.json: {key, made, start, days:[[date, 'L'|'E', half-hours]], grid, v}
  v = base64 of little-endian uint16 tenths of a mm, rows south to north; 65535 = not WA (ocean, other states).
Also OUT/sat-days.json for the map playback: each 9am day's raw satellite (Late if whole, else Early) at 0.2 degrees,
  {grid, days:[[date, src, half-hours]], v:[base64 uint16 tenths per day]}: the playback grows the corrected period total
  by each square's share of the raw satellite so far.
Usage: python3 sat/livegrid.py OUT rain-live.json   (OUT holds imerg.json and imerg-late.json)
"""
import base64, datetime as dt, gzip, json, os, sys
import numpy as np
from PIL import Image, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
from shadowmap import REGIONS, FULL_LOCAL, NEAR_KM, FAR_KM

# Raw satellite total / gauge total by region (rainfall SatRain.gs tests, 25 days to 21 Dec): Late 'L-raw', Early 'raw'
BIAS = {'L': {'North': 1.13, 'Interior': 1.53, 'South-west': 1.79, 'South coast': 1.98},
        'E': {'North': 1.13, 'Interior': 1.82, 'South-west': 1.90, 'South coast': 2.21}}
PERIODS = {'d2': 2, 'd3': 3, 'd4': 4, 'd5': 5, 'd6': 6, 'weekly': 7, 'monthly': None}
AWST = dt.timezone(dt.timedelta(hours=8))


def grid_of(S, p):
    g = S['grid']
    return np.frombuffer(gzip.decompress(base64.b64decode(S['days'][p]['v'])), dtype='<u2').astype(np.float64).reshape(g['nlat'], g['nlon']) / 10


def main(out, live_path):
    E = json.load(open(os.path.join(out, 'imerg.json')))
    Lt = json.load(open(os.path.join(out, 'imerg-late.json'))) if os.path.exists(os.path.join(out, 'imerg-late.json')) else {'days': {}}
    g = E['grid']; nlat, nlon, d = g['nlat'], g['nlon'], g['d']
    R = json.load(open(live_path)); t = dt.datetime.fromtimestamp(R['t'] / 1000, AWST)
    d0 = (t if t.hour >= 9 else t - dt.timedelta(days=1)).date()   # today's 9am-day
    rn = list(BIAS['L'])
    D = json.load(open(os.path.join(ROOT, 'data', 'districts.json')))
    m = Image.new('L', (nlon, nlat), 0); md = ImageDraw.Draw(m)
    for dist in D['districts']:
        rg = next((r for r in REGIONS if dist['name'] in REGIONS[r]), 'Interior')
        for ring in dist['rings']:
            md.polygon([((lo - g['lon0']) / d, (la - g['lat0']) / d) for lo, la in ring], fill=1 + rn.index(rg))
    reg = np.array(m); land = reg > 0
    glat = g['lat0'] + d * np.arange(nlat); glon = g['lon0'] + d * np.arange(nlon)
    k1 = np.exp(-0.5 * (np.arange(-3, 4) / 1.1) ** 2); k1 /= k1.sum()
    def blur(a):
        a = np.apply_along_axis(lambda r: np.convolve(r, k1, mode='same'), 1, a)
        return np.apply_along_axis(lambda c: np.convolve(c, k1, mode='same'), 0, a)
    for key, n in PERIODS.items():
        start = d0.replace(day=1) if n is None else d0 - dt.timedelta(days=n - 1)
        days, raw, prior, ok = [], np.zeros((nlat, nlon)), np.zeros((nlat, nlon)), True
        p = start
        while p <= d0:
            ps = p.isoformat()
            if ps in Lt['days'] and Lt['days'][ps]['n'] >= 46: src, S = 'L', Lt
            elif ps in E['days']: src, S = 'E', E
            elif p == d0: break   # today's part-day not in yet (Early is ~6 h behind)
            else: ok = False; break
            s = grid_of(S, ps); raw += s
            prior += s / np.array([1.0] + [BIAS[src][r] for r in rn])[reg]
            days.append([ps, src, S['days'][ps]['n']]); p += dt.timedelta(days=1)
        if not ok or not days: print(key, 'satellite days missing from', start); continue
        G = np.array([(x['lat'], x['lng'], x[key]) for x in R['points'] if x.get(key) is not None and x.get('lat') is not None], dtype=np.float64)
        if len(G) < 100: print(key, 'too few gauges'); continue
        gi = np.clip(np.round((G[:, 0] - g['lat0']) / d).astype(int), 0, nlat - 1); gj = np.clip(np.round((G[:, 1] - g['lon0']) / d).astype(int), 0, nlon - 1)
        gs = raw[gi, gj]; coslat = np.cos(np.radians(G[:, 0]))
        est = np.zeros((nlat, nlon))
        for i in range(nlat):
            js = np.nonzero(land[i])[0]
            if not len(js): continue
            km = np.sqrt(((glat[i] - G[:, 0])[None, :] * 111.0) ** 2 + ((glon[js][:, None] - G[None, :, 1]) * 111.0 * coslat[None, :]) ** 2)
            near = (km >= NEAR_KM) & (km <= FAR_KM)
            sg = near @ G[:, 2]; ss = near @ gs; nn = near.sum(axis=1)
            s = raw[i, js]
            f = np.where(ss >= 0.5, np.clip(sg / np.maximum(ss, 1e-6), 0, 4), np.where(sg < 0.5, 0.0, 1.0))
            wl = np.minimum(nn / FULL_LOCAL, 1.0)
            est[i, js] = wl * (s * f) + (1 - wl) * prior[i, js]
        mk = land.astype(np.float64); sm = blur(est * mk) / np.maximum(blur(mk), 1e-6)
        q = np.where(land, np.clip(np.round(sm * 10), 0, 65000), 65535).astype('<u2')
        json.dump({'key': key, 'made': dt.datetime.now(AWST).isoformat(timespec='minutes'), 'start': start.isoformat(), 'days': days,
                   'grid': {k: g[k] for k in ('lat0', 'lon0', 'd', 'nlat', 'nlon')}, 'v': base64.b64encode(q.tobytes()).decode()},
                  open(os.path.join(out, 'sat-live-%s.json' % key), 'w'), separators=(',', ':'))
        print(key, start, ''.join(x[1] for x in days), 'max %.0f mm' % sm[land].max())

    # playback: daily raw satellite at 0.2 degrees, last 35 days
    nl2, nn2 = nlat // 2, nlon // 2; dd, vv = [], []
    for ps in sorted(set(E['days']) | set(Lt['days'])):
        if ps in Lt['days'] and Lt['days'][ps]['n'] >= 46: src, S = 'L', Lt
        elif ps in E['days']: src, S = 'E', E
        else: continue
        a = grid_of(S, ps)[:nl2 * 2, :nn2 * 2].reshape(nl2, 2, nn2, 2).mean(axis=(1, 3))
        dd.append([ps, src, S['days'][ps]['n']]); vv.append(base64.b64encode(np.clip(np.round(a * 10), 0, 65000).astype('<u2').tobytes()).decode())
    dd, vv = dd[-35:], vv[-35:]
    json.dump({'made': dt.datetime.now(AWST).isoformat(timespec='minutes'), 'grid': {'lat0': g['lat0'] + d / 2, 'lon0': g['lon0'] + d / 2, 'd': d * 2, 'nlat': nl2, 'nlon': nn2},
               'days': dd, 'v': vv}, open(os.path.join(out, 'sat-days.json'), 'w'), separators=(',', ':'))
    print('sat-days', len(dd), dd[0][0] if dd else '', dd[-1][0] if dd else '')


if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2])
