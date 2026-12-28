"""Records: merge the ISD chunks and check each station's top gust/pressure days against neighbours (29 Dec).
A day counts only if a station within 300 km with data that day agrees: pressure within 10 hPa; gust at least
45% as strong (skipped where no neighbour has gusts). Otherwise the next day down is tried.
usage: isd_merge.py PARTS_DIR OUT.json"""
import glob, json, math, sys
A = json.load(open('data/bom-sites-wa-all.json'))
W = {}
for r in A:
    if r[6]: W.setdefault(r[6], [r[4], r[5], r[1], r[0]])
D = {}
for f in glob.glob(sys.argv[1] + '/*-daily.json'): D.update(json.load(open(f)))
HI = {'gust': True, 'pmin': False, 'pmax': True}
def km(a, b): return 111 * math.hypot(W[a][0] - W[b][0], (W[a][1] - W[b][1]) * math.cos(math.radians(W[a][0])))
NB = {s: [t for t in D if t != s and t in W and s in W and km(s, t) < 300] for s in D}
out = {}; dropped = []
for s, dd in D.items():
    r = {}
    for k, hi in HI.items():
        ser = dd.get(k) or {}
        if not ser: continue
        good = {}
        for day, v in sorted(ser.items(), key=lambda x: -x[1] if hi else x[1]):
            nb = [D[t][k][day] for t in NB.get(s, []) if k in D[t] and day in D[t][k]]
            ok = True
            if k == 'gust': ok = not nb or max(nb) >= 0.45 * v or v < 90
            else: ok = bool(nb) and min(abs(v - x) for x in nb) <= 10   # pressure needs a neighbour to agree
            if not ok:
                if len(dropped) < 400: dropped.append((W[s][2], k, v, day, nb[:3]))
                continue
            good[day] = v
            if len(good) >= 400: break
        if not good: continue
        items = sorted(good.items(), key=lambda x: (-x[1] if hi else x[1], x[0]))
        m = [None] * 12
        for day, v in items:
            i = int(day[5:7]) - 1
            if m[i] is None: m[i] = [v, day]
        yrs = sorted(set(d[:4] for d in ser))
        r[k] = {'all': [items[0][1], items[0][0]], 'm': m, 'y0': int(yrs[0]), 'ny': len(yrs)}
    if r: out[s] = r
json.dump(out, open(sys.argv[2], 'w'), separators=(',', ':'))
print(len(out), 'stations;', len(dropped), 'days left out as faulty (first 25):')
for x in dropped[:25]: print('  ', x)
