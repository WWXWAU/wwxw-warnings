#!/usr/bin/env python3
"""
West WX Watchers — images for posting a BoM warning: a square post (1080x1080) and a story (1080x1920).

Drawn from the relay's warning record: the warning area on a map of WA (with the listed towns),
the threats (damaging winds, large hail, heavy rain...) and the weather situation from the warning text.
Unofficial: the images say so, and point to bom.gov.au.

    from warnimg import render
    render(item, 'post.png', 'story.png')        # item = one warning from data/warnings.json

    python warnimg.py data/warnings.json OUTDIR  # test: images for every warning in a file
    python warnimg.py data/warnings.json OUTDIR --styles   # the same in every style

Styles (STYLE, or render(..., style=)): 'classic' (light), 'night' (dark map with a glowing area),
'satellite' (NASA Blue Marble relief), 'clouds' (the latest Himawari infrared clouds over a dark relief map),
'poster' (dark map, hazard-striped area and a warning-coloured banner). Imagery comes from NASA GIBS
(free to use with credit); if it can't be fetched the map falls back to 'night'.
"""
import io, json, math, os, re, sys, urllib.request, datetime as dt
from PIL import Image, ImageChops, ImageDraw, ImageEnhance, ImageFilter, ImageFont, ImageOps

HERE = os.path.dirname(os.path.abspath(__file__))
ASSETS = os.path.join(HERE, 'wxvideo')
S = 2                                                   # drawn at twice the size, then scaled down (smooth edges)

BG = (238, 244, 245); TEXT = (14, 42, 51); MUTED = (74, 100, 112); ACCENT = (14, 124, 134)
HEAD = (14, 42, 51); OCEAN = (201, 222, 228); LAND = (246, 249, 248); OTHER = (232, 238, 238); COAST = (110, 138, 148)
DIST = (170, 186, 192)
TYPE_COL = {'Severe Thunderstorm Warning': (242, 194, 0), 'Severe Thunderstorm Warning (Perth Area)': (242, 194, 0),
            'Severe Weather Warning': (255, 145, 0), 'Tropical Cyclone Warning': (229, 57, 53), 'Tropical Cyclone Watch': (171, 71, 188)}
HAZ = {   # label, chip colour
    'very destructive winds': ('Very destructive winds', (136, 14, 14)), 'destructive winds': ('Destructive winds', (183, 28, 28)),
    'damaging winds': ('Damaging winds', (211, 47, 47)), 'gales': ('Gales', (211, 47, 47)),   # winds red, rain blue, hail purple
    'giant hail': ('Giant hail', (69, 39, 160)), 'large hail': ('Large hail', (94, 53, 177)),
    'intense rainfall': ('Intense rainfall', (13, 71, 161)), 'heavy rainfall': ('Heavy rainfall', (21, 101, 192)),
    'tornado': ('Tornadoes', (106, 27, 154)), 'abnormally high tides': ('Abnormally high tides', (0, 105, 92)),
    'damaging surf': ('Damaging surf', (0, 121, 107)),
}

STYLE = os.environ.get('WARN_STYLE', '')                       # one style for both images, if set
POST_STYLE = os.environ.get('WARN_POST_STYLE', 'light')       # default: the latest Himawari clouds on the post
STORY_STYLE = os.environ.get('WARN_STORY_STYLE', 'light')     # and on the story
STYLES = ['classic', 'light', 'dark', 'satellite', 'clouds']   # (night and poster: earlier trials, still drawable)
BRAND = ('light', 'dark', 'satellite', 'clouds')                # the website's look: outlook-image layout
LIGHT = dict(bg=BG, text=TEXT, muted=MUTED, accent=ACCENT, rule=(201, 216, 220), stamp=(157, 205, 211))
DARK = dict(bg=(16, 35, 42), text=(226, 238, 240), muted=(157, 182, 189), accent=(63, 193, 201), rule=(40, 67, 77), stamp=(157, 205, 211))   # the site's dark mode
LIGHT['surface'] = (255, 255, 255); DARK['surface'] = (22, 48, 58)
MAPS = {   # ocean, WA, other states, district lines, coast, label text, label outline, other towns
    'light': dict(ocean=OCEAN, land=LAND, other=OTHER, dist=DIST + (255,), coast=COAST + (255,), lab=TEXT, halo=(255, 255, 255), town=MUTED, img=None),
    'dark': dict(ocean=(13, 29, 35), land=(22, 48, 58), other=(16, 37, 45), dist=(52, 82, 94, 255), coast=(92, 128, 140, 255),
                 lab=(226, 238, 240), halo=(13, 29, 35), town=(157, 182, 189), img=None),
    'classic': dict(ocean=OCEAN, land=LAND, other=OTHER, dist=DIST + (255,), coast=COAST + (255,), lab=TEXT, halo=(255, 255, 255), town=MUTED, img=None),
    'night': dict(ocean=(13, 29, 35), land=(22, 48, 58), other=(16, 37, 45), dist=(52, 82, 94, 255), coast=(92, 128, 140, 255),
                  lab=(255, 255, 255), halo=(13, 29, 35), town=(176, 196, 202), img=None),   # the site's dark map colours
    'satellite': dict(ocean=(8, 19, 29), land=(30, 44, 54), other=(20, 30, 38), dist=(255, 255, 255, 60), coast=(255, 255, 255, 150),
                      lab=(255, 255, 255), halo=(6, 12, 16), town=(222, 230, 234), img='relief'),
    'clouds': dict(ocean=(8, 19, 29), land=(30, 44, 54), other=(20, 30, 38), dist=(255, 255, 255, 45), coast=(160, 214, 224, 170),
                   lab=(255, 255, 255), halo=(6, 12, 16), town=(222, 230, 234), img='clouds'),
    'poster': dict(ocean=(13, 29, 35), land=(22, 48, 58), other=(16, 37, 45), dist=(52, 82, 94, 255), coast=(92, 128, 140, 255),
                   lab=(255, 255, 255), halo=(13, 29, 35), town=(176, 196, 202), img=None),
}
REP_COL = {'wind': (211, 47, 47), 'hail': (94, 53, 177), 'rain': (21, 101, 192)}

_FC = {}
def font(wt, size):
    k = (wt, size)
    if k not in _FC:
        f = ImageFont.truetype(os.path.join(ASSETS, 'Lexend.ttf'), int(size * S))
        try: f.set_variation_by_axes([wt])
        except Exception: pass
        _FC[k] = f
    return _FC[k]

merc = lambda la: math.log(math.tan(math.pi / 4 + math.radians(la) / 2))


# ---------------------------------------------------------------- the words
def clean(s):
    return re.sub(r'\s+', ' ', s or '').strip()

def situation(desc):
    """The 'Weather Situation' paragraph; for warnings without one (thunderstorms), the opening sentence(s)."""
    d = desc or ''
    m = re.search(r'Weather Situation:?\s*(.+?)(?:\n\s*\n|$)', d, re.I | re.S)
    if m:
        return clean(m.group(1))
    # thunderstorm warnings: one block per area ('Severe thunderstorms are likely ... Locations ... include X.'); take each block's
    # opening, not the locations or the recorded values
    blocks = re.split(r'Locations which may be affected include[^.]*\.', d, flags=re.I)
    keep = []
    for b in blocks:
        for sent in re.split(r'(?<=[.!])\s+(?=[A-Z0-9])', clean(b)):
            if sent and not _OBS.search(sent) and sent not in keep and not re.match(r'(?i)this warning is now cancelled', sent): keep.append(sent)
    lead = re.compile(r'^Severe thunderstorms are (likely|possible) to produce ', re.I)
    if len(keep) > 1 and lead.match(keep[0]):                # one area after another: say the repeated part once
        keep = [keep[0]] + [lead.sub('Also ', re.sub(r' over the next (?:several|few|couple of) hours', '', k)) if lead.match(k) else k for k in keep[1:]]
    return ' '.join(keep) if keep else clean(re.split(r'Locations which may be affected include', d, flags=re.I)[0])

def details(desc, situ):
    """Other sentences about the threats (e.g. 'DAMAGING WINDS, averaging 60 km/h with gusts to 100 km/h...')."""
    d = desc or ''
    m = re.search(r'Weather Situation:?\s*(.+?)(?:\n\s*\n|$)', d, re.I | re.S)
    if m: d = d[:m.start()] + d[m.end():]                 # not the situation again
    d = re.split(r'Locations which may be affected include', d, flags=re.I)[0]
    sents = [clean(s) for s in re.split(r'(?<=[.!])\s+(?=[A-Z])', clean(d))]
    out = []
    for s in sents:
        if not s or s in situ or situ.startswith(s[:60]): continue
        if re.search(r'wind|gust|hail|rain|flood|tornado|tide|surf|gale', s, re.I):
            out.append(s)
    return out[:3]

# ---------------------------------------------------------------- values the warning says were recorded
_OBS = re.compile(r'\b(recorded|observed|reported|measured|registered)\b', re.I)
_TIME = re.compile(r'\b(\d{1,2}(?::\d{2})?\s*[ap]\.?m\.?)', re.I)
_PLACE = re.compile(r"\b(?:at|near|in) ((?:[A-Z][\w'’\-]*|Mt|of|the|and)(?: (?:[A-Z][\w'’\-]*|\(\w+\)|of|the))*)")
_PLACE_SUBJ = re.compile(r"^((?:[A-Z][\w'’\-]*)(?: [A-Z][\w'’\-]*)*) (?:recorded|observed|reported|measured|registered)")

