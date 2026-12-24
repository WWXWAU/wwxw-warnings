"""World rankings, daily part: NOAA GHCN-Daily (free, public domain; tens of thousands of stations worldwide, a few
days behind). Reads the year file from NOAA's AWS copy only when it has changed (Last-Modified kept in DIR/ghcn.txt),
keeps the last 45 days as DIR/days/YYYYMMDD.json:
  {d, st:[[id, name, cc, lat, lon, tmax, tmin, rain, snow_depth_cm, null]]}   (rain-only stations with 0 mm left out)
and DIR/days.json {made, days:[[YYYYMMDD, stations]], cont:{cc:continent}}.
usage: days.py DIR [force]"""
import gzip, io, json, os, subprocess, sys, time, urllib.request
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import places as PL
import datetime as dt

B = 'https://noaa-ghcn-pds.s3.amazonaws.com/'
UA = {'User-Agent': 'westweatherwatchers.com world rankings'}
KEEP = 45
FIX = {'Burma': 'MM', 'Korea, South': 'KR', 'Korea, North': 'KP', 'Congo (Kinshasa)': 'CD', 'Congo (Brazzaville)': 'CG', 'Russia': 'RU',
       'Iran': 'IR', 'Syria': 'SY', 'Laos': 'LA', 'Vietnam': 'VN', 'Bolivia': 'BO', 'Venezuela': 'VE', 'Tanzania': 'TZ', 'Moldova': 'MD',
       'Macedonia': 'MK', 'Czech Republic': 'CZ', 'Cape Verde': 'CV', "Cote D'Ivoire": 'CI', 'Swaziland': 'SZ', 'Micronesia, Federated States of': 'FM',
       'Turkey': 'TR', 'Brunei': 'BN', 'Taiwan': 'TW', 'Falkland Islands (Islas Malvinas)': 'FK', 'Antarctica': 'AQ', 'Kosovo': 'XK',
       'Bahamas, The': 'BS', 'Gambia, The': 'GM', 'Virgin Islands (U.S.)': 'VI', 'Wake Island': 'UM', 'Johnston Atoll': 'UM', 'Midway Islands}': 'UM',
       'Midway Islands': 'UM', 'Palmyra Atoll': 'UM', 'Jarvis Island': 'UM', 'Federated States of Micronesia': 'FM', 'Reunion': 'RE'}

def get(u): return urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=300).read()
def head(u): return urllib.request.urlopen(urllib.request.Request(u, headers=UA, method='HEAD'), timeout=60).headers.get('Last-Modified', '')

def iso_of(names):
    import pycountry
    out = {}
    for code, nm in names.items():
        if nm in FIX: out[code] = FIX[nm]; continue
        n2 = nm.split(' [')[0].split(' (')[0]
        try: out[code] = pycountry.countries.lookup(n2).alpha_2
        except Exception:
            try: out[code] = pycountry.countries.search_fuzzy(n2)[0].alpha_2
            except Exception: out[code] = ''
    return out

def tidy(n):
    n = ' '.join(n.split()).title()
    for a, b in ((' Ap', ' Airport'), (' Intl', ' Intl'), (' Aero', ' Aero')): pass
    return n

def main(d, force=False):
    os.makedirs(os.path.join(d, 'days'), exist_ok=True)
    yr = dt.datetime.utcnow().year
    lm = head(B + 'csv.gz/by_year/%d.csv.gz' % yr)
    old = open(os.path.join(d, 'ghcn.txt')).read().strip() if os.path.exists(os.path.join(d, 'ghcn.txt')) else ''
    if lm == old and not force: print('GHCN unchanged (%s)' % lm); return
    cut = (dt.datetime.utcnow() - dt.timedelta(days=KEEP)).strftime('%Y%m%d')
    names = {l[:2]: l[3:].strip() for l in get(B + 'ghcnd-countries.txt').decode('latin-1').splitlines() if len(l) > 3}
    iso = iso_of(names)
    PL.load(os.path.join(d, 'places.json.gz'))
    st = {}
    for l in get(B + 'ghcnd-stations.txt').decode('latin-1').splitlines():
        if len(l) < 71: continue
        st[l[:11]] = [tidy(l[41:71]), iso.get(l[:2], ''), round(float(l[12:20]), 3), round(float(l[21:30]), 3)]
    # stream the year (and last year early in January) and keep the last KEEP days
    D = {}
    files = ['%d.csv.gz' % yr] + (['%d.csv.gz' % (yr - 1)] if cut[:4] < str(yr) else [])
    want = {'TMAX': 0, 'TMIN': 1, 'PRCP': 2, 'SNWD': 3}
    for fn in files:
        p = subprocess.Popen('curl -sSL %scsv.gz/by_year/%s | zcat' % (B, fn), shell=True, stdout=subprocess.PIPE, text=True, bufsize=1 << 20)
        for line in p.stdout:
            x = line.split(',')
            if len(x) < 7 or x[1] < cut or x[2] not in want or x[5]: continue   # x[5] = quality flag: any flag = failed a check
            v = int(x[3]); k = want[x[2]]
            if k < 2:
                v = v / 10.0
                if not -90 < v < 60: continue
            elif k == 2: v = v / 10.0
            else: v = v / 10.0   # mm -> cm
            D.setdefault(x[1], {}).setdefault(x[0], [None, None, None, None])[k] = v
        p.wait()
    idx = []
    for day, S in sorted(D.items()):
        rows = []
        for sid, v in S.items():
            if sid not in st: continue
            if v[0] is None and v[1] is None and not (v[2] or v[3]): continue
            rows.append([sid] + st[sid] + v + [None, PL.where(st[sid][2], st[sid][3])])   # gust (airport days only), nearest town
        json.dump({'d': day, 'st': rows}, open(os.path.join(d, 'days', day + '.json'), 'w'), separators=(',', ':'))
        idx.append([day, len(rows)])
    for f in os.listdir(os.path.join(d, 'days')):
        if f[:8] < cut: os.remove(os.path.join(d, 'days', f))
    try:
        import pycountry_convert as pc
        cont = {}
        for c in set(iso.values()):
            try: cont[c] = pc.country_alpha2_to_continent_code(c)
            except Exception: pass
        cont['AQ'] = 'AN'
    except Exception: cont = {}
    # newest day often has only a few countries in yet: keep it, the page says how many stations
    json.dump({'made': int(time.time() // 60), 'days': idx, 'cont': cont}, open(os.path.join(d, 'days.json'), 'w'), separators=(',', ':'))
    open(os.path.join(d, 'ghcn.txt'), 'w').write(lm)
    print('days:', idx[-5:])

if __name__ == '__main__': main(sys.argv[1], len(sys.argv) > 2)
