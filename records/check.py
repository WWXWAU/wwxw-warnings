"""Records check (29 Dec, Tom): every half hour, the Live Obs readings against the station records (records.json).
Writes OUT/today.json (records broken or equalled in the last 2 days) and OUT/state.json (daily highs/lows/rain
we've seen, records already reported, and records we've seen broken since the last rebuild).
Bureau conventions: hottest/coldest day = max from 9am; nights = min to 9am; rain = 24 h to 9am (dated the 9am day).
Scopes: 'all' (station, 20+ years), 'm' (station, that month, 20+ years), 'd' (station, that date, 30+ years; site and
email only), 'wa' / 'wam' (state record, all-time / that month). usage: check.py records.json obs-live.json STATE_IN OUT_DIR [rain-live.json]"""
import datetime as dt, json, math, os, statistics, sys
R = json.load(open(sys.argv[1])); O = json.load(open(sys.argv[2]))
try: RL = [q for q in json.load(open(sys.argv[5]))['points'] if q.get('source') == 'BOM'] if len(sys.argv) > 5 else []
except Exception: RL = []
try: S = json.load(open(sys.argv[3]))
except Exception: S = {}
S.setdefault('day', {}); S.setdefault('rep', {}); S.setdefault('ov', {}); S.setdefault('ev', [])
now = dt.datetime.utcnow() + dt.timedelta(hours=8); nowms = int((now - dt.timedelta(hours=8)).timestamp() * 1000)
today = now.date(); d9 = (now - dt.timedelta(hours=9)).date(); rday = d9 + dt.timedelta(days=1)
HI = {'tx', 'tnh', 'pr', 'prm', 'dry', 'gust', 'pmax'}
NAME = {'tx': 'hottest day', 'txl': 'coldest day', 'tnh': 'warmest night', 'tn': 'coldest night', 'pr': 'wettest day',
        'prm': 'wettest month', 'dry': 'longest dry spell', 'gust': 'highest gust', 'pmin': 'lowest pressure', 'pmax': 'highest pressure'}
pts = [p for p in O['points'] if p.get('source') == 'BOM']
for p in pts: p['w'] = p['name']   # records are keyed by the Live Obs name (29 Dec: station chains)
# neighbour sanity: a reading far from every station within 150 km is left out
def near(p, k, lim):
    v = p.get(k)
    if v is None: return False
    cl = math.cos(math.radians(p['lat']))
    nb = [q[k] for q in pts if q is not p and q.get(k) is not None and ((q['lat'] - p['lat']) * 111) ** 2 + ((q['lng'] - p['lng']) * 111 * cl) ** 2 < 150 ** 2]
    if len(nb) < 2: return True
    return abs(v - statistics.median(nb)) <= lim or any(abs(v - x) <= lim / 2 for x in nb)
def better(k, a, b): return a > b if k in HI else a < b
def day(w, key, d): return S['day'].setdefault(w, {}).setdefault(key, {}).get(str(d))
def setday(w, key, d, v, hi):
    dd = S['day'].setdefault(w, {}).setdefault(key, {}); o = dd.get(str(d))
    if o is None or (v > o if hi else v < o): dd[str(d)] = v
new = []
def check(p, st, k, v, d, final=True):
    """compare value v (for date d) with the station's and WA's records for k"""
    el = st['el'].get(k)
    if v is None or not el: return
    md = '%02d%02d' % (d.month, d.day); mi = d.month - 1
    tries = [('all', el.get('all'), el.get('ny', 0) >= 20), ('m', (el.get('m') or [None] * 12)[mi], el.get('ny', 0) >= 20),
             ('d', (el.get('d') or {}).get(md), el.get('ny', 0) >= 30 and k in ('tx', 'txl', 'tnh', 'tn', 'pr'))]
    wa = R['wa'].get(k) or {}
    tries += [('wa', wa.get('all'), True), ('wam', (wa.get('m') or [None] * 12)[mi], True)]
    for sc, old, ok in tries:
        if not ok or not old: continue
        okey = '%s|%s|%s|%s' % (p['w'] if sc not in ('wa', 'wam') else 'WA', k, sc, {'m': mi, 'wam': mi, 'd': md}.get(sc, ''))
        ref = old   # the record, or one we've seen broken since the rebuild (not today's own)
        for o in S['ov'].get(okey, []):
            if o[1] != str(d) and better(k, o[0], ref[0]): ref = o
        if better(k, v, ref[0]) or v == ref[0]:
            kind = 'equalled' if v == ref[0] else 'broken'
            rk = '%s|%s' % (okey, d)
            prev = S['rep'].get(rk)
            if prev is not None and not better(k, v, prev): continue
            S['rep'][rk] = v
            if kind == 'broken':
                L = [o for o in S['ov'].get(okey, []) if o[1] != str(d)] + [[v, str(d)]]
                S['ov'][okey] = L[-5:]
            new.append({'w': p['w'], 'n': p['name'], 'la': p['lat'], 'lo': p['lng'], 'k': k, 'what': NAME[k], 'sc': sc, 'v': v,
                        'old': ref, 'y0': el.get('y0'), 'date': str(d), 'kind': kind, 'final': final, 't': nowms})
