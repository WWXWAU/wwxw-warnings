"""World rankings, live part (24 Dec, Tom: "make a page like ogimet's ranking ... worldwide").
Every airport weather report (METAR) in the world from aviationweather.gov's cache (free, US government, public
domain), collected every half hour. Keeps 26 h of reports per station in STATE (gzipped json) and writes OUT:
  {made, cont:{cc:continent}, st:[[id, name, cc, lat, lon, tNow, tAt(min), hi24, lo24, gust24(km/h), gustAt(min), rain24(mm)|null, where]]}   where = nearest town (places.py)
Times are minutes since 1970. hi/lo use the reports' temperatures (6+ reports needed).
usage: live.py STATE OUT"""
import csv, gzip, io, json, os, sys, time, urllib.request
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import places as PL
import datetime as dt

UA = {'User-Agent': 'westweatherwatchers.com world rankings'}
def get(u): return urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=90).read()
def num(x):
    try: return float(x)
    except Exception: return None

def conts():
    try:
        import pycountry_convert as pc
        extra = {'EH': 'AF', 'TL': 'AS', 'PN': 'OC', 'SX': 'NA', 'BQ': 'NA', 'UM': 'OC', 'TF': 'AN', 'AQ': 'AN', 'XK': 'EU', 'VA': 'EU'}
        def f(cc):
            if not cc: return None
            try: return pc.country_alpha2_to_continent_code(cc)
            except Exception: return extra.get(cc)
        return f
    except Exception: return lambda cc: None