def reports(desc):
    """Values the warning says were recorded or reported (wind gusts, rain totals, hail sizes), strongest first:
    [{'kind': 'wind'|'rain'|'hail', 'value': '91 km/h', 'label': 'Wind gust', 'where': 'Newman Airport', 'when': '2:25 pm'}]"""
    out = []
    parts = []
    for sent in re.split(r'(?<=[.!])\s+(?=[A-Z0-9])', clean(desc)):   # sentences can start with the value: '96 km/h wind gust was recorded...'
        if _OBS.search(sent):   # 'X recorded 98 km/h and Y recorded 30 mm', '39mm ... in 3 hours, with 25 mm in 30 minutes': one report each
            bits = [p for p in re.split(r';\s*|,?\s+and\s+(?=[A-Z0-9])|,\s*with\s+(?=\d)|,\s*including\s+(?=\d)', sent) if re.search(r'\d|sized? hail', p, re.I)]
            parts += [(p, sent) for p in bits]
    for s, sent in parts:
        kind = val = None; label = ''
        m = re.search(r'(\d{2,3})\s*km/?h', s)
        if m and re.search(r'wind|gust', s, re.I):
            kind, val, num, label = 'wind', m.group(1) + ' km/h', int(m.group(1)), 'Wind gust'
        else:
            m = re.search(r'(\d+(?:\.\d+)?)\s*(cm|mm|centimetre|millimetre)s?\b[^.]*?\bhail|\bhail[^.]*?(\d+(?:\.\d+)?)\s*(cm|mm)\b', s, re.I)
            mw = re.search(r'\b(golf ?ball|tennis ?ball|cricket ?ball|marble|pea|coin|cent coin|dollar coin|ping ?pong ball)[- ]sized? hail', s, re.I)
            if m:
                n, u = (m.group(1), m.group(2)) if m.group(1) else (m.group(3), m.group(4))
                u = 'cm' if u.lower().startswith('c') else 'mm'
                kind, val, num, label = 'hail', n + ' ' + u, float(n) * (10 if u == 'cm' else 1), 'Hail'
            elif mw:
                kind, val, num, label = 'hail', re.sub(r'\s+', ' ', mw.group(1)).capitalize() + ' size', 0, 'Hail'
            else:
                m = re.search(r'(\d+(?:\.\d+)?)\s*mm\b', s)
                if m and re.search(r'rain|fell|fall|recorded|total', s, re.I):
                    per = re.search(r'\bin (?:the |just |about |under |less than )?((?:\d+|one|two|three|six|twelve|24) (?:minutes?|hours?)|(?:half an |an )?hour)', s, re.I)
                    span = per.group(1) if per else ''
                    span = re.sub(r'^(?:an |one )?hour$', '1 hour', re.sub(r'^half an hour$', '30 minutes', span))
                    span = re.sub(r'^(one|two|three|six|twelve)\b', lambda w: {'one': '1', 'two': '2', 'three': '3', 'six': '6', 'twelve': '12'}[w.group(1)], span)
                    label = 'Rain' + (' in ' + span if span else '')
                    kind, val, num = 'rain', m.group(1) + ' mm', float(m.group(1))
        if not kind: continue
        def place_of(t):
            ps = _PLACE_SUBJ.search(t)
            if ps and ps.group(1) not in ('A', 'An', 'The', 'Wind', 'Large', 'Heavy', 'Hail', 'Rainfall'): return ps.group(1)
            pr = re.search(r"\b(?:recorded|observed|reported|measured|registered) (?:at|near|in) ((?:[A-Z][\w'’\-]*|Mt)(?: (?:[A-Z][\w'’\-]*|\(\w+\)|of))*)", t)
            if pr: return re.sub(r' (?:of)$', '', pr.group(1))    # the place right after 'recorded at'
            for pm in _PLACE.finditer(t):
                w = pm.group(1)
                if not re.search(r'[A-Z]', w) or re.match(r'(the )?(hour|minutes?|warning|area|last|past|\w+ district)', w, re.I) or re.search(r'\bdistricts?\b', t[pm.end():pm.end() + 10]): continue
                return re.sub(r' (?:the|of|and)$', '', w)
            return ''
        where = place_of(s) or place_of(sent)        # '..., with 25 mm in 30 minutes': same place as the rest of the sentence
        tm = _TIME.search(s)
        when = re.sub(r'\s*([ap])\.?m\.?', r' \1m', tm.group(1).lower()) if tm else ''
        if when and kind == 'rain' and re.search(r'\bto\s+' + re.escape(tm.group(1)), s): when = 'to ' + when      # '39 mm in the 3 hours to 7 pm'
        out.append({'kind': kind, 'value': val, 'num': num, 'label': label, 'where': where, 'when': when, 'text': s})
    rank = {'wind': 0, 'hail': 1, 'rain': 2}
    seen, uniq = set(), []
    for r in out:                                   # the same value repeated (warnings repeat earlier reports)
        k = (r['kind'], r['value'], r['where'], r['label'])
        if k not in seen: seen.add(k); uniq.append(r)
    uniq.sort(key=lambda r: (rank[r['kind']], -r['num']))
    return uniq[:4]


def when(iso):
    try:
        t = dt.datetime.fromisoformat(iso).astimezone(dt.timezone(dt.timedelta(hours=8)))
        return t.strftime('%a %-d %b, %-I:%M %p').replace('AM', 'am').replace('PM', 'pm')
    except Exception:
        return ''

def wrap(d, text, f, width):
    words, lines, cur = text.split(), [], ''
    for w in words:
        t = (cur + ' ' + w).strip()
        if d.textlength(t, font=f) > width and cur:
            lines.append(cur); cur = w
        else:
            cur = t
    if cur: lines.append(cur)
    return lines


# ---------------------------------------------------------------- the map
_GEO = {}
def geo():
    if not _GEO:
        _GEO['states'] = json.load(open(os.path.join(ASSETS, 'aus_states.json')))
        d = json.load(open(os.path.join(HERE, 'data', 'districts.json')))
        _GEO['districts'] = [r for x in d['districts'] for r in x['rings']]
        _GEO['places'] = json.load(open(os.path.join(HERE, 'data', 'wa_places.json')))
        _GEO['towns'] = json.load(open(os.path.join(ASSETS, 'towns.json')))
    return _GEO

# ---------------------------------------------------------------- people in the warning area
def _inside(x, y, ring):
    c, j = False, len(ring) - 1
    for i in range(len(ring)):
        xi, yi = ring[i][0], ring[i][1]; xj, yj = ring[j][0], ring[j][1]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / ((yj - yi) or 1e-12) + xi: c = not c
        j = i
    return c

def people_in(area):
    """People living in towns inside the area (GeoNames populations in wa_places.json): (total, [(town, people), ...]).
    A city is listed whole and suburb by suburb, so a smaller place near a bigger one already counted is skipped."""
    if not area: return 0, []
    polys = area['coordinates'] if area['type'] == 'MultiPolygon' else [area['coordinates']]
    def inn(lng, lat): return any(_inside(lng, lat, p[0]) and not any(_inside(lng, lat, h) for h in p[1:]) for p in polys)
    places = geo()['places']
    cand = sorted(((v[2], k, v[0], v[1]) for k, v in places.items() if len(v) > 3 and v[3] == 'P' and v[2] > 0 and inn(v[1], v[0])), reverse=True)
    kept = []
    for pop, k, la, lo in cand:
        if any(math.hypot((la - b[2]) * 111, (lo - b[3]) * 111 * math.cos(math.radians(la))) < max(5, min(45, math.sqrt(b[0]) / 30)) for b in kept):
            continue
        kept.append((pop, k, la, lo))
    return sum(k[0] for k in kept), [(k[1].title(), k[0]) for k in kept]

def people_text(n):
    if n <= 0: return ''
    r = round(n, -1) if n < 1000 else round(n, -2) if n < 10000 else round(n, -3)
    return 'About {:,} people in towns in the warning area'.format(int(r))

def norm(s):
    return re.sub(r'[^a-z0-9 ]', '', s.lower().replace('mt ', 'mount ').replace('&', 'and')).strip()

GIBS = 'https://gibs.earthdata.nasa.gov/wms/epsg4326/best/wms.cgi'
HIMAWARI = ['Himawari_AHI_Band13_Clean_Infrared', 'Himawari_AHI_Band14_Longwave_Window']
_CAPS = {}

def _gibs_get(url, tries=2):
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={'User-Agent': 'westwxwatchers-warning-images'})
            return urllib.request.urlopen(req, timeout=40).read()
        except Exception as e:  # noqa: BLE001
            err = e
    raise err

def himawari_layer():
    """(layer, time) for the newest Himawari infrared picture on NASA GIBS, or (None, None)."""
    if 'him' not in _CAPS:
        _CAPS['him'] = (None, None)
        try:
            xml = _gibs_get(GIBS + '?SERVICE=WMS&REQUEST=GetCapabilities&VERSION=1.3.0').decode('utf-8', 'replace')
            for lay in HIMAWARI:
                i = xml.find('<Name>%s</Name>' % lay)
                if i < 0: continue
                m = re.search(r'<Dimension[^>]*name="time"[^>]*default="([^"]+)"', xml[i:i + 6000])
                _CAPS['him'] = (lay, m.group(1) if m else None); break
        except Exception as e:  # noqa: BLE001
            print('Himawari list not read:', e)
    return _CAPS['him']

def gibs_map(layer, lng0, lng1, lat_top, lat_bot, W, H, k, cm, time=None, fmt='image/jpeg'):
    """A GIBS picture (plate carrée) of the box, stretched row by row onto our Mercator map: W x H pixels."""
    hq = max(64, int(W * (lat_top - lat_bot) / (lng1 - lng0)))
    url = (GIBS + '?SERVICE=WMS&REQUEST=GetMap&VERSION=1.1.1&SRS=EPSG:4326&STYLES=&LAYERS=%s&BBOX=%.4f,%.4f,%.4f,%.4f'
           '&WIDTH=%d&HEIGHT=%d&FORMAT=%s' % (layer, lng0, lat_bot, lng1, lat_top, W, hq, fmt.replace('/', '%2F')))
    if time: url += '&TIME=' + time
    src = Image.open(io.BytesIO(_gibs_get(url))).convert('RGB')
    out = Image.new('RGB', (W, H))
    for y in range(H):
        lat = math.degrees(2 * math.atan(math.exp(cm + math.radians((H / 2 - y - 0.5) / k))) - math.pi / 2)
        sy = min(hq - 1, max(0, int((lat_top - lat) / (lat_top - lat_bot) * hq)))
        out.paste(src.crop((0, sy, W, sy + 1)), (0, y))
    return out

# ---------------------------------------------------------------- live Himawari-9 infrared (NOAA open data, ~10 min old)
H9 = 'https://noaa-himawari9.s3.amazonaws.com/'
_H9 = {}

def _h9_list(prefix, delim=True):
    out, keys, tok = [], [], None
    while True:
        url = H9 + '?list-type=2&prefix=' + prefix + ('&delimiter=/' if delim else '') + ('&continuation-token=' + urllib.request.quote(tok) if tok else '')
        x = _gibs_get(url).decode()
        out += re.findall(r'<Prefix>([^<]+)</Prefix>', x)[1:] if not tok else re.findall(r'<Prefix>([^<]+)</Prefix>', x)
        keys += re.findall(r'<Key>([^<]+)</Key>', x)
        m = re.search(r'<NextContinuationToken>([^<]+)<', x); tok = m.group(1) if m else None
        if not tok: return out, keys

