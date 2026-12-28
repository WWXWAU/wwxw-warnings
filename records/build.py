"""Records (29 Dec, Tom): WA station records for the Bureau stations on Live Obs.
Temperature and rain from NOAA GHCN-Daily (the Bureau's daily data, same station numbers), gust and pressure from
records-isd.json (isd.py). Writes OUT/records.json:
 st[WMO] = {n, site, la, lo, el: {KEY: {all:[v, date], m:[[v,date] x12], d:{MMDD:[v, year]} (temps, wettest day),
            y0, ny}}, cur: {gday, mtd, mdays, wet, dry}}
 wa[KEY] = {all:[v, date, WMO], m:[[v, date, WMO] x12]}  (statewide, stations with 30+ years only)
KEYS: tx hottest day, txl coldest day, tnh warmest night, tn coldest night, pr wettest day, prm wettest month,
      dry longest dry run (days), gust highest gust, pmin lowest pressure, pmax highest pressure.
GHCN quality-flagged values are left out. usage: build.py OUT_DIR [records-isd.json]"""
import calendar, concurrent.futures as cf, csv, datetime as dt, io, json, os, sys, time, urllib.request, urllib.error
OUT = sys.argv[1]; ISD = json.load(open(sys.argv[2])) if len(sys.argv) > 2 and os.path.exists(sys.argv[2]) else {}
W = json.load(open('data/bom-sites-wa.json'))
def get(sid):
    u = 'https://noaa-ghcn-pds.s3.amazonaws.com/csv/by_station/ASN%08d.csv' % sid
    for k in range(4):
        try: return urllib.request.urlopen(u, timeout=120).read().decode()
        except urllib.error.HTTPError as e:
            if e.code in (403, 404): return ''
        except Exception: pass
        time.sleep(3 * (k + 1))
    return ''
def recs(d, hi, doy):   # d: {date: value}
    if not d: return None
    items = sorted(d.items(), key=lambda kv: (-kv[1] if hi else kv[1], kv[0]))
    best = lambda v, k: (v > k) if hi else (v < k)
    m = [None] * 12; dd = {}
    for day, v in items:
        mi = int(day[5:7]) - 1
        if m[mi] is None: m[mi] = [v, day]
        if doy:
            md = day[5:7] + day[8:10]
            if md not in dd: dd[md] = [v, int(day[:4])]
    yrs = sorted(set(k[:4] for k in d))
    r = {'all': [items[0][1], items[0][0]], 'm': m, 'y0': int(yrs[0]), 'ny': len(yrs)}
    if doy: r['d'] = dd
    return r
def station(wmo):
    la, lo, name, site = W[wmo]
    t = get(site)
    if not t: return wmo, None
    TX, TN, PR = {}, {}, {}
    for r in csv.reader(io.StringIO(t)):
        if len(r) < 6 or r[0] == 'ID' or r[5].strip(): continue   # quality flag set
        el = r[2]
        if el not in ('TMAX', 'TMIN', 'PRCP'): continue
        day = '%s-%s-%s' % (r[1][:4], r[1][4:6], r[1][6:8]); v = int(r[3]) / 10
        if el == 'TMAX' and -15 < v < 55: TX[day] = v
        elif el == 'TMIN' and -15 < v < 40: TN[day] = v
        elif el == 'PRCP' and 0 <= v < 1500: PR[day] = v
    el = {'tx': recs(TX, True, True), 'txl': recs(TX, False, True), 'tnh': recs(TN, True, True), 'tn': recs(TN, False, True),
          'pr': recs({k: v for k, v in PR.items() if v > 0}, True, True)}
    # wettest month: complete months only; longest dry run: days of 0 rain in a row (a missing day breaks the run)
    mon = {}
    for k, v in PR.items(): mon.setdefault(k[:7], []).append(v)
    full = {k: round(sum(v), 1) for k, v in mon.items() if len(v) == calendar.monthrange(int(k[:4]), int(k[5:7]))[1]}
    el['prm'] = recs({k + '-01': v for k, v in full.items()}, True, False)
    days = sorted(PR); best = (0, None); run = 0; prev = None; start = None
    for k in days:
        dk = dt.date.fromisoformat(k)
        if PR[k] == 0 and prev is not None and (dk - prev).days == 1 and run: run += 1
        elif PR[k] == 0: run = 1; start = k
        else: run = 0
        if run > best[0]: best = (run, k)
        prev = dk
    if best[1]:
        yrs = sorted(set(k[:4] for k in PR))
        el['dry'] = {'all': [best[0], best[1]], 'y0': int(yrs[0]), 'ny': len(yrs)}
    # where things stand at the last GHCN day: month-to-date rain, last wet day, current dry run
    cur = None
    if days:
        g = days[-1]; m0 = g[:8] + '01'
        mtd = [PR[k] for k in days if k >= m0]
        wet = [k for k in days if PR[k] > 0]
        cur = {'gday': g, 'mtd': round(sum(mtd), 1), 'mdays': len(mtd), 'wet': wet[-1] if wet else None}
    for k in ('gust', 'pmin', 'pmax'):
        if ISD.get(wmo, {}).get(k): el[k] = ISD[wmo][k]
    el = {k: v for k, v in el.items() if v}
    return wmo, {'n': name.title(), 'site': site, 'la': la, 'lo': lo, 'el': el, 'cur': cur}
with cf.ThreadPoolExecutor(10) as ex: res = dict(ex.map(station, sorted(W)))
st = {k: v for k, v in res.items() if v and v['el']}
HI = {'tx', 'tnh', 'pr', 'prm', 'dry', 'gust', 'pmax'}
wa = {}
for k in ('tx', 'txl', 'tnh', 'tn', 'pr', 'prm', 'gust', 'pmin', 'pmax', 'dry'):
    best = None; mb = [None] * 12
    for w, s in st.items():
        r = s['el'].get(k)
        if not r or r.get('ny', 0) < 30: continue
        better = lambda a, b: b is None or ((a[0] > b[0]) if k in HI else (a[0] < b[0]))
        if better(r['all'], best): best = r['all'] + [w]
        for i, x in enumerate(r.get('m') or []):
            if x and better(x, mb[i]): mb[i] = x + [w]
    wa[k] = {'all': best, 'm': mb}
os.makedirs(OUT, exist_ok=True)
json.dump({'made': dt.datetime.utcnow().strftime('%Y-%m-%dT%H:%MZ'), 'st': st, 'wa': wa}, open(os.path.join(OUT, 'records.json'), 'w'), separators=(',', ':'))
print(len(st), 'stations with records;', sum(1 for s in st.values() if 'gust' in s['el']), 'with gusts')
for k, v in wa.items():
    if v['all']: print('WA', k, v['all'][0], v['all'][1], st[v['all'][2]]['n'])
for w in ('94610', '94403', '94802', '94430', '94312', '94637'):
    s = st.get(w)
    if s: print(s['n'], {k: (r['all'], r.get('y0')) for k, r in s['el'].items()}, s['cur'])
