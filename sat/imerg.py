"""
Satellite rainfall over WA: NASA GPM IMERG Early (half-hourly, 0.1 degree), Dec 2026 (Tom: fill the gaps between gauges).

  python sat/imerg.py out/        (needs ~/.netrc for urs.earthdata.nasa.gov: the EARTHDATA_USER / _PASS secrets)

Each half-hour file is cut to WA (112-129.5 E, 36-13 S) by the archive (OPeNDAP), so a download is ~25 KB. IMERG
Early comes out about 4-6 hours after the rain. Half-hours are added into 9am-to-9am days (AWST; the day is named by
the date it starts, like the outlook), 35 days kept. out/state.npz holds the running sums (0.01 mm) and which
half-hours are in; out/imerg.json is what the rainfall project reads: per day the half-hours in (48 = complete) and
the grid in tenths of a mm (uint16, row by row from the south-west corner, gzip + base64).
NASA data: free, no restrictions on use (credit: NASA GPM IMERG).
"""
import base64, datetime as dt, gzip, io, json, os, re, sys, time, urllib.request, http.cookiejar
import numpy as np

RUN = os.environ.get('IMERG_RUN', 'early')   # 'late' (7 Dec, Tom): IMERG Late, ~14 h behind, better calibrated; a test alongside Early
BASE = 'https://gpm1.gesdisc.eosdis.nasa.gov/opendap/GPM_L3/' + ('GPM_3IMERGHHL.07/' if RUN == 'late' else 'GPM_3IMERGHHE.07/')
TAG = '-late' if RUN == 'late' else ''
LON0_I, LON1_I, LAT0_I, LAT1_I = 2920, 3094, 540, 769      # 112.05..129.45 E, -35.95..-13.05 (cell centres)
NLON, NLAT = LON1_I - LON0_I + 1, LAT1_I - LAT0_I + 1
KEEP_DAYS, MAX_FILES = 35, 220
AWST = dt.timezone(dt.timedelta(hours=8))

cj = http.cookiejar.CookieJar()
op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))


def get(url, tries=3):
    for k in range(tries):
        try:
            return op.open(url, timeout=90).read()
        except Exception as e:  # noqa: BLE001
            if k == tries - 1: print('  failed:', url.split('/')[-1][:60], e); return None
            time.sleep(4)


def login():
    """Earthdata sign-in: the archive redirects to urs.earthdata.nasa.gov, which takes basic auth from ~/.netrc."""
    import netrc
    u, _, p = netrc.netrc().authenticators('urs.earthdata.nasa.gov')
    pm = urllib.request.HTTPPasswordMgrWithDefaultRealm(); pm.add_password(None, 'https://urs.earthdata.nasa.gov', u, p)
    global op
    op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj), urllib.request.HTTPBasicAuthHandler(pm))


def day_of(start_utc):          # the 9am-9am AWST day a half-hour belongs to (named by its start date)
    return (start_utc + dt.timedelta(hours=8) - dt.timedelta(hours=9)).strftime('%Y-%m-%d')


def listing(d):                 # the half-hour files for one UTC date: {start_utc: name}
    # 7 Dec 2026: the OPeNDAP contents.html pages came back empty from ~6 Dec 13Z, so the plain archive folder
    # (/data/, same file names) is listed first and contents.html is the fallback. Downloads still use OPeNDAP subsets.
    html = get(BASE.replace('/opendap/', '/data/') + d.strftime('%Y/%j/'), tries=2)
    if not html or b'3B-HHR' not in html: html = get(BASE + d.strftime('%Y/%j/') + 'contents.html')
    out = {}
    if not html: return out
    for n in set(re.findall(r'3B-HHR-' + ('L' if RUN == 'late' else 'E') + r'\.MS\.MRG\.3IMERG\.\d{8}-S\d{6}-E\d{6}\.\d{4}\.V\w+\.HDF5', html.decode('utf-8', 'replace'))):
        m = re.search(r'(\d{8})-S(\d{6})', n)
        out[dt.datetime.strptime(m.group(1) + m.group(2), '%Y%m%d%H%M%S').replace(tzinfo=dt.timezone.utc)] = n
    return out


