#!/usr/bin/env python3
"""
West WX Watchers — Today's Ripper Weather: how good is each day's weather across WA (today + 6 days).

A mix of two forecasts (9 Nov 2026):
  BoM     the official town forecasts for 116 WA places (IDW14199, anonymous FTP): max, min, forecast words, icon,
          chance of rain and rain range. These are what the page shows, and they drive temperature, rain and cloud.
  model   Open-Meteo hourly forecasts (best-match models) at those places and on a 0.5° grid, for what BoM's file
          lacks: wind, humidity, sea-breeze timing (the Doctor) and the fly factor.
The map: the model grid's scores, nudged towards the BoM places' scores (inverse-distance, fading out by ~250 km).

Each place and day gets a score 0-100 from the daytime hours (9 am-5 pm):

  temperature   best when the (effective) top is 25-29 °C (24-30 still 94+, "beach weather"); falls away either side
  the Doctor    coastal places within 60 km of the sea: if an onshore breeze of 15+ km/h arrives by 3 pm on a
                hot day and the heat stops climbing, the afternoon counts, not the morning peak
  humidity      sticky days (daytime dew point 16 °C+, e.g. a Broome build-up) lose points
  wind          mean daytime wind over 15 km/h, and gusts of 45 / 60 km/h+, lose points
  rain, storms  daytime rain of 0.3 mm+ loses points; thunderstorms lose more
  cloud         cloud over 40% loses a little, overcast up to 30%
  flies         a rough "fly factor": inland, warm (22-35 °C), light winds (<12 km/h), not too dry or humid

Bands: 0-29 Bit ordinary · 30-49 Not bad · 50-69 Decent · 70-84 Beaut · 85+ Bloody ripper.

    python ripper/ripper.py OUT.json
"""
import datetime as dt
import json
import math
import os
import sys
import time
import re
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
GRID_D = 0.5
LAT0, LAT1, LNG0, LNG1 = -35.5, -13.5, 112.5, 129.0
TOWNS = [('Perth', -31.95, 115.86), ('Mandurah', -32.53, 115.72), ('Bunbury', -33.33, 115.64),
         ('Busselton', -33.65, 115.35), ('Margaret River', -33.95, 115.07), ('Denmark', -34.96, 117.35),
         ('Albany', -34.94, 117.88), ('Esperance', -33.86, 121.89), ('Geraldton', -28.78, 114.61),
         ('Kalbarri', -27.71, 114.17), ('Carnarvon', -24.88, 113.66), ('Exmouth', -21.93, 114.12),
         ('Karratha', -20.74, 116.85), ('Port Hedland', -20.31, 118.6), ('Broome', -17.96, 122.24),
         ('Kununurra', -15.78, 128.74), ('Newman', -23.36, 119.73), ('Kalgoorlie', -30.75, 121.47),
         ('Northam', -31.65, 116.67), ('Merredin', -31.48, 118.28)]
BOM_URL = 'ftp://ftp.bom.gov.au/anon/gen/fwo/IDW14199.xml'
# BoM's weather situation (synoptic) text: the WA overview (north), then the south-west coastal waters
BOM_SYN = ['ftp://ftp.bom.gov.au/anon/gen/fwo/IDW10100.xml', 'ftp://ftp.bom.gov.au/anon/gen/fwo/IDW11130.xml']
# Towns ranked on the page (shown if BoM forecasts them); every BoM place still shapes the map
RANK = ['Perth', 'Mandurah', 'Rockingham', 'Bunbury', 'Busselton', 'Margaret River', 'Collie', 'Denmark', 'Albany',
        'Esperance', 'Hopetoun', 'Geraldton', 'Jurien Bay', 'Kalbarri', 'Carnarvon', 'Exmouth', 'Onslow', 'Karratha',
        'Port Hedland', 'Broome', 'Derby', 'Kununurra', 'Halls Creek', 'Newman', 'Tom Price', 'Meekatharra',
        'Kalgoorlie', 'Northam', 'Merredin', 'Narrogin', 'Katanning', 'Norseman']
# BoM forecast icon codes
BOM_ICON = {1: 'sun', 2: 'sun', 14: 'sun', 3: 'partly', 6: 'partly', 9: 'partly', 13: 'partly', 4: 'cloud', 10: 'cloud',
            8: 'rain', 11: 'rain', 12: 'rain', 15: 'rain', 17: 'rain', 18: 'rain', 16: 'storm', 19: 'storm'}
BOM_CLOUD = {'sun': 10, 'partly': 40, 'cloud': 85, 'rain': 80, 'storm': 70}
HOURLY = ['temperature_2m', 'dew_point_2m', 'wind_speed_10m', 'wind_direction_10m', 'wind_gusts_10m',
          'cloud_cover', 'precipitation', 'weather_code', 'et0_fao_evapotranspiration', 'shortwave_radiation']   # 10 variables: still one call per place (fog on the 0.5 deg grid goes by dew point)
DAY_H = range(9, 18)          # 9 am - 5 pm
BANDS = [(85, 'Bloody ripper'), (70, 'Beaut'), (50, 'Decent'), (30, 'Not bad'), (0, 'Bit ordinary')]


def log(*a):
    print(*a, flush=True)


# ---------------------------------------------------------------- WA shape and coast
def wa_rings():
    g = json.load(open(os.path.join(ROOT, 'wxvideo', 'aus_states.json')))['Western Australia']
    polys = g['coordinates'] if g['type'] == 'MultiPolygon' else [g['coordinates']]
    return [p[0] for p in polys]


def inside(x, y, ring):
    c, j = False, len(ring) - 1
    for i in range(len(ring)):
        xi, yi = ring[i]; xj, yj = ring[j]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / ((yj - yi) or 1e-12) + xi:
            c = not c
        j = i
    return c


def km(la1, lo1, la2, lo2):
    return math.hypot((la1 - la2) * 111.2, (lo1 - lo2) * 111.2 * math.cos(math.radians((la1 + la2) / 2)))


def bearing(la1, lo1, la2, lo2):
    """Compass bearing (deg) from point 1 towards point 2."""
    y = (lo2 - lo1) * math.cos(math.radians((la1 + la2) / 2)); x = la2 - la1
    return (math.degrees(math.atan2(y, x)) + 360) % 360


