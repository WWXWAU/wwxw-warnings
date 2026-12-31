"""One-off (31 Dec 2026, Tom): 2026 rainfall for WA, gauges + satellite, for the end-of-year flyover video.
Gauges: DPIRD year-to-date (rain-live.json 'yearly'); Bureau stations = GHCN-Daily 1 Jan-30 Nov (complete enough) +
the Rainfall page's December total ('monthly'). Satellite: NASA GPM IMERG Final monthly where out, Late daily for
the rest. Blend: satellite x (gauge / satellite) spread out from each gauge (inverse distance, fades back to 1 by
~250 km), so the gaps between gauges follow the satellite and each gauge keeps its own total.
usage: ytd_data.py OUT_DIR rain-live.json   (needs ~/.netrc for Earthdata)"""
import csv, datetime as dt, gzip, io, json, math, os, re, sys, time, urllib.request, http.cookiejar, netrc
import concurrent.futures as cf
import numpy as np
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', 'records'))
import sites as SITES
OUT, RL = sys.argv[1], json.load(open(sys.argv[2])); os.makedirs(OUT, exist_ok=True)
LON0_I, LON1_I, LAT0_I, LAT1_I = 2920, 3094, 540, 769
NLON, NLAT = LON1_I - LON0_I + 1, LAT1_I - LAT0_I + 1
import socket
_gai = socket.getaddrinfo
socket.getaddrinfo = lambda h, *a, **k: [x for x in _gai(h, *a, **k) if x[0] == socket.AF_INET] or _gai(h, *a, **k)   # IPv4 only (IPv6 unreachable from runners)
cj = http.cookiejar.CookieJar()
u, _, p = netrc.netrc().authenticators('urs.earthdata.nasa.gov')
pm = urllib.request.HTTPPasswordMgrWithDefaultRealm(); pm.add_password(None, 'https://urs.earthdata.nasa.gov', u, p)
op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj), urllib.request.HTTPBasicAuthHandler(pm))
def get(url, tries=3):
    for k in range(tries):
        try: return op.open(url, timeout=40).read()
        except Exception as e:
            if k == tries - 1: print('  failed', url.split('/')[-1][:70], e); return None
            time.sleep(3)
def nc(url):
    import netCDF4
    b = get(url.replace('[', '%5B').replace(']', '%5D'))
    if not b or b[:4] not in (b'\x89HDF', b'CDF\x01', b'CDF\x02'): return None
    ds = netCDF4.Dataset('mem', memory=b); v = ds['precipitation']; a = np.array(v[:], dtype='float32')[0]
    if v.dimensions[1].startswith('lon'): a = a.T
    return np.where(np.isfinite(a) & (a >= 0) & (a < 5000), a, 0)
def files(base, ym, pat):
    html = get(base.replace('/opendap/', '/data/') + ym + '/', tries=2) or b''
    return sorted(set(re.findall(pat, html.decode('utf-8', 'replace'))))
SUB = '.nc4?precipitation[0:0][%d:%d][%d:%d]' % (LON0_I, LON1_I, LAT0_I, LAT1_I)
# --- satellite (optional: NASA's archive was unreachable from GitHub on 31 Dec; gauges alone then)
S = np.zeros((NLAT, NLON), 'float64'); src = {}; SAT_OK = False
try:
    t0 = time.time()
    if get('https://gpm1.gesdisc.eosdis.nasa.gov/data/GPM_L3/GPM_3IMERGDL.07/2026/01/', tries=1):
        FIN = 'https://gpm1.gesdisc.eosdis.nasa.gov/opendap/GPM_L3/GPM_3IMERGM.07/'
        LATE = 'https://gpm1.gesdisc.eosdis.nasa.gov/opendap/GPM_L3/GPM_3IMERGDL.07/'
        S = np.zeros((NLAT, NLON), 'float64'); src = {}
        fin = files(FIN, '2026', r'3B-MO\.MS\.MRG\.3IMERG\.2026\d{4}-S000000-E235959\.\d{2}\.V\w+\.HDF5')
        done = set()
        for n in fin:
            m = int(re.search(r'2026(\d\d)01', n).group(1)); a = nc(FIN + '2026/' + n + SUB)
            if a is None: continue
            hrs = 24 * (dt.date(2026 + (m == 12), m % 12 + 1, 1) - dt.date(2026, m, 1)).days
            S += a * hrs; done.add(m); src[m] = 'Final'
        print('IMERG Final months:', sorted(done))
        def late_day(d):
            ym = d.strftime('%Y/%m'); return d, ym
        todo = []
        for m in range(1, 13):
            if m in done: continue
            names = files(LATE, '2026/%02d' % m, r'3B-DAY-L\.MS\.MRG\.3IMERG\.2026\d{4}-S000000-E235959\.V\w+\.nc4')
            todo += [('2026/%02d/' % m) + n for n in names]; src[m] = 'Late (%d days)' % len(names)
        with cf.ThreadPoolExecutor(4) as ex:
            for a in ex.map(lambda n: nc(LATE + n.replace('.nc4', '') + SUB), todo):
                if a is not None: S += a
        print('IMERG Late days:', len(todo), src)

        SAT_OK = S.max() > 100
