"""Records: which Bureau sites make up each Live Obs station's history (29 Dec, Tom: "Perth moved but it should still
be associated with Perth, old and new records; same for all similar"). From data/bom-sites-wa-all.json (every WA
site, open or closed).
 - the station now: by WMO number if the Live Obs id has one, else the nearest open site within 3 km (name first)
 - earlier sites joined to it (and to those, in turn) when within 12 km with the same first word in the name, starting
   earlier, and either closing within 3 years of this one opening (a move: Perth Regional Office 1876-1992 -> Perth
   Metro 1993-), or within 1.5 km (a new number at the same place: Perth Airport M.O. -> Perth Airport 2026).
 - each old site joins only one station (the closest succession).
chains(points) -> {live name: [site rows, newest first]}"""
import json, math, re
A = json.load(open('data/bom-sites-wa-all.json'))   # [site, name, start, end, lat, lon, wmo]
BY_WMO = {}
for r in A:
    if r[6] and r[3] is None and '(' not in r[1]: BY_WMO.setdefault(r[6], r)
def km(a, b): return 111 * math.hypot(a[4] - b[4], (a[5] - b[5]) * math.cos(math.radians(a[4])))
def tok(n): return re.split(r'[^A-Z]+', n.upper().replace('MT ', 'MOUNT '))[0]
def current(p):
    w = str(p.get('id') or '').split('.')[-1] if p.get('id') else None
    if w and w in BY_WMO: return BY_WMO[w]
    q = [0, '', 0, None, p['lat'], p['lng']]
    c = [r for r in A if r[3] is None and '(AUTO EVAP)' not in r[1] and km(r, q) <= 3]
    if not c: return None
    t = tok(p['name'])
    c.sort(key=lambda r: (tok(r[1]) != t, km(r, q)))
    return c[0]
def chains(points):
    cur = {}
    for p in points:
        r = current(p)
        if r: cur[p['name']] = r
    # candidate links old -> new
    links = {}
    allsites = {r[0]: r for r in A}
    def preds(n):
        out = []
        for o in A:
            if o[0] == n[0] or not o[2] or not n[2] or o[2] >= n[2] or '(AUTO EVAP)' in o[1] or 'COMPARISON (OLD)' in o[1]: continue
            d = km(o, n)
            if d > 12 or tok(o[1]) != tok(n[1]): continue
            move = o[3] is not None and abs(o[3] - n[2]) <= 3
            same = d <= 1.5 and (o[3] is None or o[3] >= n[2] - 3)   # same place, overlapping (a new number)
            if move or same: out.append((abs((o[3] or n[2]) - n[2]) + d / 10, o))
        return out
    best = {}   # old site -> (score, new site)
    for n in A:
        if '(AUTO EVAP)' in n[1] or 'COMPARISON (OLD)' in n[1]: continue
        for s, o in preds(n):
            if o[0] not in best or s < best[o[0]][0]: best[o[0]] = (s, n[0])
    kids = {}
    for o, (s, n) in best.items(): kids.setdefault(n, []).append(allsites[o])
    out = {}
    for name, r in cur.items():
        ch = [r]; todo = [r]; seen = {r[0]}
        while todo:
            x = todo.pop()
            for o in kids.get(x[0], []):
                if o[0] not in seen: seen.add(o[0]); ch.append(o); todo.append(o)
        out[name] = sorted(ch, key=lambda x: -(x[2] or 0))
    return out
if __name__ == '__main__':
    import sys, urllib.request
    O = json.load(open(sys.argv[1]))
    pts = [p for p in O['points'] if p.get('source') == 'BOM']
    C = chains(pts)
    print(len(pts), 'Bureau stations on Live Obs;', len(C), 'matched to a site;', sum(1 for v in C.values() if len(v) > 1), 'with earlier sites')
    for n, v in sorted(C.items()):
        if len(v) > 1 or n in ('Perth', 'Perth Airport', 'Geraldton Airport', 'Albany Airport', 'Halls Creek', 'Wiluna Airport'):
            print(' ', n, '<-', ' | '.join('%s %s %s-%s' % (x[0], x[1].title(), x[2], x[3] or 'now') for x in v))
    miss = [p['name'] for p in pts if p['name'] not in C]
    print('not matched:', len(miss), miss[:40])