# ---------------------------------------------------------------- forecast
def fetch(points, hourly=None, soft=False):
    """Open-Meteo hourly forecast for [(lat, lng)], in batches. Returns a list (same order) of hourly dicts.
    A batch that keeps failing is split in two and tried again; with soft=True, places that still fail come back
    with no data (None) instead of stopping the run."""
    out = []
    for i in range(0, len(points), 50):
        out += fetch_batch(points[i:i + 50], hourly or HOURLY, soft, i // 50)
        time.sleep(7)
    return out


def fetch_batch(chunk, hourly, soft, label, tries=6):
    q = {'latitude': ','.join('%.2f' % p[0] for p in chunk), 'longitude': ','.join('%.2f' % p[1] for p in chunk),
         'hourly': ','.join(hourly), 'timezone': 'Australia/Perth', 'forecast_days': 7, 'wind_speed_unit': 'kmh'}
    url = 'https://api.open-meteo.com/v1/forecast?' + urllib.parse.urlencode(q)
    # Open-Meteo's free limit is 600 location-calls a minute: ~1,000 points sent in quick batches ran into
    # "429 Too Many Requests" from 14 Nov 2026, so batches are spaced out and a 429 waits out the minute
    for attempt in range(tries):
        try:
            d = json.loads(urllib.request.urlopen(url, timeout=90).read())
            return [x['hourly'] for x in (d if isinstance(d, list) else [d])]
        except Exception as e:  # noqa: BLE001
            if attempt == tries - 1:
                if len(chunk) > 1:       # e.g. 500s or cut-off replies for one batch (25 Nov 2026): try it in halves
                    log('  batch %s failing: trying it in halves' % label)
                    h = len(chunk) // 2
                    return fetch_batch(chunk[:h], hourly, soft, '%sa' % label, 3) + fetch_batch(chunk[h:], hourly, soft, '%sb' % label, 3)
                if soft:
                    log('  no forecast for %.2f, %.2f' % chunk[0])
                    return [{'time': None, **{v: [None] * 168 for v in hourly}}]
                raise
            wait = 65 if '429' in str(e) else 5 * (attempt + 1)
            log('  retry batch %s in %d s: %s' % (label, wait, e)); time.sleep(wait)


# ---------------------------------------------------------------- BoM town forecasts
def norm(s):
    return re.sub(r'[^a-z0-9 ]', '', s.lower().replace('mt ', 'mount ').replace('&', 'and')).strip()


def fetch_bom():
    """{place name: {'date': {'tmax','tmin','precis','icon','pop','hi'}}} from BoM's WA town forecasts."""
    for attempt in range(3):
        try:
            x = urllib.request.urlopen(BOM_URL, timeout=90).read().decode('utf-8', 'replace'); break
        except Exception as e:  # noqa: BLE001
            if attempt == 2: raise
            log('  BoM retry: %s' % e); time.sleep(10)
    out = {}
    for m in re.finditer(r'<area aac="[^"]+" description="([^"]+)" type="location"[^>]*>(.*?)</area>', x, re.S):
        name, body, days = m.group(1), m.group(2), {}
        for f in re.finditer(r'<forecast-period[^>]*start-time-local="(\d{4}-\d\d-\d\d)[^"]*"[^>]*>(.*?)</forecast-period>', body, re.S):
            b = f.group(2)
            g = lambda pat: (re.search(pat, b) or [None, None])[1]
            tx, tn, ic, pop, rng = (g(r'air_temperature_maximum[^>]*>(-?\d+)'), g(r'air_temperature_minimum[^>]*>(-?\d+)'),
                                     g(r'forecast_icon_code">(\d+)'), g(r'probability_of_precipitation">(\d+)%'),
                                     g(r'precipitation_range">([^<]+)'))
            hi = re.findall(r'(\d+(?:\.\d+)?)', rng or '')
            days[f.group(1)] = {'tmax': int(tx) if tx else None, 'tmin': int(tn) if tn else None,
                                'precis': (g(r'type="precis">([^<]+)') or '').strip(), 'icon': BOM_ICON.get(int(ic), 'partly') if ic else None,
                                'pop': int(pop) if pop else 0, 'hi': float(hi[-1]) if hi else 0.0}
        out[name] = days
    return out


def bom_coords(names):
    """(lat, lng) for BoM place names from the GeoNames WA places list (TOWNS as a backup)."""
    P = json.load(open(os.path.join(ROOT, 'data', 'wa_places.json')))
    T = {n: (la, lo) for n, la, lo in TOWNS}
    out, miss = {}, []
    for n in names:
        k = norm(re.sub(r'\s+(MO|Airport|Aero|AWS|Mine)$', '', n))
        if n in T: out[n] = T[n]
        elif k in P: out[n] = (P[k][0], P[k][1])
        else: miss.append(n)
    if miss: log('BoM places not located (left out): ' + ', '.join(miss))
    return out


def fetch_synoptic():
    """BoM's weather situation sentences (deduplicated), or []."""
    out = []
    for u in BOM_SYN:
        try:
            x = urllib.request.urlopen(u, timeout=60).read().decode('utf-8', 'replace')
            m = re.search(r'<text type="synoptic_situation">(.*?)</text>', x, re.S)
            if m:
                t = re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', ' ', m.group(1))).strip().replace('. while', ', while')
                if t and t not in out: out.append(t)
        except Exception as e:  # noqa: BLE001
            log('BoM situation not read (%s): %s' % (u.rsplit('/', 1)[-1], e))
    return out


# ---------------------------------------------------------------- the day in brief (for reports)
def wind_words(w):
    return 'light winds' if w < 12 else 'a gentle breeze' if w < 20 else 'a fresh breeze' if w < 30 else 'strong winds'


def day_name(d, i):
    return 'today' if i == 0 else 'tomorrow' if i == 1 else 'on ' + dt.date.fromisoformat(d).strftime('%A')


def region_of(lat, lng):
    """A rough WA region name for a town, for the write-up."""
    if lat > -20: return 'the Kimberley'
    if lat > -26: return 'the Pilbara' if lng < 122 else 'the interior'
    if lng >= 121: return 'the Goldfields' if lat > -33 else 'the south-east'
    if lat > -30.5: return 'the Midwest'
    if lng < 116.3 and lat > -32.8: return 'the Perth area'
    if lat < -34: return 'the south coast'
    return 'the south-west' if lng < 117.5 else 'the Wheatbelt'


def setup_words(syn, pick, d_i, lead_names=None):
    """Our own plain-English take on the weather pattern (never quoting the source), tied to where the pick town is."""
    low = syn.lower()
    sent = [x.strip() for x in re.split(r'(?<=\.)\s+', low) if x.strip()]
    def has(*w): return any(all(k in x for k in w) for x in sent)
    lat, lng = pick.get('lat', -30), pick.get('lng', 117)
    high = has('ridge') or has('high')
    front = has('cold front') or has('front')
    trough = has('trough', 'eastern') or has('trough', 'interior') or has('trough', 'inland')
    wct = has('west coast trough')
    north_low = has('low pressure', 'pilbara') or has('low pressure', 'north') or has('low', 'kimberley')
    lead, rest = None, []
    if high: lead = 'high pressure over the south-west is keeping things settled and dry, with mostly light winds'
    if front: rest.append('a cold front brings a few showers to the far south')
    if trough: rest.append('an inland trough keeps the interior hotter and more unsettled')
    if wct: rest.append('a west coast trough brings hotter days and easterly winds near the coast')
    if north_low: rest.append('low pressure keeps the north hot, humid and stormy')
    if not lead and not rest: return []
    parts = ([lead] if lead else []) + rest
    if len(parts) == 1: txt = parts[0]
    elif lead: txt = lead + ', while ' + ' and '.join(rest[:2])
    else: txt = ', '.join(rest[:-1]) + ' and ' + rest[-1]
    out = 'The set-up: ' + txt + '.'
    under_high = high and lat < -26 and lng < 121 and not (front and lat < -34)
    if under_high: out += ' %s sits under the high, which is why %s %s out on top.' % (region_of(lat, lng)[0].upper() + region_of(lat, lng)[1:], lead_names or pick['n'], 'come' if lead_names and ' and ' in lead_names else 'comes')
    elif north_low and lat < -22: out += ' %s is well clear of the stormy north.' % pick['n']
    return [out]


def precis_phrase(p):
    """BoM's short forecast as words in a sentence: 'Shower or two. Possible storm.' -> 'a shower or two, maybe a storm'."""
    parts = [x.strip().lower() for x in re.split(r'\.\s*', p or '') if x.strip()]
    fix = {'shower or two': 'a shower or two', 'storm': 'a storm', 'possible storm': 'maybe a storm', 'possible shower': 'maybe a shower',
           'showers': 'showers', 'rain': 'rain', 'thunderstorm': 'a thunderstorm', 'possible thunderstorm': 'maybe a thunderstorm',
           'possible storm later': 'maybe a storm later', 'showers easing': 'showers easing'}
    parts = [fix.get(x, x) for x in parts]
    return ', '.join(parts)


def brief(towns, d_i, d, synoptic):
    """A short write-up of the day: the best towns and why, BoM's weather situation, and where to avoid."""
    R = sorted([t for t in towns if t['days'][d_i]], key=lambda t: -t['days'][d_i]['s'])
    if len(R) < 5: return ''
    a, b = R[0], R[1]; ra, rb = a['days'][d_i], b['days'][d_i]
    sky = (ra['precis'] or 'fine').rstrip('.').lower()
    out = []
    if abs(ra['tmax'] - rb['tmax']) <= 2 and ra['s'] - rb['s'] <= 5:
        out.append('%s and %s lead the way %s: %s, around %d° with %s.' % (a['n'], b['n'], day_name(d, d_i), sky, ra['tmax'], wind_words(ra['wind'])))
        rest = R[2:5]; lead = '%s and %s' % (a['n'], b['n'])
    else:
        out.append('%s is the pick of WA %s: %s, %d° with %s.' % (a['n'], day_name(d, d_i), sky, ra['tmax'], wind_words(ra['wind'])))
        rest = R[1:4]; lead = a['n']
    behind = '%s, %s and %s are not far behind.' % tuple(t['n'] for t in rest)
    if synoptic and d_i <= 1:   # the Bureau's situation is about now: only for today and tomorrow
        out += setup_words(' '.join(synoptic), a, d_i, lead)
    out.append(behind)
    named = set(t['n'] for t in R[:2] + rest)
    doc = [t for t in R[:8] if t['days'][d_i]['doctor'] and t['n'] in named]   # only a town already mentioned
    if doc:
        h = doc[0]['days'][d_i]['doctor']
        out.append('On the coast the sea breeze should reach %s by about %s, taking the edge off the afternoon.'
                   % (doc[0]['n'], '%d am' % h if h < 12 else '12 pm' if h == 12 else '%d pm' % (h - 12)))
    worst = R[-1]; rw = worst['days'][d_i]; why = []
    if rw['tmax'] >= 36: why.append('%d° heat' % rw['tmax'])
    if 'Sticky' in rw['notes']: why.append('sticky air')
    if rw['icon'] in ('storm', 'rain') and rw.get('precis'): why.append(precis_phrase(rw['precis']))
    if 'Windy' in rw['notes']: why.append('strong winds')
    if rw['tmax'] < 18: why.append('a cool %d°' % rw['tmax'])
    if why:
        out.append('Least appealing: %s, with %s.' % (worst['n'], ' and '.join(why[:2])))   # e.g. "40° heat and a shower or two, maybe a storm"
    return ' '.join(out)


# ---------------------------------------------------------------- the score
def band(s):
    return next(n for t, n in BANDS if s >= t)


def score_day(h, idx, coast_km, to_coast, bom=None):
    """Score one place for one day. h = hourly dict, idx = the list indexes of that day's hours (0-23).
    bom = BoM's forecast for that place and day, if any: its max, min, rain and sky replace the model's."""
    g = lambda k, i: h[k][i] if h[k][i] is not None else None
    day = [i for i in idx if int(h['time'][i][11:13]) in DAY_H]
    if len(day) < 6: return None
    T = [g('temperature_2m', i) for i in day]; Dp = [g('dew_point_2m', i) for i in day]
    W = [g('wind_speed_10m', i) for i in day]; Wd = [g('wind_direction_10m', i) for i in day]
    G = [g('wind_gusts_10m', i) for i in day]; C = [g('cloud_cover', i) for i in day]
    P = [g('precipitation', i) for i in day]; Code = [g('weather_code', i) for i in day]
    if None in T: return None
    hrs = [int(h['time'][i][11:13]) for i in day]
    allT = [g('temperature_2m', i) for i in idx if g('temperature_2m', i) is not None]
    tmax, tmin = max(allT), min(allT)
    peak = max(T)
    # the Doctor: an onshore 15+ km/h breeze arriving 11 am-3 pm on a hot coastal day, after which it stops heating up
    doctor, eff = None, peak
    if coast_km is not None and coast_km <= 60 and peak >= 30:
        onshore = lambda k: (W[k] or 0) >= 15 and Wd[k] is not None and abs(((Wd[k] - to_coast) + 180) % 360 - 180) <= 75
        for k in range(1, len(day)):
            if 11 <= hrs[k] <= 15 and onshore(k) and not onshore(k - 1):
                before, after = max(T[:k + 1]), T[k:]
                if max(after) <= before + 1.0:
                    doctor = hrs[k]
                    eff = 0.35 * before + 0.65 * (sum(after) / len(after))
                break
    if bom and bom.get('tmax') is not None:   # BoM's max, lowered by the Doctor as much as the model's afternoon was
        eff = bom['tmax'] - (peak - eff); tmax = bom['tmax']; peak = bom['tmax']
    if bom and bom.get('tmin') is not None: tmin = bom['tmin']
    # temperature: 1 for 25-29 °C, falling away either side
    t = eff
    st = 1.0 if 25 <= t <= 29 else max(0.0, 1 - (25 - t) * 0.06) if t < 25 else max(0.0, 1 - (t - 29) * 0.09)   # 24-30 still scores 94+
    dp = sum(x for x in Dp if x is not None) / max(1, len([x for x in Dp if x is not None]))
    humid = 0.0 if dp < 16 else min(0.65, (dp - 16) * 0.075)   # dew point 24+ (a build-up day) loses most of it
    wmean = sum(x or 0 for x in W) / len(W); gmax = max(x or 0 for x in G)
    windp = min(0.5, max(0.0, (wmean - 15) * 0.02)) + (0.15 if gmax >= 60 else 0.05 if gmax >= 45 else 0)
    rain = sum(x or 0 for x in P)
    storm = any(c is not None and c >= 95 for c in Code)
    rainp = 0.0 if rain < 0.3 else 0.3 if rain < 1 else 0.45 if rain < 5 else 0.6
    rainp += 0.1 if storm else 0
    cmean = sum(x or 0 for x in C) / len(C)
    if bom and bom.get('icon'):   # BoM's chance of rain, rain range and sky instead of the model's
        pop = bom['pop']; storm = bom['icon'] == 'storm' or 'storm' in bom['precis'].lower()
        rainp = 0.0 if pop < 20 else 0.1 if pop < 40 else 0.25 if pop < 60 else 0.4 if pop < 80 else 0.55
        rainp += (0.05 if bom['hi'] >= 5 else 0) + (0.15 if storm else 0)
        rain = bom['hi'] if pop >= 40 else 0.0
        cmean = BOM_CLOUD[bom['icon']]
    cloudp = max(0.0, (cmean - 40) / 60 * 0.3)
    flies = coast_km is not None and coast_km > 80 and 22 <= peak <= 35 and wmean < 12 and 2 <= dp <= 16 and rain < 1
    s = st * (1 - humid) * (1 - min(0.6, windp)) * (1 - min(0.7, rainp)) * (1 - cloudp) - (0.08 if flies else 0)
    s = int(round(max(0, min(1, s)) * 100))
    icon = 'storm' if storm else 'rain' if rain >= 1 else 'cloud' if cmean > 70 else 'partly' if cmean > 35 else 'sun'
    if bom and bom.get('icon'): icon = bom['icon']
    notes = []
    if doctor: notes.append('Doctor in about %s' % ('%d am' % doctor if doctor < 12 else '12 pm' if doctor == 12 else '%d pm' % (doctor - 12)))
    if humid >= 0.15: notes.append('Sticky')
    if windp >= 0.15: notes.append('Windy')
    if not bom:
        if storm: notes.append('Storms')
        elif rain >= 1: notes.append('Showers')
    if flies: notes.append('Flies about')
    if eff >= 36: notes.append('Scorcher')
    elif eff < 18: notes.append('Cool')
    es = lambda t: math.exp(17.625 * t / (243.04 + t))
    rh = max(1, min(100, round(100 * es(dp) / es(peak))))   # afternoon humidity, at the day's top temperature
    return {'s': s, 'tmax': round(tmax), 'tmin': round(tmin), 'dp': round(dp), 'rh': rh, 'wind': round(wmean), 'gust': round(gmax),
            'rain': round(rain, 1), 'icon': icon, 'doctor': doctor, 'notes': notes,
            'precis': (bom or {}).get('precis') or '', 'pop': (bom or {}).get('pop')}


def simplify(ring, tol):
    """Douglas-Peucker on a [lng, lat] ring (degrees)."""
    if len(ring) < 4: return ring
    keep = [False] * len(ring); keep[0] = keep[-1] = True; stack = [(0, len(ring) - 1)]
    while stack:
        a, b = stack.pop(); (x1, y1), (x2, y2) = ring[a], ring[b]; dmax, k = 0, -1
        L = math.hypot(x2 - x1, y2 - y1)
        for i in range(a + 1, b):
            x0, y0 = ring[i]
            d = (abs((y2 - y1) * x0 - (x2 - x1) * y0 + x2 * y1 - y2 * x1) / L) if L > 1e-9 else math.hypot(x0 - x1, y0 - y1)   # closed ring: first = last
            if d > dmax: dmax, k = d, i
        if dmax > tol: keep[k] = True; stack += [(a, k), (k, b)]
    return [[round(p[0], 3), round(p[1], 3)] for p, kk in zip(ring, keep) if kk]


def write_geo(path):
    """The page's map outlines: WA and the neighbouring states, simplified (drawn without map tiles)."""
    g = json.load(open(os.path.join(ROOT, 'wxvideo', 'aus_states.json')))
    out = {}
    for name in ('Western Australia', 'Northern Territory', 'South Australia'):
        gj = g[name]; polys = gj['coordinates'] if gj['type'] == 'MultiPolygon' else [gj['coordinates']]
        rings = [simplify(p[0], 0.02) for p in polys]
        out[name] = [r for r in rings if len(r) >= 4 and (max(x for x, _ in r) - min(x for x, _ in r)) > 0.08]
    # BoM forecast districts (as on the other pages): simplified boundaries and a label spot well inside each
    try:
        dd = json.load(open(os.path.join(ROOT, 'data', 'districts.json')))['districts']
        out['districts'] = []
        for d in dd:
            rings = [simplify(r, 0.03) for r in d['rings']]
            rings = [r for r in rings if len(r) >= 4]
            if not rings: continue
            big = max(rings, key=lambda r: (max(x for x, _ in r) - min(x for x, _ in r)) * (max(y for _, y in r) - min(y for _, y in r)))
            out['districts'].append({'n': d['name'], 'r': rings, 'at': label_spot(big)})
    except Exception as e:  # noqa: BLE001
        log('Districts not added: %s' % e)
    with open(path, 'w') as fh:
        json.dump(out, fh, separators=(',', ':'))


def label_spot(ring):
    """A point well inside a ring: of a 24 x 24 sample, the inside point furthest from the edge."""
    xs = [x for x, _ in ring]; ys = [y for _, y in ring]
    def inside(x, y):
        c = False
        for (x1, y1), (x2, y2) in zip(ring, ring[1:] + ring[:1]):
            if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1: c = not c
        return c
    def edge(x, y):
        best = 1e9
        for (x1, y1), (x2, y2) in zip(ring, ring[1:] + ring[:1]):
            dx, dy = x2 - x1, y2 - y1; L = dx * dx + dy * dy
            t = 0 if L == 0 else max(0, min(1, ((x - x1) * dx + (y - y1) * dy) / L))
            best = min(best, math.hypot(x - x1 - t * dx, y - y1 - t * dy))
        return best
    bx = None; bd = -1
    for i in range(24):
        for j in range(24):
            x = min(xs) + (i + 0.5) * (max(xs) - min(xs)) / 24; y = min(ys) + (j + 0.5) * (max(ys) - min(ys)) / 24
            if inside(x, y):
                d = edge(x, y)
                if d > bd: bd, bx = d, [round(x, 2), round(y, 2)]
    return bx or [round(sum(xs) / len(xs), 2), round(sum(ys) / len(ys), 2)]


def backfill(h, today, todo):
    """Start the tally from 1 Jan: the same score from Open-Meteo's archived model forecasts (no BoM words for past days)."""
    rings = wa_rings()
    coast = [(p[1], p[0]) for r in rings for p in r[::3] if p[0] < 128.95]
    where = {n: (la, lo) for n, la, lo in todo}
    names = [n for n, _, _ in todo]
    start = today[:4] + '-01-01'
    end = (dt.date.fromisoformat(today) - dt.timedelta(days=1)).isoformat()
    if end < start: h['filled_to'] = end; h['filled_names'] = sorted(set(h.get('filled_names', [])) | set(names)); return
    got = 0
    names = names[:40]   # at most 40 towns a run, so a run stays short; the rest follow next run
    for i in range(0, len(names), 4):
        chunk = names[i:i + 4]
        q = {'latitude': ','.join('%.2f' % where[n][0] for n in chunk), 'longitude': ','.join('%.2f' % where[n][1] for n in chunk),
             'hourly': ','.join(HOURLY), 'timezone': 'Australia/Perth', 'start_date': start, 'end_date': end, 'wind_speed_unit': 'kmh'}
        url = 'https://historical-forecast-api.open-meteo.com/v1/forecast?' + urllib.parse.urlencode(q)
        for attempt in range(4):
            try:
                d = json.loads(urllib.request.urlopen(url, timeout=300).read()); break
            except Exception as e:  # noqa: BLE001
                if attempt == 3: raise
                log('  back-fill retry: %s' % e); time.sleep(10 * (attempt + 1))
        for n, x in zip(chunk, d if isinstance(d, list) else [d]):
            hh = x['hourly']; la, lo = where[n]
            best = min(coast, key=lambda c: (c[0] - la) ** 2 + ((c[1] - lo) * math.cos(math.radians(la))) ** 2)
            ck, cb = km(la, lo, *best), bearing(la, lo, *best)
            by = {}
            for k, t in enumerate(hh['time']): by.setdefault(t[:10], []).append(k)
            for day, idx in by.items():
                if day in h['days'] and n in h['days'][day]: continue
                try:
                    r = score_day(hh, idx, ck, cb)
                except Exception:  # noqa: BLE001
                    r = None
                if r: h['days'].setdefault(day, {})[n] = [r['s'], r['tmax']]; got += 1
        h['filled_names'] = sorted(set(h.get('filled_names', [])) | set(chunk))   # done, even if a later batch fails
        time.sleep(1)
    h['filled_to'] = end; h['filled_names'] = sorted(set(h.get('filled_names', [])) | set(names))
    log('Tally: back-filled %d town-days, %s to %s' % (got, start, end))


def record_day(path, date, towns):
    """The tally: each town's score for the day, kept from the morning runs (before noon AWST), when the
    day's forecast is freshest and complete. ripper-history.json: {"days": {"2026-11-09": {"Northam": [score, top], ...}}}"""
    now = dt.datetime.now(dt.timezone(dt.timedelta(hours=8)))
    try:
        h = json.load(open(path))
    except Exception:  # noqa: BLE001
        h = {'days': {}}
    want = [(t['n'], t['lat'], t['lng']) for t in towns]
    todo = [w for w in want if w[0] not in set(h.get('filled_names', []))]
    if todo:
        try:
            backfill(h, date, todo)
        except Exception as e:  # noqa: BLE001
            log('Tally: back-fill failed (%s); trying again next run' % e)
    if date != now.strftime('%Y-%m-%d') or (now.hour >= 12 and date in h['days']):
        log('Tally: %s kept as it was' % date)
    else:
        h['days'][date] = {t['n']: [t['days'][0]['s'], t['days'][0]['tmax']] for t in towns if t['days'] and t['days'][0]}
        log('Tally: recorded %s (%d towns, %d days kept)' % (date, len(h['days'][date]), len(h['days'])))
    with open(path, 'w') as fh:
        json.dump(h, fh, separators=(',', ':'), sort_keys=True)


# ---------------------------------------------------------------- farm forecast (site/ag): ET and spraying weather
AG_FINE = {'lat0': -35.5, 'lat1': -27.0, 'lng0': 114.0, 'lng1': 124.0, 'd': 0.25}   # the farming areas at ~25 km
AG_VARS = ['temperature_2m', 'dew_point_2m', 'wind_speed_10m', 'cloud_cover', 'et0_fao_evapotranspiration', 'visibility',
           'shortwave_radiation', 'soil_temperature_6cm']
AG_HOURS = list(range(5, 21))   # 5 am to 8 pm
AG_ABC = '0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz-_'   # one character per value; '_' = no data


def delta_t(t, td):
    """Delta T (dry bulb minus wet bulb, deg C) from temperature and dew point (wet bulb: Stull 2011)."""
    if t is None or td is None: return None
    rh = 100 * math.exp(17.625 * td / (243.04 + td)) / math.exp(17.625 * t / (243.04 + t))
    rh = max(1.0, min(100.0, rh))
    tw = (t * math.atan(0.151977 * math.sqrt(rh + 8.313659)) + math.atan(t + rh) - math.atan(rh - 1.676331)
          + 0.00391838 * rh ** 1.5 * math.atan(0.023101 * rh) - 4.686035)
    return max(0.0, t - tw)


def ag_code(v):
    return '_' if v is None else AG_ABC[max(0, min(62, int(round(v))))]


def night(gh, times, d, lc=None):
    """Frost and fog for the night before day d (6 pm to 9 am). For each point: the lowest air temperature, a rough
    ground (grass) temperature (clear, calm nights run several degrees colder at the ground than in the screen),
    a frost class (0 none, 1 possible, 2 likely, 3 severe) and a fog class (0 none, 1 possible, 2 likely)."""
    i0 = next(i for i, x in enumerate(times) if x.startswith(d))
    hrs = [i for i in range(i0 - 6, i0 + 10) if 0 <= i < len(times)]
    fog_hrs = [i for i in range(i0 - 3, i0 + 10) if 0 <= i < len(times)]
    tn, gt, fr, fg, tnr, gtr, rv = [], [], [], [], [], [], []
    for h in gh:
        T = h['temperature_2m']
        vals = [(T[i], i) for i in hrs if T[i] is not None]
        if len(vals) < 8:
            tn.append('_'); gt.append('_'); fr.append('_'); fg.append('_'); tnr.append('_'); gtr.append('_'); rv.append(None); continue
        t, i = min(vals)
        c = h['cloud_cover'][i] if h['cloud_cover'][i] is not None else 50
        w = h['wind_speed_10m'][i] if h['wind_speed_10m'][i] is not None else 10
        off = 3.5 if c < 25 and w < 8 else 2.5 if c < 50 and w < 12 else 1.0 if c < 80 else 0.3
        g = t - off
        rv.append((round(t, 1), round(g, 1))); tnr.append(ag_code(t + 20)); gtr.append(ag_code(g + 20))
        # live from 9 Dec 2026: the low corrected by what earlier nights showed at the BoM and DPIRD stations (lowcal):
        # paddocks run colder than the models think, most on clear, still nights. Frost classes stay on the grass temperature.
        tc = t - (lc['a'] + lc['b'] * (t - g)) if lc else t
        tn.append(ag_code(tc + 20)); gt.append(ag_code(min(g, tc) + 20))
        fr.append('3' if g <= -2 else '2' if g <= 0 else '1' if g <= 2 else '0')
        f = 0
        for k in fog_hrs:
            tk, dk, wk = T[k], h['dew_point_2m'][k], h['wind_speed_10m'][k]
            vis = h.get('visibility', [None] * len(times))[k]
            if vis is not None and vis < 1000: f = 2
            elif tk is not None and dk is not None and wk is not None:
                if tk - dk <= 0.6 and wk <= 6: f = max(f, 2)
                elif (vis is not None and vis < 4000) or (tk - dk <= 1.5 and wk <= 9): f = max(f, 1)
        fg.append(str(f))
    return ''.join(tn), ''.join(gt), ''.join(fr), ''.join(fg), ''.join(tnr), ''.join(gtr), rv


def asce_daily(lat, doy, T, Td, U, Rsw, tall):
    """ASCE standardized reference ET for a day (mm): short crop (grass, ETo: Cn 900, Cd 0.34) or tall crop
    (alfalfa/lucerne, ETr: Cn 1600, Cd 0.38), from hourly temperature and dew point (C), 10 m wind (km/h) and
    shortwave radiation (W/m2). Elevation taken as 300 m."""
    if len(T) < 20 or len(Rsw) < 20: return None
    tx, tn = max(T), min(T); tm = (tx + tn) / 2
    e = lambda t: 0.6108 * math.exp(17.27 * t / (t + 237.3))
    es = (e(tx) + e(tn)) / 2; ea = sum(e(x) for x in Td) / len(Td)
    rs = sum(Rsw) * 24 / len(Rsw) * 3600 / 1e6                                     # MJ/m2/day
    phi = math.radians(lat); dr = 1 + 0.033 * math.cos(2 * math.pi * doy / 365); dl = 0.409 * math.sin(2 * math.pi * doy / 365 - 1.39)
    ws = math.acos(max(-1, min(1, -math.tan(phi) * math.tan(dl))))
    ra = 24 * 60 / math.pi * 0.082 * dr * (ws * math.sin(phi) * math.sin(dl) + math.cos(phi) * math.cos(dl) * math.sin(ws))
    rso = (0.75 + 2e-5 * 300) * ra
    fcd = max(0.05, min(1.0, 1.35 * min(rs / rso, 1) - 0.35)) if rso > 0 else 0.5
    rnl = 4.901e-9 * fcd * (0.34 - 0.14 * math.sqrt(max(ea, 0))) * (((tx + 273.16) ** 4 + (tn + 273.16) ** 4) / 2)
    rn = 0.77 * rs - rnl
    u2 = sum(U) / len(U) / 3.6 * 4.87 / math.log(67.8 * 10 - 5.42)
    gam = 0.000665 * 101.3 * ((293 - 0.0065 * 300) / 293) ** 5.26
    dlt = 2503 * math.exp(17.27 * tm / (tm + 237.3)) / (tm + 237.3) ** 2
    cn, cd = (1600, 0.38) if tall else (900, 0.34)
    return max(0.0, (0.408 * dlt * rn + gam * cn / (tm + 273) * u2 * max(es - ea, 0)) / (dlt + gam * (1 + cd * u2)))


# ---------------------------------------------------------------- ET calibration against DPIRD's measured ET
# Each run keeps our raw (uncorrected) ET forecast for tomorrow at every DPIRD station; once DPIRD has measured that
# day (Live Obs etd / etdt, "yesterday"), the pairs go into ag-etcal.json on site-data. The correction is a factor by
# latitude (2 deg bands, 21 days, the latest counting most), pulled towards 1 until there are enough days (n/(n+5))
# and kept within 0.8-1.25, separately for short and tall crop.
ETCAL_URL = 'https://raw.githubusercontent.com/WWXWAU/wwxw-warnings/site-data/ag-etcal.json'
OBS_URL = 'https://raw.githubusercontent.com/WWXWAU/wwxw-warnings/pages/obs-live.json'
ETCAL_BANDS = [-14, -16, -18, -20, -22, -24, -26, -28, -30, -32, -34, -36]


def etcal_load():
    try: S = json.loads(urllib.request.urlopen(ETCAL_URL + '?t=%d' % time.time(), timeout=60).read())
    except Exception: S = {}
    S.setdefault('fc', {}); S.setdefault('pairs', []); S.setdefault('done', [])
    S.setdefault('lowfc', {}); S.setdefault('lowpairs', []); S.setdefault('lowdone', [])
    try: obs = json.loads(urllib.request.urlopen(OBS_URL + '?t=%d' % time.time(), timeout=60).read())
    except Exception as e: log('ET calibration: no Live Obs (%s)' % e); obs = None
    stations = []
    if obs and obs.get('t', 0) / 1000 > time.time() - 3 * 3600:
        tobs = dt.datetime.fromtimestamp(obs['t'] / 1000, dt.timezone(dt.timedelta(hours=8)))
        yday = (tobs.date() - dt.timedelta(days=1)).isoformat()
        stations = [p for p in obs['points'] if p.get('source') == 'DPIRD']
        F = S['fc'].get(yday)
        if F and yday not in S['done'] and tobs.hour >= 1:
            n = 0
            for p in stations:
                f = F.get(p['name'])
                if f and p.get('etd') is not None and f[0] is not None:
                    S['pairs'].append([yday, round(p['lat'], 2), f[0], p['etd'], f[1], p.get('etdt')]); n += 1
            S['done'].append(yday)
            log('ET calibration: %d stations paired for %s' % (n, yday))
        # overnight lows (BoM and DPIRD, since 6 pm), paired once each morning after 9 am with last evening's forecast
        LOW_ST[:] = [p for p in obs['points'] if p.get('source') in ('BOM', 'DPIRD') and p.get('district') != 'Offshore']
        td = tobs.date().isoformat(); L = S['lowfc'].get(td)
        if L and td not in S['lowdone'] and 9 <= tobs.hour < 17:
            n = 0
            for p in LOW_ST:
                f = L.get(p['name'])
                if f and p.get('tmin') is not None and -10 < p['tmin'] < 40: S['lowpairs'].append([td, f[0], f[1], p['tmin']]); n += 1
            S['lowdone'].append(td); log('Low correction: %d stations paired for the night before %s' % (n, td))
    keep = (dt.date.today() - dt.timedelta(days=30)).isoformat()
    S['pairs'] = [x for x in S['pairs'] if x[0] >= keep]; S['done'] = [d for d in S['done'] if d >= keep]
    S['lowpairs'] = [x for x in S['lowpairs'] if x[0] >= keep]; S['lowdone'] = [d for d in S['lowdone'] if d >= keep]
    S['lowfac'] = lowcal(S['lowpairs'])
    if S['lowfac']: log('Low correction: %(a).2f + %(b).2f x clear-night, from %(n)d station-nights over %(days)d nights' % S['lowfac'])
    # the factors
    today = dt.date.today(); fac = {'s': [], 't': []}
    for c in ETCAL_BANDS:
        for key, fi, mi in (('s', 2, 3), ('t', 4, 5)):
            sw = sf = sm = 0; days = set()
            for x in S['pairs']:
                if abs(x[1] - c) > 2.5 or x[fi] is None or x[mi] is None or x[fi] <= 0.3: continue
                w = 0.93 ** max(0, (today - dt.date.fromisoformat(x[0])).days); sf += w * x[fi]; sm += w * x[mi]; days.add(x[0])
            r = sm / sf if sf > 0 else 1.0; k = len(days) / (len(days) + 5)
            fac[key].append(round(max(0.8, min(1.25, 1 + (r - 1) * k)), 3))
    S['factor'] = {'bands': ETCAL_BANDS, 'short': fac['s'], 'tall': fac['t'], 'days': len(set(x[0] for x in S['pairs']))}
    return S, stations


LOW_ST = []   # BoM and DPIRD stations in the latest Live Obs (etcal_load), for lowrecord
# Seed (9 Dec 2026): learnt by the private farm check over 26 Nov-8 Dec; the ripper's own pairs replace it once there are enough.
LOW_SEED = {'a': 0.35, 'b': 0.5, 'n': 3484, 'days': 11, 'seed': 1}


def lowcal(pairs, days=21):
    """Overnight low correction, error = a + b x (low - grass temperature): the same fit the farm check tested from
    29 Nov (21 nights; b kept within 0-1.5). Needs 5 nights and 500 station-nights, else the seed."""
    keep = (dt.date.today() - dt.timedelta(days=days)).isoformat()
    P = [(x[1] - x[2], x[1] - x[3]) for x in pairs if x[0] >= keep]
    nd = len(set(x[0] for x in pairs if x[0] >= keep))
    if nd < 5 or len(P) < 500: return LOW_SEED
    n = len(P); mx = sum(x for x, _ in P) / n; my = sum(y for _, y in P) / n; vx = sum((x - mx) ** 2 for x, _ in P)
    b = max(0.0, min(1.5, sum((x - mx) * (y - my) for x, y in P) / vx)) if vx else 0.0
    a = max(-3.0, min(3.0, my - b * mx))
    return {'a': round(a, 2), 'b': round(b, 2), 'n': n, 'days': nd}


def lowrecord(S, raws):
    """Keep tonight's uncorrected low and grass temperature at each BoM/DPIRD station, for tomorrow morning's pairing."""
    now = dt.datetime.now(dt.timezone(dt.timedelta(hours=8)))
    d = (now.date() + dt.timedelta(days=1)).isoformat()   # the night before tomorrow
    F = {}
    for p in LOW_ST:
        for R in raws:
            if not R or d not in R.get('low', {}): continue
            best, bd = None, 1e9
            for i, (la, lo) in enumerate(zip(R['lats'], R['lngs'])):
                dd = (la - p['lat']) ** 2 + (lo - p['lng']) ** 2
                if dd < bd: bd, best = dd, i
            if best is not None and bd <= (R['d'] * 0.75) ** 2 and R['low'][d][best]:
                F[p['name']] = list(R['low'][d][best]); break
    if F: S['lowfc'][d] = F
    S['lowfc'] = {k: v for k, v in S['lowfc'].items() if k >= (now.date() - dt.timedelta(days=3)).isoformat()}


def etcal_factor(S, lat, tall):
    B, F = S['factor']['bands'], S['factor']['tall' if tall else 'short']
    if lat >= B[0]: return F[0]
    if lat <= B[-1]: return F[-1]
    for i in range(len(B) - 1):
        if B[i] >= lat >= B[i + 1]:
            f = (B[i] - lat) / (B[i] - B[i + 1]); return F[i] + f * (F[i + 1] - F[i])
    return 1.0


def etcal_record(S, stations, raws):
    """Keep our raw forecast for tomorrow (and today, if not kept yet) at each DPIRD station: the fine grid where it
    has the station, else the 0.5 deg grid."""
    today = dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).date()
    for d in (today.isoformat(), (today + dt.timedelta(days=1)).isoformat()):
        if d == today.isoformat() and d in S['fc']: continue
        F = {}
        for p in stations:
            for R in raws:
                if not R or d not in R['days']: continue
                best, bd = None, 1e9
                for i, (la, lo) in enumerate(zip(R['lats'], R['lngs'])):
                    dd = (la - p['lat']) ** 2 + (lo - p['lng']) ** 2
                    if dd < bd: bd, best = dd, i
                if best is not None and bd <= (R['d'] * 0.75) ** 2:
                    F[p['name']] = [R['days'][d][0][best], R['days'][d][1][best]]; break
        if F: S['fc'][d] = F
    S['fc'] = {d: v for d, v in S['fc'].items() if d >= (today - dt.timedelta(days=3)).isoformat()}