except Exception as e: print('satellite skipped:', e)
print('satellite used:', SAT_OK)
# --- gauges
A = SITES.A
def ghcn(site):
    t = urllib.request.urlopen('https://noaa-ghcn-pds.s3.amazonaws.com/csv/by_station/ASN%08d.csv' % site, timeout=120).read().decode() if site else ''
    d = {}
    for r in csv.reader(io.StringIO(t)):
        if len(r) > 5 and r[2] == 'PRCP' and r[1].startswith('2026') and not r[5].strip() and r[1] < '20261201': d[r[1]] = int(r[3]) / 10
    return d
pts = RL['points']; G = []
for q in pts:
    if q['source'] == 'DPIRD' and q.get('yearly') is not None: G.append([q['name'], q['lat'], q['lng'], round(q['yearly'], 1), 'DPIRD'])
bom = [q for q in pts if q['source'] == 'BOM' and q.get('monthly') is not None]
def bomtot(q):
    r = SITES.current({'name': q['name'], 'lat': q['lat'], 'lng': q['lng'], 'id': None})
    if not r: return None
    try: d = ghcn(r[0])
    except Exception: return None
    if len(d) < 320: return None   # 1 Jan-30 Nov is 334 days
    return [q['name'], q['lat'], q['lng'], round(sum(d.values()) + q['monthly'], 1), 'BOM', len(d)]
with cf.ThreadPoolExecutor(10) as ex:
    for x in ex.map(bomtot, bom):
        if x: G.append(x[:5])
# same gauge twice (BoM + DPIRD within 2 km): keep one
keep = []
for g in sorted(G, key=lambda g: g[4] != 'BOM'):
    if any(abs(g[1] - k[1]) < 0.02 and abs(g[2] - k[2]) < 0.02 for k in keep): continue
    keep.append(g)
G = keep
print(len(G), 'gauges:', sum(1 for g in G if g[4] == 'BOM'), 'Bureau,', sum(1 for g in G if g[4] == 'DPIRD'), 'DPIRD')
# --- blend
lat = -35.95 + 0.1 * np.arange(NLAT); lon = 112.05 + 0.1 * np.arange(NLON)
LO, LA = np.meshgrid(lon, lat)
num = np.zeros_like(S); den = np.zeros_like(S); used = []
if not SAT_OK:   # gauges only: inverse distance on log rain, smooth
    for g in G:
        if g[3] <= 0: continue
        d = np.hypot((LA - g[1]) * 111, (LO - g[2]) * 111 * math.cos(math.radians(g[1])))
        w = 1 / (d ** 2 + 25 ** 2) ** 1.2
        num += w * math.log(g[3]); den += w
    S = np.exp(num / den); num[:] = 0; den[:] = 0
    np.savez_compressed(os.path.join(OUT, 'ytd.npz'), S=S.astype('float32'), B=S.astype('float32'), lat0=-35.95, lon0=112.05, d=0.1)
    G.sort(key=lambda g: -g[3]); json.dump({'gauges': G, 'imerg': None}, open(os.path.join(OUT, 'gauges.json'), 'w'))
    print('gauges-only grid: max %.0f, median %.0f' % (S.max(), np.median(S))); print('wettest:', G[:12]); print('driest:', G[-12:]); sys.exit(0)
for g in G:
    i, j = int(round((g[1] + 35.95) / 0.1)), int(round((g[2] - 112.05) / 0.1))
    if not (0 <= i < NLAT and 0 <= j < NLON): continue
    s = S[max(0, i - 1):i + 2, max(0, j - 1):j + 2].mean()
    if s < 5: continue
    r = math.log(min(3.0, max(1 / 3.0, g[3] / s)))
    d = np.hypot((LA - g[1]) * 111, (LO - g[2]) * 111 * math.cos(math.radians(g[1])))
    w = 1 / (d ** 2 + 15 ** 2) * np.exp(-(d / 250) ** 2)
    num += w * r; den += w; used.append(g)
wt0 = 1 / (250 ** 2)   # pulls the correction back to 1 far from gauges
B = S * np.exp(num / (den + wt0))
np.savez_compressed(os.path.join(OUT, 'ytd.npz'), S=S.astype('float32'), B=B.astype('float32'), lat0=-35.95, lon0=112.05, d=0.1)
G.sort(key=lambda g: -g[3])
json.dump({'gauges': G, 'imerg': src}, open(os.path.join(OUT, 'gauges.json'), 'w'))
print('satellite WA land max/median: %.0f / %.0f mm; blend max %.0f' % (S.max(), np.median(S), B.max()))
print('wettest:', G[:12]); print('driest:', G[-12:])
