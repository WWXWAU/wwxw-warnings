"""World rankings: past days from the Iowa Environmental Mesonet (Iowa State University) daily summaries of every
airport station it archives worldwide (266 country/state networks; each station's own local day; free).
25 Dec (Tom: "backdate some data ... need up to date data"). Writes DIR/idays/YYYYMMDD.json in the same layout as
mdays: {d, st:[[id, name, cc, lat, lon, hi, lo, rain, snow_cm, gust_kmh, where]]}.
Each run: yesterday and the day before are fetched again until 14:00 UTC the day after (when every time zone's
day is over); any missing day in the last BACK days is filled (backfill), a few days per run.
usage: iem.py DIR [BACK=30]"""
import json, os, sys, time, urllib.request, concurrent.futures as cf
import datetime as dt
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import places as PL

UA = {'User-Agent': 'westweatherwatchers.com world rankings (contact via site)'}
B = 'https://mesonet.agron.iastate.edu/'
def get(u, tries=3):
    for k in range(tries):
        try: return urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=90).read()
        except Exception:
            if k == tries - 1: raise
            time.sleep(3 * (k + 1))

def cc_of(net):
    if net.endswith('__ASOS'): return net[:2]
    if net.startswith('CA_') and len(net) > 7: return 'CA'      # Canadian provinces (CA_ON_ASOS)
    return 'US'                                                # US states (IA_ASOS, CA_ASOS = California)

def nets():
    """The airport networks (country__ASOS, US state _ASOS, Canadian province) and the worldwide WMO network (the
    synoptic reports Ogimet uses). Not the 300-odd others (US co-op, road, farm, river gauges)."""
    j = json.loads(get(B + 'geojson/networks.geojson'))
    ids = {(f['properties'].get('id') or f.get('id')) for f in j['features']} - {None}
    return ['WMO_BUFR_SRF'] + sorted(i for i in ids if i.endswith('ASOS'))

def day(networks, d):
    f2c = lambda f: None if f is None else round((f - 32) * 5 / 9, 1)
    def one(n):
        try: return n, json.loads(get(B + 'api/1/daily.geojson?network=%s&date=%s' % (n, d.isoformat())))['features']
        except Exception: return n, None
    rows, bad = [], 0
    with cf.ThreadPoolExecutor(10) as ex:
        for n, feats in ex.map(one, networks):
            if feats is None: bad += 1; continue
            for ft in feats:
                p = ft['properties']; lo, la = ft['geometry']['coordinates'][:2]
                hi, lw = f2c(p.get('max_tmpf')), f2c(p.get('min_tmpf'))
                if hi is None and lw is None: continue
                if hi is not None and not -90 < hi < 60: hi = None
                if lw is not None and not -90 < lw < 60: lw = None
                try: rain = round(float(p['precip']) * 25.4, 1) if p.get('precip') not in (None, '') and float(p['precip']) >= 0 else None
                except Exception: rain = None
                try: snow = round(float(p['snowd']) * 2.54) if p.get('snowd') not in (None, '') and float(p['snowd']) > 0 else None
                except Exception: snow = None
                g = p.get('max_gust'); g = round(g * 1.852) if g and 0 < g < 160 else None
                cc = PL.country(la, lo) if n == 'WMO_BUFR_SRF' else cc_of(n)
                nm = ' '.join(str(p.get('name') or p['station']).split()); nm = nm.title() if nm.isupper() else nm
                rows.append([p['station'], nm, cc, round(la, 3), round(lo, 3), hi, lw, rain, snow, g, PL.where(la, lo)])
    keep, grid = [], {}
    for r in rows:
        if r[3] is None or r[4] is None: continue
        k = (round(r[3] * 20), round(r[4] * 20)); twin = None
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                for q in grid.get((k[0] + dy, k[1] + dx), []):
                    if twin is None and abs(q[3] - r[3]) < 0.03 and abs(q[4] - r[4]) < 0.04: twin = q
        if twin is None: grid.setdefault(k, []).append(r); keep.append(r); continue
        for i in (5, 6, 7, 8, 9):   # same place twice: fill gaps in the first from the second
            if twin[i] is None and r[i] is not None: twin[i] = r[i]
    return keep, bad

