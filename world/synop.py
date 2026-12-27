"""World rankings: the weather-service station reports (SYNOP, "AAXX") from around the world, as Ogimet uses them.
27 Dec 2026 (Tom: our list differed from Ogimet's: Telfer 43.5, Marble Bar 42.9 etc. weren't on ours, and our airport
snapshots are whole degrees and miss the peak between reports).

Source: the US National Weather Service's rolling copy of the worldwide SYNOP bulletins (tgftp DS.synop, ~300 files,
free, public domain) and its station list (nsd_bbsss.txt). Every half hour: read the bulletins, keep 50 h of reports
per station in STATE (gzipped json), and write OUT:
  {made, st:[[id, name, cc, lat, lon, tNow, tAt, hi24, lo24, g24, r24, where, hiT, loT, gT, rT]]}
  tNow/tAt = latest temperature and its time (minutes since 1970); hi24/lo24/g24/r24 = the last 24 hours (temperatures
  and the measured max/min groups, highest gust, 24 h rain); hiT/loT/gT/rT = the station's own local day so far.
usage: synop.py STATE OUT
"""
import concurrent.futures as cf
import datetime as dt
import gzip
import json
import os
import re
import sys
import time
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import places as PL   # noqa: E402

BASE = 'https://tgftp.nws.noaa.gov/SL.us008001/DF.an/DC.sflnd/DS.synop/'
FIVE = re.compile(r'^[0-9/]{5}$')
UA = {'User-Agent': 'westweatherwatchers.com world rankings'}


def get(u, tries=3):
    for k in range(tries):
        try: return urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=60).read()
        except Exception:
            if k == tries - 1: raise
            time.sleep(2 * (k + 1))


def stations():
    """WMO id -> [name, lat, lon] from the NWS station list."""
    def deg(s):
        m = re.match(r'(\d+)-(\d+)(?:-(\d+))?([NSEW])', s.strip())
        if not m: return None
        v = int(m.group(1)) + int(m.group(2)) / 60 + (int(m.group(3) or 0)) / 3600
        return round(-v if m.group(4) in 'SW' else v, 3)
    out = {}
    for l in get('https://tgftp.nws.noaa.gov/data/nsd_bbsss.txt').decode('latin-1').splitlines():
        x = l.split(';')
        if len(x) < 9: continue
        la, lo = deg(x[7]), deg(x[8])
        if la is None or lo is None: continue
        nm = ' '.join(x[3].split(',')[0].split()); nm = nm.title() if nm.isupper() else nm
        out[x[0] + x[1]] = [nm, la, lo]
    return out


def t10(g):   # 'snTTT' tenths with a sign digit
    if '/' in g[1:5] or g[1] not in '019': return None
    v = int(g[2:5]) / 10.0
    return -v if g[1] == '1' else v


def rain(rrr):   # RRR code -> mm
    if '/' in rrr: return None
    v = int(rrr)
    if v == 990: return 0.0
    if v >= 991: return (v - 990) / 10.0
    return float(v)


