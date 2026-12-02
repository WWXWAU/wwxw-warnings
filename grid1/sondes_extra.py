"""
Extra (out-of-cycle) weather balloon releases (Dec 2026, Tom: "make sure we don't miss any releases when they do
one out of cycle due to unstable conditions").

  python grid1/sondes_extra.py lib

The University of Wyoming archive answers a request for any hour with the flight that covers it (about 2 hours
either side) and labels it with the hour asked for, not the launch time; outside every flight it answers 400.
So, gently (one station at a time, a pause between requests), it is asked at four in-between hours each day,
04, 07, 16 and 19 UTC (noon, 3 pm, midnight and 3 am WST), once each, after they're 2 hours old. A flight that isn't
one of that day's regular flights (compared by its first readings with the 23/00/11/12 UTC flights) is an extra
release: its launch hour is the middle of the hours the archive gives it for, and it's saved to the library
(<lib>/<year>/<station>-<YYYYMMDDHH>.json, index.json flights + 'extra'), so the balloons page lists and marks it.
Which in-between hours have been asked is kept in <lib>/extra_probed.json.
"""
import datetime as dt, json, os, sys, time
sys.path.insert(0, os.path.dirname(__file__))
import sondes as S

PROBE_UTC = (4, 7, 16, 19)
REG_UTC = (23, 0, 11, 12)


def fp(rows):
    return json.dumps([[r[0], r[1], r[2]] for r in rows[:4]])


def ask(sid, when):
    time.sleep(2)
    return S.parse(S.fetch(sid, when), when, 0)   # the archive labels with the hour asked


def main():
    lib = sys.argv[1]
    ip, pp = os.path.join(lib, 'index.json'), os.path.join(lib, 'extra_probed.json')
    idx = json.load(open(ip)) if os.path.exists(ip) else {}
    done = set(json.load(open(pp))) if os.path.exists(pp) else set()
    now = dt.datetime.now(dt.timezone.utc).replace(minute=0, second=0, microsecond=0)
    due = [now.replace(hour=h) - dt.timedelta(days=d) for d in (0, 1) for h in PROBE_UTC]
    due = sorted(w for w in due if w + dt.timedelta(hours=2) <= now and w >= now - dt.timedelta(hours=26) and w.strftime('%Y%m%d%H') not in done)
    due = due[:2]   # at most two in-between hours a run, so the job stays short
    found = 0
    for when in due:
        for sid, (name, lat, lng) in S.STATIONS.items():
            r = ask(sid, when)
            if not r: continue
            rows = r[1]; f = fp(rows)
            # the regular flights within 4 hours: is it one of them?
            same = False
            for h in range(-4, 5):
                w = when + dt.timedelta(hours=h)
                if w.hour not in REG_UTC: continue
                q = ask(sid, w)
                if q and fp(q[1]) == f: same = True; break
            if same: continue
            span = [when]   # the hours the archive gives this flight for: the launch is in the middle
            for h in (-2, -1, 1, 2):
                w = when + dt.timedelta(hours=h)
                q = ask(sid, w)
                if q and fp(q[1]) == f: span.append(w)
            span.sort(); launch = span[len(span) // 2]
            key = launch.strftime('%Y%m%d%H')
            d = os.path.join(lib, key[:4]); os.makedirs(d, exist_ok=True)
            json.dump({'id': sid, 'name': name, 'lat': lat, 'lng': lng, 'utc': launch.strftime('%Y-%m-%dT%H:00Z'),
                       'awst': (launch + dt.timedelta(hours=8)).strftime('%Y-%m-%d %H:00'), 'rows': S.thin(rows), 'extra': True},
                      open(os.path.join(d, '%s-%s.json' % (sid, key)), 'w'), separators=(',', ':'))
            e = idx.setdefault(sid, {'name': name, 'lat': lat, 'lng': lng, 'flights': []})
            if key not in e['flights']: e['flights'].append(key); e['flights'].sort(reverse=True)
            ex = e.setdefault('extra', [])
            if key not in ex: ex.append(key); ex.sort(reverse=True)
            found += 1
            print('Extra release: %s %s at %s UTC' % (sid, name, key))
        done.add(when.strftime('%Y%m%d%H'))
    json.dump(idx, open(ip, 'w'), separators=(',', ':'))
    json.dump(sorted(done)[-60:], open(pp, 'w'))
    print('Extra releases: %d hour(s) checked, %d found' % (len(due), found))


if __name__ == '__main__':
    main()