def main(state_p, out_p):
    now = int(time.time() // 60)
    try: PL.load(os.path.join(os.path.dirname(out_p) or '.', 'places.json.gz'))
    except Exception as e: print('no towns list:', str(e)[:100])
    try: S = json.load(gzip.open(state_p, 'rt'))
    except Exception: S = {'obs': {}, 'meta': {}, 'meta_at': 0}
    if now - S.get('meta_at', 0) > 24 * 60 or not S['meta']:
        st = json.loads(gzip.decompress(get('https://aviationweather.gov/data/cache/stations.cache.json.gz')))
        S['meta'] = {s['icaoId']: [s.get('site') or s['icaoId'], s.get('country') or '', s.get('state') or ''] for s in st if s.get('icaoId')}
        S['meta_at'] = now
    rows = csv.reader(io.StringIO(gzip.decompress(get('https://aviationweather.gov/data/cache/metars.cache.csv.gz')).decode('utf-8', 'replace')))
    head = None; pos = {}
    for r in rows:
        if head is None:
            if r and r[0] == 'raw_text':
                head = r
                for i, h in enumerate(r): pos.setdefault(h, i)
            continue
        if len(r) < len(head) - 5: continue
        g = lambda k: num(r[pos[k]]) if k in pos and pos[k] < len(r) else None
        sid = r[pos['station_id']]
        try: t = int(dt.datetime.strptime(r[pos['observation_time']][:16], '%Y-%m-%dT%H:%M').replace(tzinfo=dt.timezone.utc).timestamp() // 60)
        except Exception: continue
        if t > now + 30 or t < now - 50 * 60: continue
        la, lo = g('latitude'), g('longitude')
        rec = [t, g('temp_c'), g('wind_gust_kt'), g('maxT_c'), g('minT_c'), g('maxT24hr_c'), g('minT24hr_c'), g('pcp6hr_in'), g('pcp24hr_in'), g('wind_speed_kt')]
        a = S['obs'].setdefault(sid, {'ll': [la, lo], 'r': []})
        a['ll'] = [la, lo]
        if not any(x[0] == t for x in a['r']): a['r'].append(rec)
    out = []; cont = {}; cf = conts()
    for sid, a in list(S['obs'].items()):
        a['r'] = sorted([x for x in a['r'] if x[0] >= now - 50 * 60], key=lambda x: x[0])   # 50 h: enough for a full local day anywhere
        if not a['r']: del S['obs'][sid]; continue
        r24 = [x for x in a['r'] if x[0] >= now - 24 * 60]
        if not r24: continue
        name, cc, stt = S['meta'].get(sid, [sid, '', '']); name = ' '.join(str(name).split())
        temps = [x[1] for x in r24 if x[1] is not None and -90 < x[1] < 60]
        his = los = temps   # 24 Dec: the coded 6 h / 24 h max-min groups gave nonsense (-78 C in Nevada), so the reports' own temperatures only
        last = [x for x in r24 if x[1] is not None]
        gs = [(x[2], x[0]) for x in r24 if x[2] is not None and 0 < x[2] < 160]
        g = max(gs) if gs else (None, None)
        p24 = [x[8] for x in r24 if x[8] is not None]
        p6 = {}
        for x in r24:
            if x[7] is not None and dt.datetime.utcfromtimestamp(x[0] * 60).hour % 6 == 0: p6[x[0] // 60] = x[7]
        rain = round(max(p24) * 25.4, 1) if p24 else (round(sum(p6.values()) * 25.4, 1) if len(p6) >= 3 else None)
        # a station needs a few reports to count (a single odd one can't top the list)
        if not temps: continue
        f = lambda v: None if v is None else round(v, 1)
        out.append([sid, name + (', ' + stt if stt and cc in ('US', 'CA') else ''), cc, f(a['ll'][0]), f(a['ll'][1]),
                    f(last[-1][1]) if last else None, last[-1][0] if last else None,
                    f(max(his)) if len(temps) >= 6 else None, f(min(los)) if len(temps) >= 6 else None,
                    round(g[0] * 1.852) if g[0] else None, g[1], rain, PL.where(a['ll'][0], a['ll'][1])])
        if cc and cc not in cont: cont[cc] = cf(cc)
    print('odd temperatures blanked:', neighbours_ok(out, 3, 4, (5, 7, 8)))
    cont['AQ'] = 'AN'
    mdays(S, now, os.path.dirname(out_p) or '.')
    today(S, now, os.path.dirname(out_p) or '.')
    json.dump(S, gzip.open(state_p, 'wt'), separators=(',', ':'))
    json.dump({'made': now, 'cont': cont, 'st': out}, open(out_p, 'w'), separators=(',', ':'))
    print('live: %d stations' % len(out))

def today(S, now, d):
    """25 Dec (Tom: "needs to update as the hours roll by"): each station's own local day so far (midnight by its
    longitude to now), every half hour: d/today.json {made, st:[[id, name, cc, lat, lon, hi, lo, rain, snow, gust, where, last]]}."""
    rows = []
    for sid, a in S['obs'].items():
        la, lo = a['ll']
        if lo is None: continue
        off = int(round(lo / 15.0)) * 60; s0 = (now + off) // 1440 * 1440 - off
        r = [x for x in a['r'] if x[0] >= s0]
        tt = [x[1] for x in r if x[1] is not None and -90 < x[1] < 60]
        if not tt: continue
        gs = [x[2] for x in r if x[2] is not None and 0 < x[2] < 160]
        p6 = [x[7] for x in r if x[7] is not None and dt.datetime.utcfromtimestamp(x[0] * 60).hour % 6 == 0]
        name, cc, stt = S['meta'].get(sid, [sid, '', '']); name = ' '.join(str(name).split())
        rows.append([sid, name + (', ' + stt if stt and cc in ('US', 'CA') else ''), cc, round(la, 2), round(lo, 2), round(max(tt), 1), round(min(tt), 1),
                     round(sum(p6) * 25.4, 1) if p6 else None, None, round(max(gs) * 1.852) if gs else None, PL.where(la, lo), r[-1][0]])
    neighbours_ok(rows, 3, 4, (5, 6))
    json.dump({'made': now, 'st': rows}, open(os.path.join(d, 'today.json'), 'w'), separators=(',', ':'))


def mdays(S, now, d):
    """Daily highs, lows and top gusts from the airport reports, for each station's own local day (offset from its
    longitude), once that day is over: d/mdays/YYYYMMDD.json {d, st:[[id, name, cc, lat, lon, hi, lo, rain, snow, gust]]}.
    A day needs 16+ temperatures from before 6 am to after 6 pm local. Kept 60 days; days.json lists them."""
    os.makedirs(os.path.join(d, 'mdays'), exist_ok=True)
    today = dt.datetime.utcfromtimestamp(now * 60).date()
    for back in (2, 1):
        day = today - dt.timedelta(days=back); key = day.strftime('%Y%m%d')
        d0 = int(dt.datetime(day.year, day.month, day.day, tzinfo=dt.timezone.utc).timestamp() // 60)
        rows = []
        for sid, a in S['obs'].items():
            la, lo = a['ll']
            if lo is None: continue
            off = int(round(lo / 15.0)) * 60; s0 = d0 - off; s1 = s0 + 1440   # local midnight to midnight, in UTC minutes
            if s1 > now - 20: continue
            r = [x for x in a['r'] if s0 <= x[0] < s1]
            tt = [x for x in r if x[1] is not None and -90 < x[1] < 60]
            if len(tt) < 16 or tt[0][0] > s0 + 360 or tt[-1][0] < s0 + 1080: continue
            his = los = [x[1] for x in tt]
            gs = [x[2] for x in r if x[2] is not None and 0 < x[2] < 160]
            p6 = [x[7] for x in r if x[7] is not None and dt.datetime.utcfromtimestamp(x[0] * 60).hour % 6 == 0]
            name, cc, stt = S['meta'].get(sid, [sid, '', '']); name = ' '.join(str(name).split())
            rows.append([sid, name + (', ' + stt if stt and cc in ('US', 'CA') else ''), cc, round(la, 2), round(lo, 2),
                         round(max(his), 1), round(min(los), 1), round(sum(p6) * 25.4, 1) if len(p6) >= 4 else None, None, round(max(gs) * 1.852) if gs else None, PL.where(la, lo)])
        neighbours_ok(rows, 3, 4, (5, 6))
        if len(rows) > 200:
            json.dump({'d': key, 'st': rows}, open(os.path.join(d, 'mdays', key + '.json'), 'w'), separators=(',', ':'))
    cut = (today - dt.timedelta(days=60)).strftime('%Y%m%d')
    have = []
    for f in sorted(os.listdir(os.path.join(d, 'mdays'))):
        if f[:8] < cut: os.remove(os.path.join(d, 'mdays', f)); continue
        have.append([f[:8], len(json.load(open(os.path.join(d, 'mdays', f)))['st'])])
    json.dump({'made': now, 'days': have}, open(os.path.join(d, 'mdays.json'), 'w'), separators=(',', ':'))


def neighbours_ok(rows, ila, ilo, cols, lim=15.0):
    """Blank a temperature that's more than `lim` C away from the middle of the stations within ~300 km (3+ of them):
    a broken sensor (24 Dec: an airport in Virginia at -37 C) can't top the list. Mountains rarely differ that much."""
    import math, statistics
    grid = {}
    for r in rows:
        if r[ila] is None or r[ilo] is None: continue
        grid.setdefault((int(r[ila] // 3), int(r[ilo] // 3)), []).append(r)
    bad = 0
    for c in cols:
        for r in rows:
            v = r[c]
            if v is None or r[ila] is None or r[ilo] is None: continue
            gy, gx = int(r[ila] // 3), int(r[ilo] // 3); near = []
            for dy in (-1, 0, 1):
                for dx in (-1, 0, 1):
                    for q in grid.get((gy + dy, gx + dx), []):
                        if q is r or q[c] is None: continue
                        if 111 * math.hypot(q[ila] - r[ila], (q[ilo] - r[ilo]) * math.cos(math.radians(r[ila]))) < 300: near.append(q[c])
            if len(near) >= 3 and abs(v - statistics.median(near)) > lim: r[c] = None; bad += 1
    return bad


if __name__ == '__main__': main(sys.argv[1], sys.argv[2])