def fetch(start, name):         # mm in that half-hour, [lat][lon] from the south-west corner, or None
    import netCDF4
    url = BASE + start.strftime('%Y/%j/') + name + '.nc4?precipitation[0:0][%d:%d][%d:%d]' % (LON0_I, LON1_I, LAT0_I, LAT1_I)
    b = get(url.replace('[', '%5B').replace(']', '%5D'))
    if not b or b[:4] not in (b'\x89HDF', b'CDF\x01', b'CDF\x02'): return None
    ds = netCDF4.Dataset('mem', memory=b)
    v = ds['precipitation']; a = np.array(v[:], dtype='float32')[0]
    dims = v.dimensions[1:]
    if dims and dims[0].startswith('lon'): a = a.T                   # -> [lat][lon]
    a = np.where(np.isfinite(a) & (a >= 0) & (a < 500), a, 0)        # mm/h; missing -> 0
    return a * 0.5


def main():
    out = sys.argv[1] if len(sys.argv) > 1 else 'out'
    os.makedirs(out, exist_ok=True)
    login()
    sp = os.path.join(out, 'state' + TAG + '.npz')
    sums, have = {}, {}
    if os.path.exists(sp):
        z = np.load(sp, allow_pickle=False)
        meta = json.loads(str(z['meta']))
        for d in meta['days']:
            sums[d] = z['s_' + d.replace('-', '')].astype('uint32'); have[d] = set(meta['have'][d])
    now = dt.datetime.now(dt.timezone.utc)
    oldest = (now - dt.timedelta(days=KEEP_DAYS)).strftime('%Y-%m-%d')
    first = now - dt.timedelta(days=9)   # the last 9 days are listed each run, so any half-hour missed earlier is picked up
    files = {}
    d = first.replace(hour=0, minute=0, second=0, microsecond=0)
    while d <= now:
        files.update(listing(d)); d += dt.timedelta(days=1)
    todo = sorted(s for s in files if day_of(s) >= oldest and s.strftime('%H%M') not in have.get(day_of(s), set()))
    print('%d half-hour files listed, %d new' % (len(files), len(todo)))
    n, t0 = 0, time.time()
    for s in todo[:MAX_FILES]:
        if time.time() - t0 > 60 * 13: print('  time budget used (13 min): the rest next run'); break   # 7 Dec: both passes fit in the job's limit
        a = fetch(s, files[s])
        if a is None: continue
        k = day_of(s)
        if a.shape != (NLAT, NLON): print('  unexpected shape', a.shape); continue
        sums.setdefault(k, np.zeros((NLAT, NLON), 'uint32'))
        sums[k] += np.round(a * 100).astype('uint32'); have.setdefault(k, set()).add(s.strftime('%H%M')); n += 1
    for k in [k for k in sums if k < oldest]: del sums[k]; have.pop(k, None)
    print('%d added; days held: %s' % (n, ', '.join('%s (%d/48)' % (k, len(have[k])) for k in sorted(sums)[-5:])))
    meta = {'days': sorted(sums), 'have': {k: sorted(have[k]) for k in sums}}
    np.savez_compressed(sp, meta=json.dumps(meta), **{'s_' + k.replace('-', ''): sums[k] for k in sums})
    pub = {'made': now.strftime('%Y-%m-%dT%H:%MZ'), 'src': 'NASA GPM IMERG ' + ('Late' if RUN == 'late' else 'Early') + ' Run V07 (half-hourly, 0.1 degree)',
           'grid': {'lat0': -35.95, 'lon0': 112.05, 'd': 0.1, 'nlat': NLAT, 'nlon': NLON, 'unit': '0.1 mm', 'order': 'rows south to north, west to east'},
           'days': {}}
    for k in sorted(sums):
        t = np.minimum(np.round(sums[k] / 10.0), 65535).astype('<u2')
        pub['days'][k] = {'n': len(have[k]), 'max': round(float(t.max()) / 10, 1), 'v': base64.b64encode(gzip.compress(t.tobytes())).decode()}
    json.dump(pub, open(os.path.join(out, 'imerg' + TAG + '.json'), 'w'), separators=(',', ':'))
    print('Saved imerg%s.json: %d days' % (TAG, len(pub['days'])))


if __name__ == '__main__':
    main()
