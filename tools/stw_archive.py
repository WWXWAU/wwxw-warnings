"""Keep every Bureau Severe Thunderstorm Warning for WA (12 Dec, Tom: check our severe outlook against the BoM's STWs).

data/stw-archive.json: one entry per warning issue (product + sent time): type, status, sent, expires, hazards and the
area (polygon, coordinates to 0.01 deg). Run after relay.py on every warnings update; `--backfill` walks the git history
of data/warnings.json once. Kept 180 days. The outlook project scores each severe outlook against these areas.
"""
import ast, json, os, subprocess, sys, datetime as dt

OUT = 'data/stw-archive.json'

def norm(v):
    if isinstance(v, str):
        try: return ast.literal_eval(v)
        except Exception: return v
    return v

def rnd(c):
    if isinstance(c, (list, tuple)) and c and isinstance(c[0], (int, float)): return [round(c[0], 2), round(c[1], 2)]
    return [rnd(x) for x in c]

def entries(doc):
    out = []
    for w in (doc or {}).get('warnings', []):
        t = str(w.get('type', ''))
        if 'Severe Thunderstorm' not in t or str(w.get('status', '')).lower() == 'cancelled': continue
        area = norm(w.get('area'))
        if not isinstance(area, dict) or not area.get('coordinates'): continue
        out.append({'k': '%s|%s' % (w.get('product') or w.get('id'), w.get('sent')), 'type': t, 'status': w.get('status'), 'sent': w.get('sent'),
                    'expires': w.get('expires'), 'hazards': norm(w.get('hazards')), 'src': w.get('areaSource'),
                    'area': {'type': area['type'], 'coordinates': rnd(area['coordinates'])}})
    return out

def main():
    have = {}
    if os.path.exists(OUT):
        for e in json.load(open(OUT)).get('warnings', []): have[e['k']] = e
    docs = []
    if '--backfill' in sys.argv:
        for c in subprocess.run(['git', 'log', '--format=%H', '--', 'data/warnings.json'], capture_output=True, text=True).stdout.split():
            t = subprocess.run(['git', 'show', c + ':data/warnings.json'], capture_output=True, text=True).stdout
            try: docs.append(json.loads(t))
            except Exception: pass
    if os.path.exists('data/warnings.json'): docs.append(json.load(open('data/warnings.json')))
    for d in docs:
        for e in entries(d): have.setdefault(e['k'], e)
    cut = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=180)).isoformat()
    L = sorted([e for e in have.values() if (e.get('sent') or '') >= cut], key=lambda e: e.get('sent') or '')
    json.dump({'note': 'Bureau of Meteorology Severe Thunderstorm Warnings for WA, as relayed (areas simplified).', 'warnings': L}, open(OUT, 'w'), separators=(',', ':'))
    print('STW archive: %d warning issues' % len(L))

if __name__ == '__main__':
    main()
