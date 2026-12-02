"""
WA weather balloons (radiosondes) for the outlook nowcast and the Skew-T views (Nov 2026).

The Bureau launches balloons at about 7 am and 7 pm WST (23 and 11 UTC; some stations at 00/12 UTC). The same data
goes out on the international weather network, and the University of Wyoming upper-air archive republishes it as
text within an hour or two of launch. We read that (weather.uwyo.edu), not the Bureau's website.

  python grid1/sondes.py out/sondes.json

For each station, the newest flight in the last 15 hours: every level thinned to about 10 hPa (pressure, height,
temperature, dew point, wind direction and speed in km/h), and the values at the outlook's levels.
"""
import datetime as dt, json, re, sys, time, urllib.request

STATIONS = {   # WMO id: (name, lat, lng)
    '94610': ('Perth Airport', -31.93, 115.98), '94802': ('Albany', -34.94, 117.80), '94638': ('Esperance', -33.83, 121.89),
    '94403': ('Geraldton', -28.80, 114.70), '94302': ('Learmonth', -22.24, 114.10), '94312': ('Port Hedland', -20.37, 118.63),
    '94203': ('Broome', -17.95, 122.24), '94461': ('Giles', -25.03, 128.30), '94637': ('Kalgoorlie', -30.78, 121.45),
    '94212': ('Halls Creek', -18.23, 127.66), '94430': ('Meekatharra', -26.61, 118.54), '94300': ('Carnarvon', -24.89, 113.67),
    '94646': ('Forrest', -30.84, 128.11)}
LEVELS = [1000, 925, 850, 700, 500, 300, 250, 200]
URL = 'https://weather.uwyo.edu/wsgi/sounding?datetime=%s&id=%s&type=TEXT:LIST'


def log(*a): print(*a, flush=True)


def fetch(sid, when):
    url = URL % (when.strftime('%Y-%m-%d%%20%H:00:00'), sid)
    for k in range(3):
        try:
            return urllib.request.urlopen(url, timeout=60).read().decode('utf-8', 'replace')
        except Exception as e:  # noqa: BLE001
            if k == 2: log('  %s %s: %s' % (sid, when, e)); return ''
            time.sleep(5)


def parse(html, when, tol=3):
    m = re.search(r'Observations for Station (\d+) at (\d+) UTC (\d+) (\w+) (\d{4})', html)
    if not m: return None
    got = dt.datetime.strptime('%s %s %s %s' % (m.group(3), m.group(4), m.group(5), m.group(2)), '%d %b %Y %H').replace(tzinfo=dt.timezone.utc)
    if abs((got - when).total_seconds()) > tol * 3600: return None   # the site gives the nearest flight
    pre = re.search(r'<PRE>(.*?)</PRE>', html, re.S | re.I)
    rows = []
    for ln in (pre.group(1) if pre else html).splitlines():
        if not re.match(r'^\s*\d{3,4}\.\d', ln): continue
        f = lambda a, b: (ln[a:b].strip() or None)
        try:
            p = float(f(0, 7)); z = f(7, 14); T = f(14, 21); Td = f(21, 28); d = f(42, 49); s = f(49, 56)
            rows.append([p, None if z is None else int(float(z)), None if T is None else float(T), None if Td is None else float(Td),
                         None if d is None else int(float(d)), None if s is None else round(float(s) * 3.6)])   # m/s -> km/h
        except ValueError:
            continue
    rows = [r for r in rows if r[2] is not None]
    if len(rows) < 20 or rows[-1][0] > 400: return None   # too short to use (burst early)
    return got, rows


def at(rows, p, i):
    """Value i (2 temp, 3 dew) at pressure p, interpolated in log-pressure."""
    import math
    for a, b in zip(rows, rows[1:]):
        if a[0] >= p >= b[0] and a[i] is not None and b[i] is not None:
            if a[0] == b[0]: return a[i]
            w = (math.log(a[0]) - math.log(p)) / (math.log(a[0]) - math.log(b[0]))
            return round(a[i] + w * (b[i] - a[i]), 1)
    return None


def thin(rows, step=10):
    out, last = [], None
    for r in rows:
        if last is None or last - r[0] >= step or r is rows[-1]:
            out.append(r); last = r[0]
    return out


REGULAR_UTC = {0, 11, 12, 23}   # the usual launch hours; anything else is an extra (out-of-cycle) release


def main():
    """Every run (Tom, 2 Dec: don't miss out-of-cycle releases on unstable days): the archive is asked at 3-hour steps
    back over the window, and it answers with the flight nearest each time, so every flight is found, whatever hour it
    went up. Window: the last 6 hours on the daytime runs, the last 26 at night and first thing, so the gaps are covered.
    'st' = each station's newest flight in the last 15 hours (the nowcast); 'all' = every flight found (the library)."""
    path = sys.argv[1] if len(sys.argv) > 1 else 'sondes.json'
    now = dt.datetime.now(dt.timezone.utc).replace(minute=0, second=0, microsecond=0)
    win = 26 if now.hour in (13, 22, 23, 0, 1) or '--full' in sys.argv else 6
    probes = [now - dt.timedelta(hours=h) for h in range(1, win + 1, 3)]
    try: old = json.load(open(path))
    except Exception: old = {}
    out = {'made': now.strftime('%Y-%m-%dT%H:%MZ'), 'src': 'University of Wyoming upper-air archive (WMO radiosonde data, Bureau of Meteorology flights)', 'st': {}, 'all': {}}
    cut15 = now - dt.timedelta(hours=15)
    for sid, (name, lat, lng) in STATIONS.items():
        found = {}
        for when in probes:
            r = parse(fetch(sid, when), when, 4)
            if r:
                got, rows = r
                if got > now or got < now - dt.timedelta(hours=win + 2): continue
                found[got] = rows
        F = []
        for got in sorted(found, reverse=True):
            rows = found[got]
            F.append({'name': name, 'lat': lat, 'lng': lng, 'utc': got.strftime('%Y-%m-%dT%H:00Z'),
                      'awst': (got + dt.timedelta(hours=8)).strftime('%Y-%m-%d %H:00'), 'extra': got.hour not in REGULAR_UTC,
                      'lv': {str(p): [at(rows, p, 2), at(rows, p, 3)] for p in LEVELS}, 'rows': thin(rows)})
            log('%s %-14s %s%s: %d levels, top %.0f hPa' % (sid, name, got.strftime('%d %H UTC'), ' (extra release)' if got.hour not in REGULAR_UTC else '', len(rows), rows[-1][0]))
        if F: out['all'][sid] = F
        prev = (old.get('st') or {}).get(sid)   # keep the last newest flight if this run didn't see a newer one
        best = F[0] if F else None
        if prev and (not best or prev['utc'] > best['utc']): best = prev
        if best and dt.datetime.strptime(best['utc'], '%Y-%m-%dT%H:00Z').replace(tzinfo=dt.timezone.utc) >= cut15:
            out['st'][sid] = best
        elif not F:
            log('%s %-14s no flight found' % (sid, name))
    json.dump(out, open(path, 'w'), separators=(',', ':'))
    log('Saved %s: %d stations, %d flights found this run' % (path, len(out['st']), sum(len(v) for v in out['all'].values())))


if __name__ == '__main__':
    main()
