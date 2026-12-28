"""Records (29 Dec, Tom): highest gust, lowest and highest pressure for WA Bureau stations, from NOAA's Integrated
Surface Database (AWS copy, every synop/METAR since the 1970s). Run in chunks: isd.py CHUNK OF OUT.json
Per station (WMO): daily extremes -> all-time and per-month records (top value + date), first year with data.
Faults: a pressure only counts if another reading that day is within 4 hPa (no one-off spikes); a gust only with a
sensible mean wind (gust <= 3.5 x mean, mean >= 10 km/h) and <= 250 km/h."""
import concurrent.futures as cf, csv, datetime as dt, io, json, sys, time, urllib.request, urllib.error
import pandas as pd
CH, OF, OUT = int(sys.argv[1]), int(sys.argv[2]), sys.argv[3]
A = json.load(open('data/bom-sites-wa-all.json'))   # every WA site with a WMO number, open or closed since 1973 (29 Dec)
W = {}
for r in A:
    if r[6] and (r[3] is None or r[3] >= 1973): W.setdefault(r[6], [r[4], r[5], r[1], r[0]])
wmos = sorted(W)[CH::OF]
Y1 = dt.date.today().year
def get(st, y):
    u = 'https://noaa-global-hourly-pds.s3.amazonaws.com/%d/%s099999.csv' % (y, st)
    for k in range(4):
        try: return urllib.request.urlopen(u, timeout=180).read()
        except urllib.error.HTTPError as e:
            if e.code in (403, 404): return b''
        except Exception: pass
        time.sleep(4 * (k + 1))
    return b''
def parse(b):
    if not b: return None
    try: d = pd.read_csv(io.BytesIO(b), usecols=lambda c: c in ('DATE', 'SLP', 'WND', 'OC1'), dtype=str)
    except Exception: return None
    t = pd.to_datetime(d['DATE'], errors='coerce') + pd.Timedelta(hours=8)
    day = t.dt.strftime('%Y-%m-%d')
    out = pd.DataFrame({'day': day})
    if 'SLP' in d:
        s = d['SLP'].fillna('99999,9').str.split(',', expand=True)
        p = pd.to_numeric(s[0], errors='coerce') / 10; ok = s[1].isin(list('014569'))
        out['p'] = p.where(ok & (p > 880) & (p < 1060))
    else: out['p'] = float('nan')
    w = d['WND'].fillna('999,9,9,9999,9').str.split(',', expand=True) if 'WND' in d else None
    ws = (pd.to_numeric(w[3], errors='coerce') / 10 * 3.6).where(w[4].isin(list('014569')) & (w[3] != '9999')) if w is not None else pd.Series(float('nan'), index=d.index)
    if 'OC1' in d:
        g = d['OC1'].fillna('9999,9').str.split(',', expand=True)
        gu = (pd.to_numeric(g[0], errors='coerce') / 10 * 3.6).where(g[1].isin(list('014569')) & (g[0] != '9999'))
    else: gu = pd.Series(float('nan'), index=d.index)
    gu = gu.where((gu <= 250) & (ws >= 10) & (gu <= 3.5 * ws))
    out['g'] = gu
    return out
def daily(frames):
    frames = [f for f in frames if f is not None and len(f)]
    if not frames: return {}
    d = pd.concat(frames, ignore_index=True)
    if d.empty: return {}
    res = {}
    gp = d.dropna(subset=['p']).groupby('day')['p']
    pmin, pmax = gp.min(), gp.max()
    # one-off spike check: the second-lowest (highest) reading that day must be within 4 hPa
    p2n = gp.apply(lambda s: s.nsmallest(2).iloc[-1] if len(s) > 1 else float('nan'))
    p2x = gp.apply(lambda s: s.nlargest(2).iloc[-1] if len(s) > 1 else float('nan'))
    res['pmin'] = pmin.where((p2n - pmin) <= 4).dropna()
    res['pmax'] = pmax.where((pmax - p2x) <= 4).dropna()
    res['gust'] = d.dropna(subset=['g']).groupby('day')['g'].max()
    return res
def recs(series, hi):
    if series is None or series.empty: return None
    s = series.sort_values(ascending=not hi)
    top = lambda x: [round(float(x.iloc[0]), 1), x.index[0]]
    m = [None] * 12
    mon = pd.Series([int(i[5:7]) for i in s.index], index=s.index)
    for k in range(1, 13):
        x = s[mon == k]
        if len(x): m[k - 1] = top(x)
    yrs = sorted(set(i[:4] for i in s.index))
    return {'all': top(s), 'm': m, 'y0': int(yrs[0]), 'ny': len(yrs), 'top5': [[round(float(v), 1), i] for i, v in s.iloc[:5].items()]}
out = {}; daily_out = {}
for st in wmos:
    t0 = time.time()
    with cf.ThreadPoolExecutor(8) as ex: frames = list(ex.map(lambda y: parse(get(st, y)), range(1973, Y1 + 1)))
    dd = daily(frames)
    if not dd: continue
    out[st] = {'gust': recs(dd.get('gust'), True), 'pmin': recs(dd.get('pmin'), False), 'pmax': recs(dd.get('pmax'), True)}
    daily_out[st] = {k: {d: round(float(v), 1) for d, v in dd[k].items()} for k in ('gust', 'pmin', 'pmax') if k in dd and dd[k] is not None and len(dd[k])}
    print(st, W[st][2], 'gust', (out[st]['gust'] or {}).get('all'), 'pmin', (out[st]['pmin'] or {}).get('all'), 'pmax', (out[st]['pmax'] or {}).get('all'), '%.0fs' % (time.time() - t0), flush=True)
json.dump(out, open(OUT, 'w'), separators=(',', ':'))
json.dump(daily_out, open(OUT.replace('.json', '-daily.json'), 'w'), separators=(',', ':'))