def himawari_scans():
    """The newest full-disk scan folders (newest first)."""
    if 'folders' not in _H9:
        at = os.environ.get('WARN_SAT_AT')   # e.g. 2026-11-09T14:30Z: the clouds at that time (examples of past warnings)
        now = dt.datetime.fromisoformat(at.replace('Z', '+00:00')) if at else dt.datetime.now(dt.timezone.utc); folders = []
        try:
            for back in (0, 1):
                day = (now - dt.timedelta(days=back)).strftime('%Y/%m/%d/')
                folders += [f for f in _h9_list('AHI-L2-FLDK-ISatSS/' + day)[0] if f.rstrip('/').endswith('0')]
        except Exception as e:  # noqa: BLE001
            print('Himawari-9 list not read:', e)
        if at: folders = [f for f in folders if f.rstrip('/')[-15:].replace('/', '') <= now.strftime('%Y%m%d%H%M')]
        _H9['folders'] = sorted(folders, reverse=True)[:4]
    return _H9['folders']

def himawari_disk(folder):
    """One full-disk band-13 (10.4 µm) scan, with whatever tiles are up so far:
    (brightness temperature array, x0, y0, dx, dy, time) or None. Tiles from NOAA's ISatSS full-disk sector
    (OR_HFD-020-B12-M1C13-T###), 2 km, fixed-grid scan angles."""
    if folder in _H9: return _H9[folder]
    _H9[folder] = None
    try:
        import numpy as np, h5py
        from concurrent.futures import ThreadPoolExecutor
        for f in [folder]:
            keys = [k for k in _h9_list(f, False)[1] if 'HFD-020-B12-M1C13-T' in k]
            if not keys: continue
            def get(k):
                return h5py.File(io.BytesIO(_gibs_get(H9 + k)), 'r')
            with ThreadPoolExecutor(16) as ex:
                files = list(ex.map(get, keys))
            # place each tile by its own scan-angle coordinates (microradians: x east, y north)
            def xy(t):
                xs = t['x'][()].astype(float) * float(t['x'].attrs['scale_factor'][0]) + float(t['x'].attrs['add_offset'][0])
                ys = t['y'][()].astype(float) * float(t['y'].attrs['scale_factor'][0]) + float(t['y'].attrs['add_offset'][0])
                return xs, ys
            XY = [xy(t) for t in files]
            dx = float(files[0]['x'].attrs['scale_factor'][0]); dy = float(files[0]['y'].attrs['scale_factor'][0])   # dy < 0
            X0 = min(v[0][0] for v in XY); Y0 = max(v[1][0] for v in XY)
            cols = int(round((max(v[0][-1] for v in XY) - X0) / dx)) + 1; rows = int(round((min(v[1][-1] for v in XY) - Y0) / dy)) + 1
            bt = np.full((rows, cols), np.nan, dtype=np.float32)
            for t, (xs, ys) in zip(files, XY):
                v = t['Sectorized_CMI']; raw = v[()]
                d_ = raw.astype(np.float32) * float(v.attrs['scale_factor'][0]) + float(v.attrs['add_offset'][0])
                fill = v.attrs.get('_FillValue')
                if fill is not None: d_[raw == fill[0]] = np.nan
                c0 = int(round((xs[0] - X0) / dx)); r0 = int(round((ys[0] - Y0) / dy))
                bt[r0:r0 + raw.shape[0], c0:c0 + raw.shape[1]] = d_
            x0, y0 = X0 * 1e-6, Y0 * 1e-6
            t = files[0].attrs['start_date_time'].decode()     # yyyydddhhmmss
            when_ = dt.datetime.strptime(t[:7], '%Y%j').replace(hour=int(t[7:9]), minute=int(t[9:11]), tzinfo=dt.timezone.utc)
            _H9[folder] = (bt, x0, y0, dx * 1e-6, dy * 1e-6, when_)
            # self-check: tiles' stated centres (those on the disk) should land in the middle of the tile
            errs = []
            for t, (xs, ys) in list(zip(files, XY))[::6]:
                la, lo = float(t.attrs['tile_center_latitude'][0]), float(t.attrs['tile_center_longitude'][0])
                if abs(la) > 60 or abs(lo - 140.7) > 60: continue
                gx, gy = _scan(np.array([[np.radians(la)]]), np.array([[np.radians(lo - 140.7)]]))
                errs.append((round(float(gx[0, 0] * 1e6 - (xs[0] + xs[-1]) / 2) / dx, 1), round(float(gy[0, 0] * 1e6 - (ys[0] + ys[-1]) / 2) / dy, 1)))
            print('Himawari-9 check (pixels off, col/row):', errs)
            print('Himawari-9 scan %s: %d tiles' % (when_.strftime('%H:%M UTC'), len(files)))
    except Exception as e:  # noqa: BLE001
        print('Himawari-9 (NOAA) not read:', e)
    return _H9[folder]

def _scan(lat, dlon):
    """Geostationary scan angles (radians; x east, y north) of points at latitude lat and longitude dlon from the
    sub-satellite point (radians), for Himawari's 'sweep y' fixed grid (CGMS)."""
    import numpy as np
    a, b, h = 6378137.0, 6356752.31414, 35785831.0; Hh = h + a; e2 = 1 - (b / a) ** 2
    clat = np.arctan((b * b) / (a * a) * np.tan(lat))
    rl = b / np.sqrt(1 - e2 * np.cos(clat) ** 2)
    r1 = Hh - rl * np.cos(clat) * np.cos(dlon); r2 = -rl * np.cos(clat) * np.sin(dlon); r3 = rl * np.sin(clat) * np.ones_like(dlon)
    return np.arctan(-r2 / r1), np.arcsin(r3 / np.sqrt(r1 ** 2 + r2 ** 2 + r3 ** 2))

def himawari_map(lng0, lng1, lat_top, lat_bot, W, H, k, cm):
    """Band-13 brightness temperature (K) on our Mercator box, W x H (numpy), and the scan time; or (None, None)."""
    import numpy as np
    for f in himawari_scans():
        disk = himawari_disk(f)
        if not disk: continue
        bt, x0, y0, dx, dy, when_ = disk
        out = _h9_sample(disk, lng0, lng1, W, H, k, cm)
        if np.isnan(out).mean() < 0.02:      # this scan covers the map (the newest one may still be arriving)
            return out, when_
        print('Himawari-9 %s does not cover the map yet' % when_.strftime('%H:%M'))
    return None, None

def _h9_sample(disk, lng0, lng1, W, H, k, cm):
    import numpy as np
    bt, x0, y0, dx, dy, when_ = disk
    lon = np.radians(np.linspace(lng0, lng1, W, endpoint=False) + (lng1 - lng0) / W / 2 - 140.7)[None, :]
    ys = (H / 2 - np.arange(H) - 0.5)[:, None]
    lat = 2 * np.arctan(np.exp(cm + np.radians(ys / k))) - np.pi / 2
    sx, sy = _scan(lat, lon)
    ci = np.round((sx - x0) / dx).astype(int); ri = np.round((sy - y0) / dy).astype(int)
    off = (ci < 0) | (ci >= bt.shape[1]) | (ri < 0) | (ri >= bt.shape[0])     # outside the tiles that are up
    out = bt[np.clip(ri, 0, bt.shape[0] - 1), np.clip(ci, 0, bt.shape[1] - 1)]
    out[off] = np.nan
    return out

def _area_mask(polys, X, Y, ox, oy, W, H):
    m = Image.new('L', (W, H), 0); md = ImageDraw.Draw(m)
    for poly in polys:
        md.polygon([(X(x) - ox, Y(y) - oy) for x, y in poly[0]], fill=255)
        for hole in poly[1:]: md.polygon([(X(x) - ox, Y(y) - oy) for x, y in hole], fill=0)
    return m

def _frame(item):
    """The map frame for the warning area: (centre lng, centre Mercator y, degrees across, Mercator-degrees down)."""
    ga = item.get('area') or None
    polys = (ga['coordinates'] if ga['type'] == 'MultiPolygon' else [ga['coordinates']]) if ga else []
    pts = [pt for poly in polys for ring in poly[:1] for pt in ring]
    if pts:
        a, c = min(p[0] for p in pts), max(p[0] for p in pts); b, e = min(p[1] for p in pts), max(p[1] for p in pts)
    else:
        a, b, c, e = 112.5, -35.5, 129.5, -13.5
    span = max((c - a) * 1.5, 6.0); mspan = max((merc(e) - merc(b)) * 1.45, math.radians(6.0) * 0.9)
    return (a + c) / 2, (merc(b) + merc(e)) / 2, span, math.degrees(mspan)

def map_scale(item, box):
    """Pixels per degree the warning area would get in box (bigger = shown larger)."""
    _, _, span, md = _frame(item)
    return min((box[2] - box[0]) / span, (box[3] - box[1]) / md)

# Severe thunderstorm warning areas drawn like the convective outlook's severe areas: its red fill and edge, with
# each hazard hatched in the outlook's colours (damaging winds red ///, large hail purple \\\, heavy rain blue dots)
OUT_SEV = ((224, 102, 102), (183, 28, 28))
HZ_HATCH = {'W': (211, 47, 47), 'R': (21, 101, 192), 'H': (123, 31, 162)}


def hatch_keys(item):
    t = ' '.join(item.get('hazards') or []).lower()
    return [k for k, w in (('W', 'wind'), ('H', 'hail'), ('R', 'rain')) if w in t]


