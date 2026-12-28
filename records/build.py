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
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sites as SITES
OUT = sys.argv[1]; ISD = json.load(open(sys.argv[2])) if len(sys.argv) > 2 and os.path.exists(sys.argv[2]) else {}
# 29 Dec: keyed by the Live Obs station name; each station's history is its chain of Bureau sites (sites.py), so a
# station that moved (Perth Regional Office -> Perth Metro) keeps its old records. A record set at an older site
# carries that site's name as a third item: [value, date, 'Perth Regional Office'].
OBS = json.loads(urllib.request.urlopen('https://raw.githubusercontent.com/WWXWAU/wwxw-warnings/pages/obs-live.json').read())
CH = SITES.chains([p for p in OBS['points'] if p.get('source') == 'BOM'])
def get(sid):
    u = 'https://noaa-ghcn-pds.s3.amazonaws.com/csv/by_station/ASN%08d.csv' % sid
    for k in range(4):
        try: return urllib.request.urlopen(u, timeout=120).read().decode()
        except urllib.error.HTTPError as e:
            if e.code in (403, 404): return ''
        except Exception: pass
        time.sleep(3 * (k + 1))
    return ''
LAB = {}   # day-dict id -> {date: older site name}
def recs(d, hi, doy, lab=None):   # d: {date: value}; lab: {date: site name} for days from an older site
    if not d: return None
    lab = lab or {}
    items = sorted(d.items(), key=lambda kv: (-kv[1] if hi else kv[1], kv[0]))
    rec = lambda v, day: [v, day, lab[day]] if day in lab else [v, day]
    m = [None] * 12; dd = {}
    for day, v in items:
        mi = int(day[5:7]) - 1
        if m[mi] is None: m[mi] = rec(v, day)
        if doy:
            md = day[5:7] + day[8:10]
            if md not in dd: dd[md] = [v, int(day[:4])] + ([lab[day]] if day in lab else [])
    yrs = sorted(set(k[:4] for k in d))
    r = {'all': rec(items[0][1], items[0][0]), 'm': m, 'y0': int(yrs[0]), 'ny': len(yrs)}
    if doy: r['d'] = dd
    return r
GH = {}
def ghcn(site):
    t = get(site); TX, TN, PR = {}, {}, {}
    for r in csv.reader(io.StringIO(t)):
        if len(r) < 6 or r[0] == 'ID' or r[5].strip(): continue   # quality flag set
        el = r[2]
        if el not in ('TMAX', 'TMIN', 'PRCP'): continue
        day = '%s-%s-%s' % (r[1][:4], r[1][4:6], r[1][6:8]); v = int(r[3]) / 10
        if el == 'TMAX' and -15 < v < 55: TX[day] = v
        elif el == 'TMIN' and -15 < v < 40: TN[day] = v
        elif el == 'PRCP' and 0 <= v < 1500: PR[day] = v
    return site, (TX, TN, PR)
def station(name):
    ch = CH[name]; cur0 = ch[0]
    TX, TN, PR = {}, {}, {}; LT, LN, LP = {}, {}, {}
    for r in reversed(ch):   # oldest first; a newer site wins on days both have
        tx, tn, pr = GH.get(r[0], ({}, {}, {}))
        lab = None if r is cur0 else r[1].title()
        for D, L, src in ((TX, LT, tx), (TN, LN, tn), (PR, LP, pr)):
            for k, v in src.items():
                D[k] = v
                if lab: L[k] = lab
                elif k in L: del L[k]
    if not (TX or TN or PR): return name, None
    el = {'tx': recs(TX, True, True, LT), 'txl': recs(TX, False, True, LT), 'tnh': recs(TN, True, True, LN), 'tn': recs(TN, False, True, LN),
          'pr': recs({k: v for k, v in PR.items() if v > 0}, True, True, LP)}
    # wettest month: complete months only; longest dry run: days of 0 rain in a row (a missing day breaks the run)
    mon = {}
    for k, v in PR.items(): mon.setdefault(k[:7], []).append(v)
    full = {k: round(sum(v), 1) for k, v in mon.items() if len(v) == calendar.monthrange(int(k[:4]), int(k[5:7]))[1]}
    el['prm'] = recs({k + '-01': v for k, v in full.items()}, True, False, {k + '-01': LP[k + '-15'] for k in full if k + '-15' in LP})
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
    # gusts and pressure: the best over the chain's WMO numbers (older ones labelled)
    for k, hi in (('gust', True), ('pmin', False), ('pmax', True)):
        got = None
        for r in ch:
            x = ISD.get(r[6] or '', {}).get(k)
            if not x: continue
            lab = None if r is cur0 else r[1].title()
            if lab:
                x = json.loads(json.dumps(x)); x['all'] = x['all'][:2] + [lab]; x['m'] = [(m[:2] + [lab]) if m else None for m in x['m']]
            if got is None: got = x; continue
            b = lambda a, c: c is None or (a[0] > c[0] if hi else a[0] < c[0])
            if b(x['all'], got['all']): got['all'] = x['all']
            got['m'] = [x['m'][i] if x['m'][i] and b(x['m'][i], got['m'][i]) else got['m'][i] for i in range(12)]
            got['y0'] = min(got['y0'], x['y0']); got['ny'] = max(got['ny'], x['ny'], dt.date.today().year - got['y0'])
        if got: el[k] = got
    el = {k: v for k, v in el.items() if v}
    sites_ = [[r[0], r[1].title(), r[2], r[3]] for r in ch]
    return name, {'n': name, 'site': cur0[0], 'sites': sites_, 'la': cur0[4], 'lo': cur0[5], 'el': el, 'cur': cur}
need = sorted({r[0] for v in CH.values() for r in v})
with cf.ThreadPoolExecutor(12) as ex: GH = dict(ex.map(ghcn, need))
print(len(CH), 'Live Obs stations matched;', len(need), 'Bureau sites fetched;', sum(1 for v in GH.values() if any(v)), 'with data')
with cf.ThreadPoolExecutor(4) as ex: res = dict(ex.map(station, sorted(CH)))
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
for w in ('Perth', 'Perth Airport', 'Geraldton Airport', 'Albany Airport', 'Halls Creek', 'Wiluna Airport', 'Bunbury', 'Esperance'):
    s = st.get(w)
    if s: print(s['n'], [x[1] for x in s['sites']], {k: (r['all'], r.get('y0')) for k, r in s['el'].items()}, s['cur'])