def parse(text, now):
    """Yield (station, time_min, T, Tmax, Tmin, gust_kmh, rain24_mm, rain6_mm[(hours, mm)])."""
    text = re.sub(r'#+\d*#+', ' ', text)
    for bul in text.split('AAXX')[1:]:
        tok = bul.split()
        if not tok or not re.match(r'^\d{4}[0134/]$', tok[0]): continue
        dd, hh, iw = int(tok[0][:2]), int(tok[0][2:4]), tok[0][4]
        if not (1 <= dd <= 31 and hh <= 23): continue
        d0 = now.replace(day=1)
        try:
            when = dt.datetime(now.year, now.month, dd, hh, tzinfo=dt.timezone.utc)
        except ValueError: continue
        if when > now + dt.timedelta(hours=3):   # last month's day number
            pm = d0 - dt.timedelta(days=1)
            try: when = dt.datetime(pm.year, pm.month, dd, hh, tzinfo=dt.timezone.utc)
            except ValueError: continue
        tm = int(when.timestamp() // 60)
        kt = iw in '34'
        for rep in ' '.join(tok[1:]).split('='):
            g = rep.split()
            if len(g) < 3 or not re.match(r'^\d{5}$', g[0]) or 'NIL' in g[1:3]: continue
            sid = g[0]; i = 3
            if len(g) > 2 and re.match(r'^[0-9/]{5}$', g[2]) and g[2][3:5] == '99' and len(g) > 3 and g[3].startswith('00'): i = 4
            T = Tx = Tn = gust = r24 = None; r6 = []
            sec = 1; after55 = False
            for x in g[i:]:
                if x in ('333', '555', '444', '222'):
                    sec = {'333': 3, '555': 5, '444': 4, '222': 2}[x]; continue
                if sec in (2, 4, 5) or not FIVE.match(x): continue
                d = x[0]
                if sec == 1:
                    if d == '1' and T is None: T = t10(x)
                    elif d == '6' and x[4] in '12345678' and '/' not in x[1:4]:
                        mm = rain(x[1:4]); hrs = {'1': 6, '2': 12, '3': 18, '4': 24, '5': 1, '6': 2, '7': 3, '8': 9}[x[4]]
                        if mm is not None: r6.append((hrs, mm))
                elif sec == 3:
                    if x.startswith('55'): after55 = True; continue
                    if not after55 and d == '1' and Tx is None: Tx = t10(x)
                    elif not after55 and d == '2' and Tn is None: Tn = t10(x)
                    elif d == '7' and '/' not in x[1:]:
                        v = int(x[1:]); r24 = 0.0 if v == 9999 else v / 10.0
                    elif x[:3] in ('910', '911') and '/' not in x[3:]:
                        ff = int(x[3:])
                        if ff < 99: gust = max(gust or 0, round(ff * (1.852 if kt else 3.6)))
            yield sid, tm, T, Tx, Tn, gust, r24, r6


def main(state_p, out_p):
    now = dt.datetime.now(dt.timezone.utc); nm = int(now.timestamp() // 60)
    try: S = json.load(gzip.open(state_p, 'rt'))
    except Exception: S = {'obs': {}, 'meta': {}, 'meta_at': 0}
    if nm - S.get('meta_at', 0) > 7 * 1440 or not S['meta'] or not S.get('bom'):
        S['meta'] = stations(); S['meta_at'] = nm
        # 28 Dec: the NWS list is out of date for Australia (94316 is Paraburdoo, not Nullagine; 94206 Fitzroy Crossing,
        # not Koolan Island): the Bureau's own station list wins for its stations
        try:
            B = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'data', 'bom-sites-au.json')))
            def tidy(n):
                n = ' '.join(w.capitalize() if not re.match(r'^(AWS|RAAF|PAL|MO)$', w) else w for w in n.replace('M.O.', 'MO').split())
                return re.sub(r'\bAero\b', 'Airport', n)
            for w, b in B.items(): S['meta'][w] = [tidy(b[2]), b[0], b[1]]
            S['bom'] = len(B)
        except Exception as e: print('Bureau station list not read:', e)
    idx = get(BASE).decode('latin-1')
    files = sorted(set(re.findall(r'sn\.\d{4}\.txt', idx)))
    with cf.ThreadPoolExecutor(12) as ex:
        texts = list(ex.map(lambda f: (get(BASE + f) or b'').decode('latin-1', 'replace'), files))
    n = 0
    for text in texts:
        for sid, tm, T, Tx, Tn, gu, r24, r6 in parse(text, now):
            if sid not in S['meta'] or tm < nm - 50 * 60 or tm > nm + 60: continue
            a = S['obs'].setdefault(sid, [])
            rec = [tm, T, Tx, Tn, gu, r24, r6]
            for k, old in enumerate(a):   # the same report again (bulletins repeat / are corrected): keep the fuller one
                if old[0] == tm:
                    if sum(v is not None for v in rec[1:6]) > sum(v is not None for v in old[1:6]): a[k] = rec
                    break
            else:
                a.append(rec); n += 1
    PL.load(os.path.join(os.path.dirname(out_p) or '.', 'places.json.gz'))
    ok = lambda v: v is not None and -90 < v < 60
    out = []
    for sid, a in list(S['obs'].items()):
        a[:] = sorted([r for r in a if r[0] >= nm - 50 * 60], key=lambda r: r[0])
        if not a: del S['obs'][sid]; continue
        name, la, lo = S['meta'][sid]
        r24 = [r for r in a if r[0] >= nm - 24 * 60]
        off = int(round(lo / 15.0)) * 60; s0 = (nm + off) // 1440 * 1440 - off   # the station's local midnight
        rt = [r for r in a if r[0] >= s0]
        def hilo(rs, maxmin_from=None):
            his = [r[1] for r in rs if ok(r[1])] + [r[2] for r in rs if ok(r[2]) and (maxmin_from is None or r[0] >= maxmin_from[0])]
            los = [r[1] for r in rs if ok(r[1])] + [r[3] for r in rs if ok(r[3]) and (maxmin_from is None or r[0] >= maxmin_from[1])]
            return (max(his) if his else None), (min(los) if los else None)
        def rain_of(rs, day=False):
            r = [x[5] for x in rs if x[5] is not None]
            if r and not day: return r[-1]
            six = {}
            for x in rs:
                for hrs, mm in x[6]:
                    if hrs == 24 and not day: return mm
                    if hrs == 6: six[x[0]] = mm
            return round(sum(six.values()), 1) if len(six) >= 4 else None
        hi, lw = hilo(r24); hiT, loT = hilo(rt, (s0 + 12 * 60, s0 + 6 * 60))   # today's max/min groups only once they cover today
        g24 = max([r[4] for r in r24 if r[4]] or [0]) or None; gT = max([r[4] for r in rt if r[4]] or [0]) or None
        last = [r for r in a if ok(r[1])]
        if not (r24 or rt): continue
        f = lambda v: None if v is None else round(v, 1)
        out.append([sid, name, PL.country(la, lo), la, lo, f(last[-1][1]) if last else None, last[-1][0] if last else None,
                    f(hi), f(lw), g24, rain_of(r24), PL.where(la, lo), f(hiT), f(loT), gT, rain_of(rt, True)])
    for r in out:   # "120 km SW of Telfer" for Telfer itself: the town's point is off, the station is the place
        w0 = r[11] or ''; nm0 = r[1].split()[0].lower()
        if ' of ' in w0 and len(nm0) > 3 and w0.split(' of ', 1)[1].lower().startswith(nm0): r[11] = w0.split(' of ', 1)[1]
    import live as LV
    bad = LV.neighbours_ok(out, 3, 4, (5, 7, 8, 12, 13))
    json.dump(S, gzip.open(state_p, 'wt'), separators=(',', ':'))
    json.dump({'made': nm, 'st': out}, open(out_p, 'w'), separators=(',', ':'))
    print('synop: %d files, %d new reports, %d stations, %d odd temperatures blanked' % (len(files), n, len(out), bad))


if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2])