def main(d0, back=30):
    out = os.path.join(d0, 'idays'); os.makedirs(out, exist_ok=True)
    PL.load(os.path.join(d0, 'places.json.gz'))
    import live
    now = dt.datetime.utcnow(); today = now.date()
    try: at = json.load(open(os.path.join(d0, 'idays.json'))).get('at', {})
    except Exception: at = {}
    save_idx(d0, out, back, today, at)   # list what's already here first, in case the run is cut short
    want = []
    for k in (1, 2):   # fetched again every 3 h until every time zone has finished that day (+ a margin)
        dd = today - dt.timedelta(days=k); key = dd.strftime('%Y%m%d')
        have = os.path.exists(os.path.join(out, key + '.json'))
        ended = dt.datetime(dd.year, dd.month, dd.day) + dt.timedelta(days=1, hours=14)
        if not have or (at.get(key, 0) < (ended - dt.datetime(1970, 1, 1)).total_seconds() // 60 and time.time() // 60 - at.get(key, 0) > 180): want.append(dd)
    miss = [today - dt.timedelta(days=k) for k in range(3, back + 1) if not os.path.exists(os.path.join(out, (today - dt.timedelta(days=k)).strftime('%Y%m%d') + '.json'))]
    want += miss[:6]   # backfill a few days a run (~2 min a day)
    if not want: print('iem: nothing to do'); return
    N = nets()
    for dd in want:
        rows, bad = day(N, dd)
        live.neighbours_ok(rows, 3, 4, (5, 6))
        if len(rows) > 500:
            json.dump({'d': dd.strftime('%Y%m%d'), 'st': rows}, open(os.path.join(out, dd.strftime('%Y%m%d') + '.json'), 'w'), separators=(',', ':'))
            at[dd.strftime('%Y%m%d')] = int(time.time() // 60); save_idx(d0, out, back, today, at)
        print('iem %s: %d stations (%d networks failed)' % (dd, len(rows), bad))
    save_idx(d0, out, back, today, at)


def save_idx(d0, out, back, today, at):   # after every day, so a run cut short still keeps what it got
    cut = (today - dt.timedelta(days=back + 1)).strftime('%Y%m%d')
    idx = []
    for f in sorted(os.listdir(out)):
        if f[:8] < cut: os.remove(os.path.join(out, f)); continue
        idx.append([f[:8], len(json.load(open(os.path.join(out, f)))['st'])])
    json.dump({'made': int(time.time() // 60), 'days': idx, 'at': {k: v for k, v in at.items() if k >= cut}}, open(os.path.join(d0, 'idays.json'), 'w'), separators=(',', ':'))

def live(d0):
    """27 Dec (Tom: why do we differ from Ogimet? Ogimet uses the weather-service station reports with their measured
    highs/lows in tenths; ours used airport snapshots in whole degrees). Hourly: Iowa's daily summaries for the UTC dates
    either side of now, so every station has its own local today (so far) and yesterday:
    DIR/iem-live.json {made, st:[[id, name, cc, lat, lon, hi, lo, rain, gust, where, hiY, loY, offH]]}
    (hi/lo/rain/gust = local today so far; hiY/loY = local yesterday; offH = the station's offset from UTC by longitude)."""
    try:
        if time.time() // 60 - json.load(open(os.path.join(d0, 'iem-live.json')))['made'] < 50: print('iem live: fresh'); return
    except Exception: pass
    PL.load(os.path.join(d0, 'places.json.gz'))
    import live as LV
    now = dt.datetime.utcnow(); N = nets(); byd = {}
    for k in (-1, 0, 1):
        dd = (now + dt.timedelta(days=k)).date()
        rows, bad = day(N, dd); byd[dd] = {r[0]: r for r in rows}
        print('iem live %s: %d stations (%d networks failed)' % (dd, len(rows), bad))
    out = []
    ids = set(); [ids.update(v.keys()) for v in byd.values()]
    for sid in ids:
        any_r = next(byd[d][sid] for d in byd if sid in byd[d])
        lo = any_r[4]; off = int(round(lo / 15.0)) if lo is not None else 0
        tl = (now + dt.timedelta(hours=off)).date(); yl = tl - dt.timedelta(days=1)
        t = byd.get(tl, {}).get(sid); y = byd.get(yl, {}).get(sid)
        if not t and not y: continue
        b = t or y
        out.append([sid, b[1], b[2], b[3], b[4], t[5] if t else None, t[6] if t else None, t[7] if t else None, t[9] if t else None, b[10],
                    y[5] if y else None, y[6] if y else None, off])
    LV.neighbours_ok(out, 3, 4, (5, 6, 10, 11))
    json.dump({'made': int(time.time() // 60), 'st': out}, open(os.path.join(d0, 'iem-live.json'), 'w'), separators=(',', ':'))
    print('iem live: %d stations' % len(out))


if __name__ == '__main__':
    if len(sys.argv) > 2 and sys.argv[2] == 'live': live(sys.argv[1])
    else: main(sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 30)