def write_ag(path, nx, ny, inwa, gh, times, dates, box=None, cal=None):
    """ag.json: for every WA grid point, each day's reference ET (FAO-56, short crop, mm) and, hour by hour from 5 am
    to 8 pm, Delta T and 10 m wind. Hourly values are packed one character per point (AG_ABC): Delta T in half
    degrees, wind in km/h."""
    days = []
    g = box or {'lat0': LAT0, 'lng0': LNG0, 'd': GRID_D, 'nx': nx, 'ny': ny}
    lats = [g['lat0'] + (q // nx) * g['d'] for q, w in enumerate(inwa) if w]
    lngs = [g['lng0'] + (q % nx) * g['d'] for q, w in enumerate(inwa) if w]
    raw = {'lats': lats, 'lngs': lngs, 'd': g['d'], 'days': {}}
    for d in dates:
        idx = {int(x[11:13]): i for i, x in enumerate(times) if x.startswith(d)}
        doy = dt.date.fromisoformat(d).timetuple().tm_yday
        et, ett, st, dts, wss = [], [], [], [], []
        for p, h in enumerate(gh):
            col = lambda k: [h[k][i] for i in idx.values() if h.get(k) and h[k][i] is not None]
            T, Td, U, R = col('temperature_2m'), col('dew_point_2m'), col('wind_speed_10m'), [v for v in col('shortwave_radiation') if 0 <= v <= 1400]
            if R:   # ASCE standardized, short and tall crop, from the same inputs
                es_, et_ = asce_daily(lats[p], doy, T, Td, U, R, False), asce_daily(lats[p], doy, T, Td, U, R, True)
            else:   # no radiation (an older run): Open-Meteo's short-crop figure, no tall crop
                e = [v for v in col('et0_fao_evapotranspiration') if 0 <= v <= 1.6]   # a model glitch (one hour of 100+ mm seen) drops out
                es_, et_ = (sum(e) * 24 / len(e) if len(e) >= 20 else None), None
            if es_ is not None and es_ > 20: es_ = None
            if et_ is not None and et_ > 30: et_ = None
            raw['days'].setdefault(d, ([], []))[0].append(None if es_ is None else round(es_, 2)); raw['days'][d][1].append(None if et_ is None else round(et_, 2))
            if cal and es_ is not None: es_ *= etcal_factor(cal, lats[p], False)   # corrected against DPIRD's measured ET
            if cal and et_ is not None: et_ *= etcal_factor(cal, lats[p], True)
            et.append(int(round(es_ * 10)) if es_ is not None else -1)
            ett.append(int(round(et_ * 10)) if et_ is not None else -1)
            S = col('soil_temperature_6cm')
            st.append(ag_code(sum(S) / len(S) + 20) if len(S) >= 20 else '_')   # daily mean soil temperature at 6 cm, +20
        for hr in AG_HOURS:
            i = idx.get(hr)
            dts.append(''.join(ag_code(None if i is None else (lambda v: None if v is None else v * 2)(delta_t(h['temperature_2m'][i], h['dew_point_2m'][i]))) for h in gh))
            wss.append(''.join(ag_code(None if i is None else h['wind_speed_10m'][i]) for h in gh))
        lc = cal.get('lowfac') if cal else None
        tn, gt, fr, fg, tnr, gtr, rv = night(gh, times, d, lc)
        raw.setdefault('low', {})[d] = rv
        days.append({'date': d, 'et': et, 'ett': ett, 'st': ''.join(st), 'dt': dts, 'ws': wss, 'tn': tn, 'gt': gt, 'fr': fr, 'fg': fg})
        if lc and len(days) <= 3: days[-1].update({'tnr': tnr, 'gtr': gtr})   # the uncorrected low, for the private check (agverify)
    out = {'made': dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%MZ'), 'source': 'Open-Meteo (best-match models)',
           'grid': box or {'lat0': LAT0, 'lng0': LNG0, 'd': GRID_D, 'nx': nx, 'ny': ny}, 'mask': ''.join('1' if w else '0' for w in inwa),
           'hours': AG_HOURS, 'abc': AG_ABC, 'days': days, 'etcal': cal['factor'] if cal else None, 'lowcal': cal.get('lowfac') if cal else None}
    with open(path, 'w') as fh:
        json.dump(out, fh, separators=(',', ':'))
    om = [sum(v for v in h['et0_fao_evapotranspiration'][24:48] if v is not None) for h in gh] if all(h.get('et0_fao_evapotranspiration') for h in gh) else []
    ok = [i for i in range(len(gh)) if days[1]['et'][i] >= 0] if len(days) > 1 else []
    log('Wrote %s (%.0f KB): ET day 1 short %.1f-%.1f mm, tall %.1f-%.1f mm%s; soil 6 cm %s' % (path, os.path.getsize(path) / 1024,
        min(v for v in days[0]['et'] if v >= 0) / 10, max(days[0]['et']) / 10,
        min([v for v in days[0]['ett'] if v >= 0] or [0]) / 10, max(days[0]['ett'] or [0]) / 10,
        ('; ours vs Open-Meteo short crop (day 2): mean %+.2f mm' % (sum(days[1]['et'][i] / 10 - om[i] for i in ok) / len(ok))) if om and ok else '',
        'yes' if days[0]['st'].strip('_') else 'none'))
    return raw


def main():
    out_path = sys.argv[1] if len(sys.argv) > 1 else 'ripper.json'
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    rings = wa_rings()
    coast = [(p[1], p[0]) for r in rings for p in r[::3] if p[0] < 128.95]   # (lat, lng); the 129°E border is not coast
    def coast_info(la, lo):
        best = min(coast, key=lambda c: (c[0] - la) ** 2 + ((c[1] - lo) * math.cos(math.radians(la))) ** 2)
        return km(la, lo, *best), bearing(la, lo, *best)
    nx = int(round((LNG1 - LNG0) / GRID_D)) + 1; ny = int(round((LAT1 - LAT0) / GRID_D)) + 1
    grid = [(LAT0 + j * GRID_D, LNG0 + i * GRID_D) for j in range(ny) for i in range(nx)]
    inwa = [any(inside(lo, la, r) for r in rings) for la, lo in grid]
    pts = [p for p, w in zip(grid, inwa) if w]
    bom = fetch_bom()
    where = bom_coords(list(bom))
    places = [n for n in bom if n in where]
    log('Grid %dx%d, %d points in WA; BoM: %d places, %d located' % (nx, ny, len(pts), len(bom), len(places)))
    t0 = time.time()
    hourly = fetch([where[n] for n in places] + pts)
    log('Model forecast fetched in %.0f s' % (time.time() - t0))
    ph, gh = hourly[:len(places)], hourly[len(places):]
    dates = sorted({x[:10] for x in ph[0]['time']})[:7]
    by_date = {d: [i for i, x in enumerate(ph[0]['time']) if x.startswith(d)] for d in dates}
    cinfo = [coast_info(la, lo) for la, lo in pts]
    pinfo = {n: coast_info(*where[n]) for n in places}
    # every BoM place, every day: the model-only score and the mixed (BoM) score; their difference nudges the map
    pl = {n: [(score_day(h, by_date[d], *pinfo[n]), score_day(h, by_date[d], *pinfo[n], bom=bom[n].get(d))) for d in dates]
          for n, h in zip(places, ph)}
    days = []
    for d_i, d in enumerate(dates):
        idx = by_date[d]; s = []; k = 0
        resid = [(where[n][0], where[n][1], v[d_i][1]['s'] - v[d_i][0]['s']) for n, v in pl.items()
                 if v[d_i][0] and v[d_i][1] and bom[n].get(d)]
        for w, (la, lo) in zip(inwa, grid):
            if not w: s.append(-1); continue
            r = score_day(gh[k], idx, *cinfo[k]); k += 1
            if not r: s.append(-1); continue
            num = den = 0.0
            for rla, rlo, dv in resid:
                dk = km(la, lo, rla, rlo); wgt = 1.0 / (dk * dk + 400.0)
                num += wgt * dv; den += wgt
            den += 1.0 / (250.0 * 250.0)          # far from any BoM place the nudge fades to nothing
            s.append(int(max(0, min(100, round(r['s'] + num / den)))))
        days.append({'date': d, 's': s})
    towns = []
    seen = set()
    for bn in places:   # every town in BoM's WA forecasts
        n = re.sub(r'\s+(MO|Airport|Aero|AWS)$', '', bn).strip()
        if norm(n) in seen: continue
        seen.add(norm(n))
        towns.append({'n': n, 'lat': round(where[bn][0], 3), 'lng': round(where[bn][1], 3), 'days': [v[1] for v in pl[bn]]})
    log('Towns ranked: %d' % len(towns))
    syn = fetch_synoptic()
    log('BoM situation: ' + ' | '.join(syn))
    for d_i, d in enumerate(dates):
        days[d_i]['brief'] = brief(towns, d_i, d, syn)
    log('Brief, day 1: ' + days[0]['brief'])
    for d_i, d in enumerate(dates):
        ranked = sorted([t for t in towns if t['days'][d_i]], key=lambda t: -t['days'][d_i]['s'])
        log('%s: ' % d + ', '.join('%s %d (%s°)' % (t['n'], t['days'][d_i]['s'], t['days'][d_i]['tmax']) for t in ranked[:6])
            + ' ... ' + ', '.join('%s %d' % (t['n'], t['days'][d_i]['s']) for t in ranked[-3:]))
    out = {'made': dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%MZ'), 'source': 'BoM town forecasts + Open-Meteo',
           'grid': {'lat0': LAT0, 'lng0': LNG0, 'd': GRID_D, 'nx': nx, 'ny': ny},
           'bands': [[t, n] for t, n in BANDS], 'days': days, 'towns': towns}
    with open(out_path, 'w') as fh:
        json.dump(out, fh, separators=(',', ':'))
    write_geo(os.path.join(os.path.dirname(os.path.abspath(out_path)), 'ripper-geo.json'))
    try:
        try: cal, dstations = etcal_load()
        except Exception as e: log('ET calibration not loaded: %s' % e); cal, dstations = None, []
        if cal: log('ET calibration: %d days; short %s; tall %s' % (cal['factor']['days'], cal['factor']['short'], cal['factor']['tall']))
        rc = write_ag(os.path.join(os.path.dirname(os.path.abspath(out_path)), 'ag.json'), nx, ny, inwa, gh, ph[0]['time'], dates, cal=cal)
        # the farming areas again on a 0.25 deg grid (about 25 km), fetched with just the variables the farm page uses
        fb = AG_FINE; fnx = int(round((fb['lng1'] - fb['lng0']) / fb['d'])) + 1; fny = int(round((fb['lat1'] - fb['lat0']) / fb['d'])) + 1
        fgrid = [(fb['lat0'] + j * fb['d'], fb['lng0'] + i * fb['d']) for j in range(fny) for i in range(fnx)]
        fin = [any(inside(lo, la, r) for r in rings) for la, lo in fgrid]
        fpts = [p for p, w in zip(fgrid, fin) if w]
        t1 = time.time()
        fh = fetch(fpts, AG_VARS, soft=True)
        log('Farm forecast, fine grid: %d points fetched in %.0f s' % (len(fpts), time.time() - t1))
        rf = write_ag(os.path.join(os.path.dirname(os.path.abspath(out_path)), 'ag-fine.json'), fnx, fny, fin, fh, next(x['time'] for x in fh if x.get('time')), dates,
                      {'lat0': fb['lat0'], 'lng0': fb['lng0'], 'd': fb['d'], 'nx': fnx, 'ny': fny}, cal=cal)
        if cal:
            etcal_record(cal, dstations, [rf, rc])
            lowrecord(cal, [rf, rc])
            with open(os.path.join(os.path.dirname(os.path.abspath(out_path)), 'ag-etcal.json'), 'w') as fh2:
                json.dump(cal, fh2, separators=(',', ':'))
    except Exception as e:  # noqa: BLE001  (the farm forecast never stops Ripper Weather)
        log('Farm forecast not written: %s' % e)
    record_day(os.path.join(os.path.dirname(os.path.abspath(out_path)), 'ripper-history.json'), dates[0], towns)
    log('Wrote %s (%.0f KB) and the map outlines' % (out_path, os.path.getsize(out_path) / 1024))


if __name__ == '__main__':
    main()