def hatch_mask(k, W, H, step, lw):
    m = Image.new('L', (W, H), 0); d = ImageDraw.Draw(m)
    if k == 'R':
        r = max(2, lw * 1.05)
        for j, y in enumerate(range(step // 2, H + step, step)):
            for x in range((step // 2) * (j % 2), W + step, step):
                d.ellipse([x - r, y - r, x + r, y + r], fill=255)
    else:
        for i in range(-H, W + H, step):
            if k == 'W': d.line([(i, H), (i + H, 0)], fill=255, width=lw)        # ///
            else: d.line([(i, 0), (i + H, H)], fill=255, width=lw)               # \\\
    return m


def draw_map(img, box, item, col, style='classic', rounded=True, brand=False):
    """The warning area on WA, fitted to the area, inside box = (x0, y0, x1, y1) in drawing pixels.
    Returns a credit line for the imagery used ('' for none)."""
    G = geo(); x0, y0, x1, y1 = box; W, H = x1 - x0, y1 - y0
    st = MAPS.get(style, MAPS['classic']); credit = ''
    ga = item.get('area') or None
    polys = (ga['coordinates'] if ga['type'] == 'MultiPolygon' else [ga['coordinates']]) if ga else []
    pts = item.get('fit') or [pt for poly in polys for ring in poly[:1] for pt in ring] or item.get('_frame') or []   # (fit: Perth warnings zoom on the Bureau's Perth map; _frame: points to fit when there's no area)
    if pts:
        a, c = min(p[0] for p in pts), max(p[0] for p in pts); b, e = min(p[1] for p in pts), max(p[1] for p in pts)
    else:
        a, b, c, e = 112.5, -35.5, 129.5, -13.5
    # frame: the area plus a margin; at least 6 degrees across; as wide or tall as the box allows
    cx, cm = (a + c) / 2, (merc(b) + merc(e)) / 2
    mn = item.get('_span', 1.8 if item.get('cells') else 6.0)   # at least this many degrees across (alert images and the Perth storm maps zoom in closer)
    mg = 1.0 if item.get('fit') else 1.5   # (fit: the Bureau's own Perth frame, shown as it is)
    span = max((c - a) * mg, mn); mspan = max((merc(e) - merc(b)) * (1.0 if item.get('fit') else 1.45), math.radians(mn) * 0.9)
    k = min(W / span, H / math.degrees(mspan))           # pixels per degree
    X = lambda lng: x0 + W / 2 + (lng - cx) * k
    Y = lambda lat: y0 + H / 2 - math.degrees(merc(lat) - cm) * k
    ox, oy = x0, y0
    def rings(g):
        cs = g['coordinates'] if g['type'] == 'MultiPolygon' else [g['coordinates']]
        for poly in cs:
            for ring in poly[:1]:
                yield [(X(p[0]) - ox, Y(p[1]) - oy) for p in ring]
    # the base: drawn land and sea, or satellite imagery
    base = None
    if st['img']:
        lng0, lng1 = cx - W / 2 / k, cx + W / 2 / k
        inv = lambda mm: math.degrees(2 * math.atan(math.exp(mm)) - math.pi / 2)
        lat_top, lat_bot = inv(cm + math.radians(H / 2 / k)), inv(cm - math.radians(H / 2 / k))
        try:
            rel = gibs_map('BlueMarble_ShadedRelief_Bathymetry', lng0, lng1, lat_top, lat_bot, W, H, k, cm)
            if st['img'] == 'relief':
                base = ImageEnhance.Brightness(ImageEnhance.Color(rel).enhance(1.15)).enhance(0.78)
                credit = 'Map: NASA Blue Marble'
            else:
                base = ImageEnhance.Brightness(ImageEnhance.Color(rel).enhance(0.35)).enhance(0.42)
                credit = 'Map: NASA Blue Marble'
                btm, t9 = himawari_map(lng0, lng1, lat_top, lat_bot, W, H, k, cm)
                lay, t = (None, None) if btm is not None else himawari_layer()
                if btm is not None:
                    import numpy as np
                    # brightness temperature to cloud brightness: warm ground clear, cold tops white
                    v = np.nan_to_num(np.clip((292.0 - btm) / (292.0 - 205.0), 0, 1) * 255, nan=0).astype('uint8')
                    ir = Image.fromarray(v, 'L').filter(ImageFilter.GaussianBlur(1.6 * S))
                    a_ = ir.point(lambda q: 0 if q < 40 else min(240, int((q - 40) * 1.5)))
                    base.paste(Image.new('RGB', (W, H), (236, 244, 248)), (0, 0), a_)
                    cold = Image.fromarray(np.nan_to_num(np.clip((222.0 - btm) / 18.0, 0, 1) * 170, nan=0).astype('uint8'), 'L').filter(ImageFilter.GaussianBlur(1.6 * S))
                    base.paste(Image.new('RGB', (W, H), (120, 200, 255)), (0, 0), cold)
                    item['_sat_time'] = t9.isoformat()
                    credit = 'Satellite: Himawari-9 (JMA/NOAA) · ' + when_sat(t9.isoformat())
                elif lay:
                    ir = gibs_map(lay, lng0, lng1, lat_top, lat_bot, W, H, k, cm, time=t, fmt='image/png').convert('L').filter(ImageFilter.GaussianBlur(2.2 * S))   # soften the 2 km pixels
                    # cold cloud tops are bright: white cloud, the coldest tops tinted
                    a_ = ir.point(lambda v: 0 if v < 70 else min(235, int((v - 70) * 1.9)))
                    base.paste(Image.new('RGB', (W, H), (236, 244, 248)), (0, 0), a_)
                    cold = ir.point(lambda v: 0 if v < 200 else min(170, (v - 200) * 5))
                    base.paste(Image.new('RGB', (W, H), (120, 200, 255)), (0, 0), cold)
                    item['_sat_time'] = t
                    credit = 'Satellite: Himawari-9 (JMA) via NASA GIBS' + (' · ' + when_sat(t) if t else '')
                else:
                    credit += ' · satellite clouds unavailable'
        except Exception as ex:  # noqa: BLE001
            print('Imagery not fetched (%s): drawn map instead' % ex)
            base = None; st = MAPS['dark' if brand else 'night']
    layer = (base.convert('RGBA') if base else Image.new('RGBA', (W, H), st['ocean'] + (255,)))
    d = ImageDraw.Draw(layer)
    if base is None:
        for name, gj in G['states'].items():
            for r in rings(gj):
                if len(r) > 2: d.polygon(r, fill=st['land'] if name == 'Western Australia' else st['other'])
    m = _area_mask(polys, X, Y, ox, oy, W, H) if polys else None
    dark = style not in ('classic', 'light')
    sev = 'Severe Thunderstorm' in item.get('type', '')
    if m is not None and sev:   # the outlook's severe colours for the area (the chips and headings keep the warning colour)
        col = OUT_SEV[0]
    if m is not None:
        if brand:
            # like the outlook's areas: a strong fill and a darker edge (a bright edge over dark maps)
            fa = 0.2 if item.get('cells') else (0.62 if style == 'light' else 0.42 if st['img'] else 0.55)   # under a Perth storm: a soft wash, so the storm stands out
            layer.paste(Image.new('RGBA', (W, H), col + (255,)), (0, 0), m.point(lambda v: int(v * fa)))
            e1 = m.filter(ImageFilter.FIND_EDGES)
            if style != 'light':
                layer.paste(Image.new('RGBA', (W, H), (13, 29, 35, 255)), (0, 0), e1.filter(ImageFilter.MaxFilter(9)).point(lambda v: int(v * 0.6)))
            ec = (OUT_SEV[1] if sev else tuple(int(v * 0.68) for v in col)) if style == 'light' else col
            layer.paste(Image.new('RGBA', (W, H), ec + (255,)), (0, 0), e1.filter(ImageFilter.MaxFilter(5)))
        elif False:   # (the old flat area)
            layer.paste(Image.new('RGBA', (W, H), col + (255,)), (0, 0), m.point(lambda v: int(v * 0.55)))
            edge = m.filter(ImageFilter.FIND_EDGES).filter(ImageFilter.MaxFilter(5))
            layer.paste(Image.new('RGBA', (W, H), tuple(int(v * 0.72) for v in col) + (255,)), (0, 0), edge)
        else:
            # outer glow, a fill (striped on the poster), then a crisp bright outline
            edge = m.filter(ImageFilter.FIND_EDGES).filter(ImageFilter.MaxFilter(3))
            glow = edge.filter(ImageFilter.MaxFilter(9)).filter(ImageFilter.GaussianBlur(14 * S))
            glow = glow.point(lambda v: min(255, int(v * 3.2)))
            layer.paste(Image.new('RGBA', (W, H), col + (255,)), (0, 0), ImageChops.multiply(glow, ImageOps.invert(m).point(lambda v: int(v * 0.9))))
            if style == 'poster':
                stripes = Image.new('L', (W, H), 0); sd = ImageDraw.Draw(stripes); step = 26 * S
                for i in range(-H, W + H, step):
                    sd.polygon([(i, 0), (i + step // 2, 0), (i + step // 2 - H, H), (i - H, H)], fill=255)
                layer.paste(Image.new('RGBA', (W, H), col + (255,)), (0, 0), ImageChops.multiply(m, stripes.point(lambda v: int(v * 0.62))))
                layer.paste(Image.new('RGBA', (W, H), col + (255,)), (0, 0), m.point(lambda v: int(v * 0.16)))
            else:
                layer.paste(Image.new('RGBA', (W, H), col + (255,)), (0, 0), m.point(lambda v: int(v * (0.30 if st['img'] else 0.40))))
            layer.paste(Image.new('RGBA', (W, H), (0, 0, 0, 255)), (0, 0), m.filter(ImageFilter.FIND_EDGES).filter(ImageFilter.MaxFilter(11)).point(lambda v: int(v * 0.55)))
            layer.paste(Image.new('RGBA', (W, H), col + (255,)), (0, 0), m.filter(ImageFilter.FIND_EDGES).filter(ImageFilter.MaxFilter(7)))
    if m is not None and sev and not item.get('cells'):
        hk = hatch_keys(item); step = int(17 * S); lw = max(2, int(2.4 * S))
        for hz_k in hk:   # (not 'k': that's the map scale)
            hm = ImageChops.multiply(m, hatch_mask(hz_k, W, H, step, lw))
            if st['img']:   # a dark rim so the hatching reads over cloud imagery
                layer.paste(Image.new('RGBA', (W, H), (8, 19, 29, 255)), (0, 0), hm.filter(ImageFilter.MaxFilter(3)).point(lambda v: int(v * 0.5)))
            layer.paste(Image.new('RGBA', (W, H), HZ_HATCH[hz_k] + (255,)), (0, 0), hm.point(lambda v: int(v * 0.9)))
    # district lines, then coast and borders on top (semi-transparent on imagery)
    ov = Image.new('RGBA', (W, H), (0, 0, 0, 0)); od = ImageDraw.Draw(ov)
    for r in G['districts']:
        od.line([(X(p[0]) - ox, Y(p[1]) - oy) for p in r], fill=st['dist'], width=int(1.1 * S), joint='curve')
    for ln in item.get('_lines', []):   # (alert images: rivers, for bearings)
        od.line([(X(p[0]) - ox, Y(p[1]) - oy) for p in ln], fill=(110, 170, 205, 255), width=int(2.4 * S), joint='curve')
    for name, gj in G['states'].items():
        for r in rings(gj):
            if len(r) > 2: od.line(r + [r[0]], fill=st['coast'], width=int((1.3 if base else 1.6) * S), joint='curve')
    layer = Image.alpha_composite(layer, ov); d = ImageDraw.Draw(layer)
    # Perth-area warnings (7 Dec): the Bureau's storms now (red), their next-hour threat (orange) and track arrows (relay perth_storms)
    if item.get('threat') or item.get('cells'):
        sv = Image.new('RGBA', (W, H), (0, 0, 0, 0)); sd = ImageDraw.Draw(sv)
        if item.get('zone'):   # the next hour: a cyclone-style cone, light fill and a crisp outline (dark casing, bright orange line)
            for r in rings(item['zone']):
                if len(r) > 2:
                    sd.polygon(r, fill=(255, 170, 40, 95))
                    sd.line(r + [r[0]], fill=(20, 20, 30, 220), width=int(5 * S), joint='curve')
                    sd.line(r + [r[0]], fill=(255, 150, 20, 255), width=int(2.6 * S), joint='curve')
        elif item.get('threat'):
            for r in rings(item['threat']):
                if len(r) > 2: sd.polygon(r, fill=(255, 140, 0, 150), outline=(200, 90, 0, 255))
        if item.get('cells'):
            for r in rings(item['cells']):
                if len(r) > 2: sd.polygon(r, fill=(214, 24, 24, 240), outline=(90, 0, 0, 255), width=max(2, int(2 * S)))
        for tk in item.get('tracks', []):
            x0_, y0_, x1_, y1_ = X(tk['now'][0]) - ox, Y(tk['now'][1]) - oy, X(tk['to'][0]) - ox, Y(tk['to'][1]) - oy
            ang = math.atan2(y1_ - y0_, x1_ - x0_); hl = 24 * S
            sd.line([(x0_, y0_), (x1_ - math.cos(ang) * hl * 0.6, y1_ - math.sin(ang) * hl * 0.6)], fill=(110, 0, 0, 255), width=max(4, int(5 * S)))
            sd.polygon([(x1_, y1_), (x1_ - math.cos(ang - 0.45) * hl, y1_ - math.sin(ang - 0.45) * hl),
                        (x1_ - math.cos(ang + 0.45) * hl, y1_ - math.sin(ang + 0.45) * hl)], fill=(110, 0, 0, 255))
            if tk.get('at') is not None:   # where the storm should be in 30 and 60 minutes, like a cyclone track's points
                for f, pt in ((30, tk.get('mid')), (60, tk['to'])):
                    if not pt: continue
                    px_, py_ = X(pt[0]) - ox, Y(pt[1]) - oy; rr = 6 * S
                    side = 1 if abs(math.cos(ang)) < 0.85 else (1 if math.sin(ang) >= 0 else -1)
                    sd.ellipse([px_ - rr, py_ - rr, px_ + rr, py_ + rr], fill=(255, 255, 255, 255), outline=(110, 0, 0, 255), width=int(3 * S))
                    mm = tk['at'] + f; hh_, mi_ = (mm // 60) % 24, mm % 60
                    lab = '%d:%02d %s' % ((hh_ - 1) % 12 + 1, mi_, 'pm' if hh_ >= 12 else 'am')
                    side = 1 if abs(math.cos(ang)) < 0.85 else (1 if math.sin(ang) >= 0 else -1)   # labels to the east (inland, clear of Perth's names) unless the storm runs east-west
                    edge = [q[0] for zr in (rings(item['zone']) if item.get('zone') else []) for q in zr if abs(q[1] - py_) < 12 * S]
                    lx = (max(edge) + 12 * S if side > 0 else min(edge) - 12 * S) if edge else px_ + side * 46 * S
                    sd.text((lx, py_), lab, font=font(700, 24), fill=(20, 24, 34, 255), anchor='lm' if side > 0 else 'rm',
                            stroke_width=int(3 * S), stroke_fill=(255, 255, 255, 255))
        layer = Image.alpha_composite(layer, sv); d = ImageDraw.Draw(layer)
    # towns: the ones named in the warning first, then a few big ones for bearings
    named = [t for t in item.get('towns', []) if norm(t) in G['places']]
    near = [n for n in item.get('_near', []) if norm(n) in G['places']]   # (alert images: places around the stations)
    others = near + [t['n'] for t in G['towns'][:40] if t['n'] not in near]
    big = item.get('_big') or (2.1 if item.get('_marks') else 1.0)   # alert and warning images: story-sized writing on the map
    placed, ft_b, ft_r = [], font(700 if dark else 600, int((23 if dark else 21) * (big * 1.12 if item.get('_area_big') else 1))), font(600 if near else 500, int(19 * big) if near else 18)
    fm, fn, fw = font(800, 26), font(800, int(26 * big)), font(600, int(22 * big))
    boxes = []
    for mk in item.get('_marks', []): mk.pop('box', None)   # placed afresh for each image size
    def callout(mk, px, py):   # where an alert mark's callout box goes: beside it, else above or below, clear of the others
        if 'box' in mk: return mk['box']
        if item.get('_numbered'): return None
        l1, l2 = mk['name'], mk['label'] + (' · ' + mk['when'] if mk.get('when') else '')
        bw = max(d.textlength(l1, font=fn), d.textlength(l2, font=fw)) + 32 * S * big; bh = 76 * S * big
        rr = 13 * S * big + 4 * S; gap = rr + 16 * S * big
        cx = max(8 * S, min(W - bw - 8 * S, px - bw / 2))
        cands = [(px + gap, py - bh / 2, 'r'), (px - gap - bw, py - bh / 2, 'l'),
                 (cx, py - gap - bh, 'a'), (cx, py + gap, 'b'),
                 (cx, py - gap - 2 * bh - 12 * S, 'a'), (cx, py + gap + bh + 12 * S, 'b')]
        best = None
        for bx, by, pos in cands:
            if bx < 6 * S or bx + bw > W - 6 * S or by < 6 * S or by + bh > H - 6 * S: continue
            if any(bx < q[2] and bx + bw > q[0] and by < q[3] and by + bh > q[1] for q in boxes): continue
            # nor over any gauge's dot (its own or another's)
            if any(bx - rr < qx < bx + bw + rr and by - rr < qy < by + bh + rr for qx, qy in dots): continue
            best = (bx, by, pos); break
        if best is None: mk['box'] = None; return None   # no room: the marks become numbered dots (see below)
        bx, by, pos = best; boxes.append((bx - 8 * S, by - 8 * S, bx + bw + 8 * S, by + bh + 8 * S))
        mk['box'] = (l1, l2, bx, by, bw, bh, pos); return mk['box']
    item.pop('_numbered', None)
    marks = [mk for mk in item.get('_marks', []) if mk.get('name')]
    dots = [(X(mk['lng']) - ox, Y(mk['lat']) - oy) for mk in item.get('_marks', [])]   # every mark's spot: no callout box may cover one
    for mk in marks:   # callouts first; if any won't fit clear of the others, every mark becomes a numbered dot instead
        if callout(mk, X(mk['lng']) - ox, Y(mk['lat']) - oy) is None:
            item['_numbered'] = True; break
    if item.get('_numbered'):
        boxes.clear()
        for n_, mk in enumerate(marks): mk['box'] = None; mk['num'] = n_ + 1
    for mk in item.get('_marks', []):   # keep town names clear of the marks and their callouts
        px, py = X(mk['lng']) - ox, Y(mk['lat']) - oy
        placed.append((px - 24 * S * big, py - 24 * S * big, px + 24 * S * big, py + 24 * S * big))
        if mk.get('name') and mk.get('box'):
            _, _, bx, by, bw, bh, _ = mk['box']; placed.append((bx - 6 * S, by - 6 * S, bx + bw + 6 * S, by + bh + 6 * S))
    for i, n in enumerate(named + [o for o in others if o not in named]):
        if n in named:
            lat, lng = G['places'][norm(n)][:2]; f, dot = ft_b, st['lab']
        elif n in near:
            lat, lng = G['places'][norm(n)][:2]; f, dot = ft_r, st['town']
        else:
            t = next(t for t in G['towns'] if t['n'] == n); lat, lng = t['lat'], t['lng']; f, dot = ft_r, st['town']
        px, py = X(lng) - ox, Y(lat) - oy
        if not (24 * S < px < W - 24 * S and 20 * S < py < H - 20 * S): continue
        if any(abs(X(mk['lng']) - ox - px) < 40 * S and abs(Y(mk['lat']) - oy - py) < 24 * S for mk in item.get('_marks', [])): continue   # under an alert mark
        tw = d.textlength(n, font=f); left = px + 10 * S * big + tw > W - 10 * S
        hit = lambda b: any(b[0] < q[2] and b[2] > q[0] and b[1] < q[3] and b[3] > q[1] for q in placed)
        for side in ((left, not left) if big > 1 else (left,)):   # the other side when that one's taken (story-sized writing)
            if side and px - 10 * S * big - tw < 10 * S: continue
            tx = px - 10 * S * big - tw if side else px + 10 * S * big
            bb = (min(px, tx) - 4 * S, py - 14 * S * big, max(px, tx + tw) + 4 * S, py + 14 * S * big)
            if not hit(bb): break
        else:
            continue
        if n not in named and len(placed) > len(named) + 6 + 2 * len(item.get('_marks', [])) + (4 if big > 1 else 0): break
        placed.append(bb)
        r = (5 * S if n in named else 4 * S) * big
        d.ellipse([px - r, py - r, px + r, py + r], fill=dot, outline=st['halo'] if dark else (255, 255, 255), width=int(1.5 * S))
        if big > 1: d.text((tx, py), n, font=f, fill=(40, 58, 66), anchor='lm', stroke_width=int(4 * S), stroke_fill=st['halo'])
        else: d.text((tx, py - (14 if dark and n in named else 13) * S), n, font=f, fill=dot, stroke_width=int(3 * S), stroke_fill=st['halo'])
    # numbered dots that would sit on top of each other: pushed apart, each with a short line back to its real spot
    nm_ = [mk for mk in item.get('_marks', []) if mk.get('num')]
    if nm_:
        rn_ = 19 * S * big + 6 * S
        P_ = [[X(mk['lng']) - ox, Y(mk['lat']) - oy] for mk in nm_]
        for _ in range(60):
            moved = False
            for a_ in range(len(P_)):
                for b_ in range(a_ + 1, len(P_)):
                    dx_, dy_ = P_[b_][0] - P_[a_][0], P_[b_][1] - P_[a_][1]; dd_ = (dx_ * dx_ + dy_ * dy_) ** 0.5
                    if dd_ < 2.3 * rn_:
                        if dd_ < 1e-6: dx_, dy_, dd_ = 1.0, 0.0, 1.0
                        push = (2.3 * rn_ - dd_) / 2 + 1
                        P_[a_][0] -= dx_ / dd_ * push; P_[a_][1] -= dy_ / dd_ * push
                        P_[b_][0] += dx_ / dd_ * push; P_[b_][1] += dy_ / dd_ * push; moved = True
            if not moved: break
        for mk, q in zip(nm_, P_): mk['_dpos'] = (max(rn_, min(W - rn_, q[0])), max(rn_, min(H - rn_, q[1])))
    # marked places (alert images): a coloured dot and its value, drawn last so they sit on top
    for mk in item.get('_marks', []):
        px, py = X(mk['lng']) - ox, Y(mk['lat']) - oy
        if not (0 < px < W and 0 < py < H) or mk.get('num'): continue   # (numbered dots: drawn together below)
        r = 13 * S * big
        d.ellipse([px - r - 4 * S, py - r - 4 * S, px + r + 4 * S, py + r + 4 * S], fill=(255, 255, 255))
        d.ellipse([px - r, py - r, px + r, py + r], fill=mk['col'])
        if mk.get('name') and mk.get('box'):   # a callout: the station's name, then what it recorded and when
            l1, l2, bx, by, bw, bh, pos = mk['box']
            w2 = 11 * S * big
            if pos in ('r', 'l'):   # the pointer from the box's side to the dot
                tip = bx if pos == 'r' else bx + bw
                d.polygon([(tip, py - w2), (tip, py + w2), (px + (1 if pos == 'r' else -1) * (r + 2 * S), py)], fill=mk['col'])
            else:                   # or from its top or bottom
                tip = by + bh if pos == 'a' else by; tx_ = max(bx + 20 * S, min(bx + bw - 20 * S, px))
                d.polygon([(tx_ - w2, tip), (tx_ + w2, tip), (px, py + (-1 if pos == 'a' else 1) * (r + 2 * S))], fill=mk['col'])
            d.rounded_rectangle([bx, by, bx + bw, by + bh], radius=12 * S, fill=(255, 255, 255), outline=mk['col'], width=int(3 * S))
            d.text((bx + 16 * S * big, by + 10 * S * big), l1, font=fn, fill=(13, 29, 35))
            d.text((bx + 16 * S * big, by + 43 * S * big), l2, font=fw, fill=mk['col'])
            continue
        lab = mk['label']; tw = d.textlength(lab, font=fm); left = px + 22 * S + tw > W - 10 * S
        d.text((px - 22 * S - tw if left else px + 22 * S, py), lab, font=fm, fill=(255, 255, 255), anchor='lm', stroke_width=int(4 * S), stroke_fill=(13, 29, 35))
    if nm_:   # numbered dots (the numbers match the list under the map): leader lines first, then the dots on top
        rn = 19 * S * big
        for mk in nm_:
            px, py = X(mk['lng']) - ox, Y(mk['lat']) - oy; qx, qy = mk['_dpos']
            if abs(qx - px) > 2 or abs(qy - py) > 2:   # moved clear of another: a line back to its real spot
                d.line([(px, py), (qx, qy)], fill=(255, 255, 255), width=int(7 * S)); d.line([(px, py), (qx, qy)], fill=mk['col'], width=int(3 * S))
        for mk in nm_:
            px, py = X(mk['lng']) - ox, Y(mk['lat']) - oy; qx, qy = mk['_dpos']
            if abs(qx - px) > 2 or abs(qy - py) > 2:
                d.ellipse([px - 7 * S, py - 7 * S, px + 7 * S, py + 7 * S], fill=mk['col'], outline=(255, 255, 255), width=int(2 * S))
        for mk in nm_:
            qx, qy = mk['_dpos']
            d.ellipse([qx - rn - 4 * S, qy - rn - 4 * S, qx + rn + 4 * S, qy + rn + 4 * S], fill=(255, 255, 255))
            d.ellipse([qx - rn, qy - rn, qx + rn, qy + rn], fill=mk['col'])
            d.text((qx, qy + 1 * S), str(mk['num']), font=font(800, int(24 * big)), fill=(255, 255, 255), anchor='mm')
    # rounded corners
    mask = Image.new('L', (W, H), 0); ImageDraw.Draw(mask).rounded_rectangle([0, 0, W - 1, H - 1], radius=18 * S if rounded else 0, fill=255)
    img.paste(layer.convert('RGB'), (x0, y0), mask)
    return credit

def when_sat(t):
    try:
        x = dt.datetime.fromisoformat(t.replace('Z', '+00:00')).astimezone(dt.timezone(dt.timedelta(hours=8)))
        return 'image ' + x.strftime('%-I:%M %p').lower() + ' AWST'
    except Exception:
        return ''


# ---------------------------------------------------------------- the pieces
def header(img, d, item, col, Wd, h, th=None):
    d.rectangle([0, 0, Wd, h], fill=HEAD)
    logo = Image.open(os.path.join(ASSETS, 'logo-dark.png')).convert('RGBA')
    lh = int(h * 0.62); logo = logo.resize((int(logo.width * lh / logo.height), lh), Image.LANCZOS)
    img.paste(logo, (int(28 * S), int((h - lh) / 2)), logo)
    d.rectangle([0, h - 8 * S, Wd, h], fill=col)

def chips(d, hazards, x, y, maxw, size=22):
    f = font(700, size); cx, cy, rows = x, y, 1
    hh = int(size * 1.9 * S)
    for hz in hazards:
        lab, c = HAZ.get(hz, (hz.capitalize(), (90, 90, 90)))
        lab = lab.upper(); tw = d.textlength(lab, font=f) + 34 * S
        if cx + tw > x + maxw and cx > x: cx = x; cy += hh + 12 * S; rows += 1
        d.rounded_rectangle([cx, cy, cx + tw, cy + hh], radius=hh // 2, fill=c)
        d.text((cx + 17 * S, cy + hh / 2), lab, font=f, fill=(255, 255, 255), anchor='lm')
        cx += tw + 12 * S
    return cy + hh

def textbox(d, x, y, w, title, body, size, max_lines, col, th=LIGHT, plain=False):
    ft, fb = font(700, size * 0.8), font(400, size)
    if plain:   # the site's headings: sentence case, bold
        d.text((x, y), title, font=font(700, size * 0.92), fill=col); y += int(size * 1.45 * S)
    else:
        d.text((x, y), title.upper(), font=ft, fill=col)
        y += int(size * 1.35 * S)
    lines = wrap(d, body, fb, w)
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        while lines[-1] and d.textlength(lines[-1] + '…', font=fb) > w: lines[-1] = lines[-1].rsplit(' ', 1)[0]
        lines[-1] += '…'
    for ln in lines:
        d.text((x, y), ln, font=fb, fill=th['text']); y += int(size * 1.42 * S)
    return y

def report_cards(d, reps, x, y, w, th, size=1.0, cols=2, head=None):
    """Reported values: the value in white on a solid block (wind orange, hail purple, rain blue),
    what it was beside it and where / when under that. Returns the bottom y."""
    if not reps: return y
    d.text((x, y), 'Reported', font=font(700, 22 * size), fill=head or th['accent']); y += int(34 * size * S)
    bh, gap = int(64 * size * S), int(16 * S)
    n = len(reps); cols = max(1, min(cols, n)); cw = (w - gap * (cols - 1)) / cols
    fv, f1, f2 = font(700, 30 * size), font(600, 19 * size), font(400, 16 * size)
    for i, r in enumerate(reps):
        cx = x + (i % cols) * (cw + gap); cy = y + (i // cols) * (bh + gap)
        bw = d.textlength(r['value'], font=fv) + 36 * S
        d.rounded_rectangle([cx, cy, cx + bw, cy + bh], radius=int(10 * S), fill=REP_COL[r['kind']])
        d.text((cx + bw / 2, cy + bh / 2), r['value'], font=fv, fill=(255, 255, 255), anchor='mm')
        tx = cx + bw + 16 * S; room = cw - bw - 16 * S
        sub = ' · '.join(t for t in (r['where'], r['when']) if t)
        while sub and d.textlength(sub, font=f2) > room and ' ' in sub: sub = sub.rsplit(' ', 1)[0]
        d.text((tx, cy + bh * 0.30), r['label'], font=f1, fill=th['text'], anchor='lm')
        if sub: d.text((tx, cy + bh * 0.72), sub, font=f2, fill=th['muted'], anchor='lm')
    return y + ((n - 1) // cols + 1) * (bh + gap) - gap

STAGE = {'initial': 'INITIAL', 'updated': 'UPDATED', 'cancelled': 'CANCELLED'}

def stamp(item):
    s = (STAGE[item['stage']] + ' · ' if item.get('stage') in STAGE else '') + ('' if item.get('stage') == 'cancelled' else 'Issued ') + when(item.get('sent'))
    if item.get('expires') and item.get('status') == 'current':
        s += ' · until ' + when(item['expires']).split(', ')[-1]
    return s + ' AWST'


# ---------------------------------------------------------------- the two images
LAYOUT = os.environ.get('WARN_LAYOUT', 'site')   # 'yellow' (warning-colour header stripe) or 'site' (outlook-image layout)

def render(item, post_path=None, story_path=None, style=None, layout=None):
    style = style or STYLE
    if not style:   # the defaults: a different map on each image
        if post_path: render(item, post_path, None, POST_STYLE, layout)
        if story_path: render(item, None, story_path, STORY_STYLE, layout)
        return
    if (layout or LAYOUT) == 'site' and style in BRAND:
        return render_brand(item, post_path, story_path, style)
    th = DARK if style in ('night', 'poster') else LIGHT   # the light page theme, like the site
    col = TYPE_COL.get(item.get('type'), (242, 194, 0))
    situ = situation(item.get('description', ''))
    more = [x for x in details(item.get('description', ''), situ) if not _OBS.search(x)]
    reps = item.get('reports')
    if reps is None: reps = reports(item.get('description', ''))
    hz = item.get('hazards') or []
    kind = item.get('type', 'Warning'); title = kind.replace(' (Perth Area)', '')
    ppl = people_text(item.get('people') or people_in(item.get('area'))[0])
    plain = True; hc = col if th is DARK else ACCENT   # headings: warning colour on the dark styles
    foot = lambda cr: ('Unofficial copy · official warnings: bom.gov.au · Warning © Bureau of Meteorology') + ('' if not cr else '')
    if post_path:
        Wd = Hd = 1080 * S
        img = Image.new('RGB', (Wd, Hd), th['bg']); d = ImageDraw.Draw(img)
        if style == 'poster':
            header(img, d, item, col, Wd, 118 * S, th)
            d.text((Wd - 32 * S, 72 * S), stamp(item), font=font(500, 21), fill=th['stamp'], anchor='rs')
            d.rectangle([0, 118 * S, Wd, 214 * S], fill=col)
            ft = font(800, 52 if len(title) < 30 else 42)
            d.text((36 * S, 166 * S), title.upper(), font=ft, fill=(12, 12, 12), anchor='lm')
            y = 236 * S
        else:
            header(img, d, item, col, Wd, 150 * S, th)
            d.text((Wd - 32 * S, 62 * S), title, font=font(700, 38 if len(kind) < 30 else 32), fill=(255, 255, 255), anchor='rs')
            d.text((Wd - 32 * S, 104 * S), stamp(item), font=font(400, 21), fill=th['stamp'], anchor='rs')
            y = 172 * S
        y = chips(d, hz, 36 * S, y, Wd - 72 * S, 22) if hz else y
        if ppl:
            d.text((36 * S, y + 12 * S), ppl, font=font(600, 21), fill=th['text']); y += 40 * S
        if reps:
            y = report_cards(d, reps[:4], 36 * S, y + 20 * S, Wd - 72 * S, th, 1.0, 2, hc)
        map_top = y + 18 * S
        towns = item.get('towns') or []
        sl = 2 if reps and towns else 3 if (reps or towns) else 4          # situation lines
        sc = ImageDraw.Draw(Image.new('RGB', (Wd, 10)))
        text_h = textbox(sc, 0, 0, Wd - 72 * S, 'Weather situation', situ, 23, sl, hc, th, plain)
        if towns: text_h = textbox(sc, 0, text_h + 10 * S, Wd - 72 * S, 'Locations which may be affected', ', '.join(towns), 21, 2, hc, th, plain)
        text_h += 22 * S
        # a tall warning area: the map as a tall panel on the right and the words beside it, if that shows it bigger
        wide = (36 * S, map_top, Wd - 36 * S, Hd - text_h - 64 * S)
        side = (int(Wd * 0.43), map_top, Wd - 36 * S, Hd - 70 * S)
        if map_scale(item, wide) * 1.15 < map_scale(item, side):
            box = side
            ty = textbox(d, 36 * S, map_top, side[0] - 36 * S - 24 * S, 'Weather situation', situ, 22, max(7, int((Hd - 70 * S - map_top - (120 * S if towns else 0)) / (22 * 1.42 * S)) - 2), hc, th, plain)   # use the room beside the map
            if towns: textbox(d, 36 * S, ty + 12 * S, side[0] - 36 * S - 24 * S, 'Locations which may be affected', ', '.join(towns), 20, max(2, int((Hd - 80 * S - ty) / (20 * 1.42 * S)) - 2), hc, th, plain)
        else:
            box = wide
            ty = textbox(d, 36 * S, Hd - text_h - 44 * S, Wd - 72 * S, 'Weather situation', situ, 23, sl, hc, th, plain)
            if towns: textbox(d, 36 * S, ty + 10 * S, Wd - 72 * S, 'Locations which may be affected', ', '.join(towns), 21, 2, hc, th, plain)
        credit = draw_map(img, box, item, col, style)
        if credit:
            d.text((box[2] - 12 * S, box[3] - 12 * S), credit, font=font(500, 14 if box is wide else 12), fill=(220, 228, 232), anchor='rs',
                   stroke_width=int(2 * S), stroke_fill=(0, 0, 0))
        d.line([36 * S, Hd - 50 * S, Wd - 36 * S, Hd - 50 * S], fill=th['rule'], width=int(1.5 * S))
        d.text((Wd / 2, Hd - 24 * S), foot(credit), font=font(400, 17), fill=th['muted'], anchor='mm')
        img.resize((Wd // S, Hd // S), Image.LANCZOS).save(post_path, optimize=True)
    if story_path:
        Wd, Hd = 1080 * S, 1920 * S
        img = Image.new('RGB', (Wd, Hd), th['bg']); d = ImageDraw.Draw(img)
        header(img, d, item, col, Wd, 190 * S, th)
        y = 226 * S
        if style == 'poster':
            f = font(800, 60 if len(title) < 30 else 50)
            lines = wrap(d, title.upper(), f, Wd - 96 * S)
            d.rectangle([0, 190 * S, Wd, 190 * S + (len(lines) * 70 + 50) * S], fill=col)
            y = 190 * S + 24 * S
            for ln in lines:
                d.text((48 * S, y), ln, font=f, fill=(12, 12, 12)); y += 70 * S
            y += 44 * S
        else:
            f = font(700, 56 if len(kind) < 30 else 46)
            for ln in wrap(d, title, f, Wd - 96 * S):
                d.text((48 * S, y), ln, font=f, fill=th['text']); y += 66 * S
        d.text((48 * S, y + 6 * S), stamp(item), font=font(400, 26), fill=th['muted']); y += 58 * S
        if hz: y = chips(d, hz, 48 * S, y + 6 * S, Wd - 96 * S, 26) + 28 * S
        if ppl:
            d.text((48 * S, y - 6 * S), ppl, font=font(600, 26), fill=th['text']); y += 46 * S
        if reps:
            y = report_cards(d, reps[:4], 48 * S, y, Wd - 96 * S, th, 1.2, 1 if len(reps) == 1 else 2, hc) + 30 * S
        # the map takes whatever the text below it doesn't need
        sc = ImageDraw.Draw(Image.new('RGB', (Wd, 10)))
        need = textbox(sc, 0, 0, Wd - 96 * S, 'Weather situation', situ, 28, 6 if reps else 7, hc, th, plain) + 18 * S
        if more: need = textbox(sc, 0, need, Wd - 96 * S, 'What to expect', ' '.join(more), 26, 5, hc, th, plain) + 18 * S
        if item.get('towns'): need = textbox(sc, 0, need, Wd - 96 * S, 'Locations which may be affected', ', '.join(item['towns']), 26, 3, hc, th, plain)
        mh = max(620 * S, min(1000 * S, Hd - 120 * S - need - 34 * S - y)) if plain else (700 if reps else 780) * S - (60 * S if style == 'poster' else 0)
        credit = draw_map(img, (48 * S, y, Wd - 48 * S, y + mh), item, col, style)
        if credit:
            d.text((Wd - 62 * S, y + mh - 14 * S), credit, font=font(500, 17), fill=(220, 228, 232), anchor='rs',
                   stroke_width=int(2 * S), stroke_fill=(0, 0, 0))
        y += mh + 34 * S
        y = textbox(d, 48 * S, y, Wd - 96 * S, 'Weather situation', situ, 28, 6 if reps else 7, hc, th, plain) + 18 * S
        if more and (plain or y < Hd - 380 * S):
            y = textbox(d, 48 * S, y, Wd - 96 * S, 'What to expect', ' '.join(more), 26, 5, hc, th, plain) + 18 * S
        towns = item.get('towns') or []
        if towns and (plain or y < Hd - 260 * S):
            y = textbox(d, 48 * S, y, Wd - 96 * S, 'Locations which may be affected', ', '.join(towns), 26, 3, hc, th, plain)
        d.line([48 * S, Hd - 92 * S, Wd - 48 * S, Hd - 92 * S], fill=th['rule'], width=int(1.5 * S))
        d.text((Wd / 2, Hd - 62 * S), 'Unofficial copy · always check the official warning at bom.gov.au', font=font(500, 22), fill=th['muted'], anchor='mm')
        d.text((Wd / 2, Hd - 32 * S), 'Warning © Commonwealth of Australia, Bureau of Meteorology', font=font(400, 18), fill=th['muted'], anchor='mm')
        img.resize((Wd // S, Hd // S), Image.LANCZOS).save(story_path, optimize=True)


# ---------------------------------------------------------------- the website's look (same layout as the outlook image)
def rep_pills(d, reps, x, y, maxw, th, size):
    """Reported values as legend rows: a coloured pill with the value, then what / where / when."""
    fp, fl = font(700, size), font(500, size * 0.86)
    hh = int(size * 1.75 * S)
    for r in reps:
        c = REP_COL[r['kind']]; v = r['value']
        tw = d.textlength(v, font=fp) + 30 * S
        d.rounded_rectangle([x, y, x + tw, y + hh], radius=hh // 2, fill=c)
        d.text((x + 15 * S, y + hh / 2), v, font=fp, fill=(255, 255, 255), anchor='lm')
        sub = r['label'] + (' at ' + r['where'] if r['where'] else '') + (', ' + r['when'] if r['when'] else '')
        while d.textlength(sub, font=fl) > maxw - tw - 20 * S and ' ' in sub: sub = sub.rsplit(' ', 1)[0]
        d.text((x + tw + 14 * S, y + hh / 2), sub, font=fl, fill=th['text'], anchor='lm')
        y += hh + 12 * S
    return y - 12 * S

def legend(d, x, y, col, title, sub, th, size):
    """The outlook's legend item: a swatch, a bold name and a muted line."""
    sw = int(size * 2.0 * S)
    d.rounded_rectangle([x, y, x + sw, y + sw], radius=int(5 * S), fill=col, outline=tuple(int(v * 0.68) for v in col), width=int(2 * S))
    d.text((x + sw + 16 * S, y - 2 * S), title, font=font(600, size), fill=th['text'])
    if sub: d.text((x + sw + 16 * S, y + size * 1.25 * S), sub, font=font(400, size * 0.74), fill=th['muted'])
    return y + max(sw, int(size * 2.2 * S))

def brand_header(img, d, Wd, h, title, sub, size):
    d.rectangle([0, 0, Wd, h], fill=HEAD)
    logo = Image.open(os.path.join(ASSETS, 'logo-dark.png')).convert('RGBA')
    lh = int(h * 0.66); logo = logo.resize((int(logo.width * lh / logo.height), lh), Image.LANCZOS)
    img.paste(logo, (int(28 * S), int((h - lh) / 2)), logo)
    f = font(700, size)
    while d.textlength(title, font=f) > Wd - logo.width - 90 * S: size -= 2; f = font(700, size)
    d.text((Wd - 32 * S, h * 0.50), title, font=f, fill=(255, 255, 255), anchor='rs')
    d.text((Wd - 32 * S, h * 0.80), sub, font=font(400, size * 0.55), fill=(157, 205, 211), anchor='rs')
    d.rectangle([0, h - 6 * S, Wd, h], fill=ACCENT)

def stage_mark(img, box, item, big=False):
    """21 Dec (Tom): the issue's stage across the map in red: INITIAL / UPDATED faint (20%), CANCELLED big and bolder."""
    word = STAGE.get(item.get('stage'))
    if not word: return
    x0, y0, x1, y1 = [int(v) for v in box]; W, H = x1 - x0, y1 - y0
    canc = item.get('stage') == 'cancelled'
    layer = Image.new('RGBA', (W, H), (0, 0, 0, 0)); d = ImageDraw.Draw(layer)
    size = int(H * (0.30 if canc else 0.22)); f = font(800, size / S)
    while d.textlength(word, font=f) > W * 1.05 and size > 20: size = int(size * 0.92); f = font(800, size / S)
    tw = d.textlength(word, font=f)
    t = Image.new('RGBA', (int(tw + size), int(size * 1.6)), (0, 0, 0, 0)); td = ImageDraw.Draw(t)
    td.text((t.width / 2, t.height / 2), word, font=f, fill=(215, 38, 30, int(255 * (0.42 if canc else 0.20))), anchor='mm',
            stroke_width=int(size * 0.03) if canc else 0, stroke_fill=(255, 255, 255, int(255 * 0.35)) if canc else None)
    t = t.rotate(18, expand=True, resample=Image.BICUBIC)
    if t.width > W * 0.94 or t.height > H * 0.94:   # keep the whole word on the map
        k = min(W * 0.94 / t.width, H * 0.94 / t.height); t = t.resize((int(t.width * k), int(t.height * k)), Image.LANCZOS)
    layer.alpha_composite(t, (int((W - t.width) / 2), int((H - t.height) / 2)))
    base = img.crop((x0, y0, x1, y1)).convert('RGBA'); base.alpha_composite(layer)
    img.paste(base.convert('RGB'), (x0, y0))


def render_brand(item, post_path, story_path, style):
    # like the heavy rain alert images: a plain map with rivers and the places around the area named in big writing,
    # under the dark header and panel
    th = DARK
    if style == 'light' and item.get('area') and '_near' not in item:
        try:
            import alertimg
            ga = item['area']; cs = ga['coordinates'] if ga['type'] == 'MultiPolygon' else [ga['coordinates']]
            pts = [p for poly in cs for ring in poly[:1] for p in ring]
            lo = [min(p[0] for p in pts), max(p[0] for p in pts)]; la = [min(p[1] for p in pts), max(p[1] for p in pts)]
            step = max(1, len(pts) // 60)
            item = dict(item, _span=3.0, _big=1.6, _area_big=True,
                        _near=alertimg.nearby([lo[0] - 1, lo[1] + 1], [la[0] - 1, la[1] + 1], pts[::step], n=0),   # towns of 100+ people only
                        _lines=alertimg.rivers([lo[0] - 2, lo[1] + 2], [la[0] - 2, la[1] + 2]))
        except Exception as e:  # noqa: BLE001
            print('warning map extras skipped:', e)
    col = TYPE_COL.get(item.get('type'), (242, 194, 0))
    situ = situation(item.get('description', ''))
    more = [x for x in details(item.get('description', ''), situ) if not _OBS.search(x)]
    reps = item.get('reports')
    if reps is None: reps = reports(item.get('description', ''))
    hz = item.get('hazards') or []
    title = item.get('type', 'Warning').replace(' (Perth Area)', '')
    ppl = people_text(item.get('people') or people_in(item.get('area'))[0])
    ppl = ppl.replace('About ', 'About ').replace(' in towns in the warning area', ' people in towns in the area').replace(' people people', ' people') if ppl else ''
    towns = item.get('towns') or []

    def panel(d, Wd, y, pad, size, situ_lines, extra):
        """Draws the legend panel from y down; returns the bottom. Run once on a scratch image to measure."""
        y0 = y
        y = legend(d, pad, y, OUT_SEV[0] if 'Severe Thunderstorm' in item.get('type', '') else col, 'Warning area', ppl or ('Includes ' + ', '.join(towns[:3]) if towns else ''), th, size) + int(18 * S)
        if item.get('cells'):   # Perth storms: the storm now and its next hour (beside the warning area; on stories, a row of their own)
            tk = (item.get('tracks') or [{}])[0]
            if extra: ys, xa, xb = y - int(6 * S), pad, pad + int(Wd * 0.5)
            else: ys, xa, xb = y0, pad + int(Wd * 0.47), pad + int(Wd * 0.72)
            yb = legend(d, xa, ys, (214, 24, 24), 'Storm now', 'Bureau radar position', th, size)
            yb = max(yb, legend(d, xb, ys, (255, 150, 20), 'Next hour', ({'north': 'N', 'north-northeast': 'NNE', 'northeast': 'NE', 'east-northeast': 'ENE', 'east': 'E', 'east-southeast': 'ESE', 'southeast': 'SE', 'south-southeast': 'SSE', 'south': 'S', 'south-southwest': 'SSW', 'southwest': 'SW', 'west-southwest': 'WSW', 'west': 'W', 'west-northwest': 'WNW', 'northwest': 'NW', 'north-northwest': 'NNW'}.get(tk['heading'], tk['heading']) + ' at ~' + str(tk['kmh']) + ' km/h') if tk.get('heading') else '', th, size))
            if extra: y = yb + int(18 * S)
        if hz: y = chips(d, hz, pad, y, Wd - 2 * pad, size * 0.82) + int(18 * S)
        if reps: y = rep_pills(d, reps[:4 if extra else 2], pad, y, Wd - 2 * pad, th, size * 0.9) + int(20 * S)
        y = textbox(d, pad, y, Wd - 2 * pad, 'Weather situation', situ, size * 0.92, situ_lines, th['accent'] if th is DARK else ACCENT, th) + int(10 * S)
        if extra:
            if more: y = textbox(d, pad, y + 8 * S, Wd - 2 * pad, 'What to expect', ' '.join(more), size * 0.86, 4, th['accent'] if th is DARK else ACCENT, th) + int(10 * S)
            if towns: y = textbox(d, pad, y + 8 * S, Wd - 2 * pad, 'Locations which may be affected', ', '.join(towns), size * 0.86, 3, th['accent'] if th is DARK else ACCENT, th) + int(10 * S)
        return y

    def footer(d, Wd, Hd, pad, fh, size):
        d.line([pad, Hd - fh, Wd - pad, Hd - fh], fill=th['rule'], width=int(1.5 * S))
        d.text((pad, Hd - fh / 2), 'Warning © Bureau of Meteorology', font=font(500, size), fill=th['muted'], anchor='lm')
        d.text((Wd - pad, Hd - fh / 2), 'Unofficial copy · official warnings: bom.gov.au', font=font(400, size), fill=th['muted'], anchor='rm')

    for path, Wd, Hd, hh, tsize, size, lines, extra in ((post_path, 1080, 1080, 130, 42, 19, 5, False),     # 5 lines: the situation isn't cut off (Tom, 7 Dec)
                                                         (story_path, 1080, 1920, 170, 44, 30, 9, True)):
        if not path: continue
        Wd, Hd, hh = Wd * S, Hd * S, hh * S
        pad, fh = 36 * S, 66 * S
        scratch = ImageDraw.Draw(Image.new('RGB', (Wd, Hd)))
        ph = panel(scratch, Wd, 0, pad, size, lines, extra) + 28 * S      # panel height
        map_bot = Hd - fh - ph - 20 * S
        img = Image.new('RGB', (Wd, Hd), th['bg']); d = ImageDraw.Draw(img)
        credit = draw_map(img, (0, hh, Wd, map_bot), (dict(item, _big=1.25) if not extra and item.get('_big') else item), col, style, rounded=False, brand=True)
        stage_mark(img, (0, hh, Wd, map_bot), item)
        brand_header(img, d, Wd, hh, title, stamp(item), tsize)
        if credit:
            d.text((Wd - 16 * S, map_bot - 12 * S), credit, font=font(500, 15 if not extra else 18), fill=(235, 241, 243), anchor='rs',
                   stroke_width=int(2 * S), stroke_fill=(13, 29, 35))
        panel(d, Wd, map_bot + 30 * S, pad, size, lines, extra)
        footer(d, Wd, Hd, pad, fh, 17 if not extra else 20)
        img.resize((Wd // S, Hd // S), Image.LANCZOS).save(path, optimize=True)


if __name__ == '__main__':
    src, out = sys.argv[1], sys.argv[2]
    os.makedirs(out, exist_ok=True)
    styles = (list(BRAND) if '--brand' in sys.argv else ['night', 'satellite', 'clouds', 'poster'] if '--yellow' in sys.argv else STYLES) if any(a in sys.argv for a in ('--styles', '--brand', '--yellow')) else [STYLE]
    for w in json.load(open(src)).get('warnings', []):
        for stl in styles:
            base = os.path.join(out, w['id'] + ('-' + stl if len(styles) > 1 else ''))
            render(w, base + '-post.png', base + '-story.png', style=stl, layout='site' if '--brand' in sys.argv else 'yellow' if '--yellow' in sys.argv else None)
            print('made', base + '-post.png', base + '-story.png')