for p in pts:
    st = R['st'].get(p['name'])
    if not st: continue
    w = p['w']
    tok = near(p, 'tmax', 6); nok = near(p, 'tmin', 6); pok = near(p, 'p', 8)
    if p.get('tmax') is not None and tok:
        setday(w, 'tx', d9, p['tmax'], True)
        check(p, st, 'tx', day(w, 'tx', d9), d9, final=False)
        if now.hour >= 20: check(p, st, 'txl', day(w, 'tx', d9), d9)   # the day's max is in by 8 pm
    if p.get('tmin') is not None and nok and now.hour < 18:
        setday(w, 'tn', today, p['tmin'], False)
        check(p, st, 'tn', day(w, 'tn', today), today, final=now.hour >= 9)
        if 9 <= now.hour < 12: check(p, st, 'tnh', day(w, 'tn', today), today)
    if p.get('rain') is not None:
        setday(w, 'pr', rday, p['rain'], True)
        check(p, st, 'pr', day(w, 'pr', rday), rday, final=False)
    g = max([x for x in (p.get('wg'), p.get('g1')) if x is not None] or [None]) if (p.get('wg') is not None or p.get('g1') is not None) else None
    if g is not None:
        setday(w, 'gust', today, g, True); check(p, st, 'gust', day(w, 'gust', today), today, final=False)
    if p.get('p') is not None and pok:
        setday(w, 'pmin', today, p['p'], False); setday(w, 'pmax', today, p['p'], True)
        check(p, st, 'pmin', day(w, 'pmin', today), today, final=False); check(p, st, 'pmax', day(w, 'pmax', today), today, final=False)
    # month so far: the Rainfall page's "this month" total (since 9am on the 1st) for the same gauge
    cl = math.cos(math.radians(p['lat']))
    rq = [q for q in RL if ((q['lat'] - p['lat']) * 111) ** 2 + ((q['lng'] - p['lng']) * 111 * cl) ** 2 < 3 ** 2 and q.get('monthly') is not None]
    if rq: check(p, st, 'prm', round(rq[0]['monthly'], 1), d9.replace(day=1), final=False)
    # dry spell: GHCN to its last day, then the days we've seen (only when no day is missing; GHCN runs weeks behind)
    cur = st.get('cur') or {}
    if cur.get('gday') and cur.get('wet'):
        g = dt.date.fromisoformat(cur['gday']); seen = S['day'].get(w, {}).get('pr', {})
        gap = [g + dt.timedelta(days=i) for i in range(1, (rday - g).days)]
        if all(str(x) in seen for x in gap):
            wet = [x for x in gap if seen[str(x)] >= 0.2]
            last = max(wet) if wet else dt.date.fromisoformat(cur['wet'])
            run = (rday - last).days - 1
            el = st['el'].get('dry')
            if el and el.get('ny', 0) >= 20 and (p.get('rain') or 0) < 0.2 and run >= el['all'][0]:
                check(p, st, 'dry', run, rday, final=False)
# keep 45 days of daily values, 3 days of reports, 60 days of records seen broken
S['ov'] = {k: [o for o in v if o[1] >= str(today - dt.timedelta(days=60))] for k, v in S['ov'].items()}
S['ov'] = {k: v for k, v in S['ov'].items() if v}
cut = str(today - dt.timedelta(days=45))
for w in S['day'].values():
    for k in w: w[k] = {d: v for d, v in w[k].items() if d >= cut}
S['rep'] = {k: v for k, v in S['rep'].items() if k.split('|')[-1] >= str(today - dt.timedelta(days=3))}
# events: newest value per station/record/scope/date, last 2 days
ev = {('%s|%s|%s|%s' % (e['w'], e['k'], e['sc'], e['date'])): e for e in S['ev'] + new}
S['ev'] = sorted([e for e in ev.values() if e['date'] >= str(today - dt.timedelta(days=1)) or e['t'] > nowms - 36 * 3600000], key=lambda e: e['t'])
os.makedirs(sys.argv[4], exist_ok=True)
json.dump(S, open(os.path.join(sys.argv[4], 'state.json'), 'w'), separators=(',', ':'))
json.dump({'made': nowms, 'ev': S['ev']}, open(os.path.join(sys.argv[4], 'today.json'), 'w'), separators=(',', ':'))
print(len(pts), 'Bureau stations checked;', len(new), 'new or bigger record readings;', len(S['ev']), 'in the last 2 days')
for e in new: print(' ', e['n'], e['what'], e['sc'], e['v'], 'old', e['old'], e['kind'], 'final' if e['final'] else 'so far')
