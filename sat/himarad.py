"""Pseudo radar from the Himawari-9 satellite (Tom, 23 Dec 2026), SHADOW TEST: not on the website or app.

v2 (Tom: "use the enhanced IR and water vapour"): rain RATE per pixel, shown as radar-style reflectivity.
  1. Auto-Estimator (Vicente et al. 1998): R = 1.1183e11 exp(-3.6382e-2 T^1.2) mm/h from the B13 temperature.
  2. Hydro-Estimator idea: only tops colder than their surroundings (50 km) rain; the rest of a cloud shield
     (anvil) gets none, apart from light rain close to an active core (24 Dec: anvils were showing as rain).
  3. Water vapour minus IR (B08 6.2 um - B13): near 0 or positive = tops reaching the stratosphere (overshooting),
     the standard deep-convection test: these are the storm cores, and get a boost.
  4. Split window (B13 - B15) drops thin cirrus, as before.
  dBZ = 10 log10(200 R^1.6) (Marshall-Palmer), coloured like a radar.

Every slot (10 min) Himawari scans the full disk. From NOAA's free copy (noaa-himawari9 on AWS) we take two
infrared channels for the strips over WA:
  B13 (10.4 um) cloud-top temperature: the colder, the taller the cloud. Storm towers reach -40 to -80 C.
  B15 (12.4 um) used against B13: thin high cloud (cirrus, old anvils) shows a big B13-B15 difference and
              isn't raining much, so it's left out (the split-window test used in satellite rain estimates).
"Rain" = thick cloud colder than RAIN_K, scaled by how cold; "cores" = the coldest, bumpiest tops (colder than
their surroundings), where the heaviest storms usually are. Motion: optical flow between this slot and the one
20 min earlier (B13), used for a short look-ahead.

Usage: python3 sat/himarad.py OUT_DIR [YYYYMMDD_HHMM]
Writes OUT/himarad.png (the map), OUT/himarad.json (slot, cores with motion), OUT/himarad-grid.npz (for checking).
"""
import bz2, datetime as dt, glob, io, json, math, os, sys, urllib.request
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
BUCKET = 'https://noaa-himawari9.s3.amazonaws.com/'
SEGS = ['0610', '0710', '0810', '0910']          # the strips that cover WA (about 0 to 45 S)
LON0, LON1, LAT0, LAT1, RES = 108.0, 132.0, -9.0, -37.0, 0.02   # 24 Dec: 2 km, Himawari's native infrared detail (was 0.04)
SC = 0.04 / RES   # pixel sizes below were set at 0.04 degrees; scaled so the method is the same at any detail
RAIN_K, CORE_K, THIN_BTD = 240.0, 215.0, 2.5      # K: rain colder than -33 C, cores colder than -58 C; thin cirrus BTD
AWST = dt.timezone(dt.timedelta(hours=8))


def fetch(slot, band, tmp):
    d, hm = slot.split('_'); out = []
    for s in SEGS:
        name = 'HS_H09_%s_%s_B%s_FLDK_R20_S%s.DAT' % (d, hm, band, s)
        url = '%sAHI-L1b-FLDK/%s/%s/%s/%s/%s.bz2' % (BUCKET, d[:4], d[4:6], d[6:], hm, name)
        p = os.path.join(tmp, name)
        if not os.path.exists(p):
            with urllib.request.urlopen(url, timeout=60) as r: open(p, 'wb').write(bz2.decompress(r.read()))
        out.append(p)
    return out


def latest_slot():
    now = dt.datetime.now(dt.timezone.utc) - dt.timedelta(minutes=25)   # NOAA's copy lands about 15-20 min after the scan
    for k in range(6):
        t = now - dt.timedelta(minutes=10 * k); t = t.replace(minute=t.minute // 10 * 10, second=0, microsecond=0)
        slot = t.strftime('%Y%m%d_%H%M')
        key = 'AHI-L1b-FLDK/%s/%s/%s/HS_H09_%s_B15_FLDK_R20_S0910.DAT.bz2' % (t.strftime('%Y'), t.strftime('%m'), t.strftime('%d') + '/' + t.strftime('%H%M'), slot)
        try:
            urllib.request.urlopen(urllib.request.Request(BUCKET + key, method='HEAD'), timeout=20); return slot
        except Exception: continue
    return None


def load(slot, tmp, area, want_wv=True):
    from satpy import Scene
    bands = ('13', '15', '08') if want_wv else ('13',)
    files = [f for b in bands for f in fetch(slot, b, tmp)]
    sc = Scene(reader='ahi_hsd', filenames=files); sc.load(['B' + b for b in bands])
    r = sc.resample(area, resampler='nearest', radius_of_influence=4000)
    return [np.asarray(r['B' + b].values, dtype=np.float32) for b in bands]


def compute(b13, b15, b08, sh=None):
    """Rain rate (mm/h), storm cores and the B13 field for one slot."""
    import cv2
    f = np.nan_to_num(b13, nan=300).astype(np.float32)
    thick = (b13 - b15) < THIN_BTD
    wvir = np.nan_to_num(b08 - b13, nan=-30)
    # Hydro-Estimator: compare each pixel with its surroundings (~50 km box), clouds only
    cl = (f < 253).astype(np.float32); kk = int(25 * SC) | 1; k = (kk, kk)
    mean = cv2.blur(f * cl, k) / np.maximum(cv2.blur(cl, k), 1e-3)
    sq = cv2.blur(f * f * cl, k) / np.maximum(cv2.blur(cl, k), 1e-3); sd = np.sqrt(np.maximum(sq - mean * mean, 0))
    z = (mean - f) / np.maximum(sd, 1.5)
    # 24 Dec (Tom: "looking at the anvil too much"): no rain from being cold alone. Rain comes from
    #  (a) tops colder than their ~50 km surroundings (Hydro-Estimator), nothing where they're not, and
    #  (b) light rain under thick cloud only close to an active core (within ~40 km, fading), not the whole anvil.
    w = np.clip(0.6 * z, 0.0, 1.6)
    core0 = (f < CORE_K) & (wvir > -1.0)
    if core0.any():
        dist = cv2.distanceTransform((~core0).astype(np.uint8), cv2.DIST_L2, 5) * RES * 111.0   # km to the nearest core
        near = 0.35 * np.exp(-dist / 25.0) * ((f < 235) & thick)
    else:
        near = np.zeros_like(f)
    w = np.maximum(w, near)
    w = np.where(core0, np.maximum(w, 1.0) * 1.25, w)                   # overshooting tops (WV-IR near 0 or +)
    ae = 0.45 * 1.1183e11 * np.exp(-3.6382e-2 * np.power(np.clip(f, 180, 320), 1.2))   # Auto-Estimator, mm/h (x0.45: it reads high against our gauges)
    rate = np.where((f < 245) & (thick | (wvir > -3)), ae * w, 0.0).astype(np.float32)
    # light, steady rain from the thick part of an old storm's cloud (24 Dec: gauges under decaying storms got 1-5 mm):
    # light only (blues), never heavy colours, and only where it's thick and very cold
    strat = np.where(((b13 - b15) < 2.7) & (f < 233), 0.6 + 1.4 * np.clip((233 - f) / 20, 0, 1), 0.0)   # tuned 24 Dec on Kimberley gauges: wet ones sat under tops -40 C and colder, BTD under 2.7
    rate = np.maximum(rate, strat.astype(np.float32))
    # 24 Dec (Tom): the anvil blown off downshear reads as rain and makes the storm look like it's moving that way.
    # Away from the active tops (cores, or tops clearly colder than around them), rain on the downshear side fades
    # out over ~6-30 km; the core and the upshear side (where new cells grow) are kept.
    if sh is not None:
        ex, ey, strength = sh
        src = core0 | (cv2.GaussianBlur(rate, (0, 0), 1.0) >= 8)   # the storms themselves (heavy rain or overshooting tops), not cold spots in the anvil
        if src.any():
            d, lbl = cv2.distanceTransformWithLabels((~src).astype(np.uint8), cv2.DIST_L2, 5, labelType=cv2.DIST_LABEL_PIXEL)
            ys, xs = np.nonzero(src); pos = np.zeros((lbl.max() + 1, 2), np.float32); pos[lbl[ys, xs]] = np.stack([xs, ys], 1)
            ny, nx = f.shape; X, Y = np.meshgrid(np.arange(nx, dtype=np.float32), np.arange(ny, dtype=np.float32))
            dx, dy = X - pos[lbl, 0], Y - pos[lbl, 1]; dd = np.maximum(np.hypot(dx, dy), 1e-3)
            cosang = (dx * ex + dy * ey) / dd; km = d * RES * 111.0
            cut = 0.95 * np.clip(cosang * 1.3, 0, 1) * np.clip((km - 6) / 24, 0, 1) * strength
            cut = cv2.GaussianBlur(cut.astype(np.float32), (0, 0), 3.0 * SC)
            rate = np.where(src, rate, rate * (1 - cut)).astype(np.float32)
    rate = np.minimum(rate, 150.0)
    rate[np.isnan(b13)] = 0
    core = (f < CORE_K) & (wvir > -1.0) & thick
    return rate, core, f


def main(out, slot=None):
    from pyresample.geometry import AreaDefinition
    import cv2
    os.makedirs(out, exist_ok=True); tmp = os.path.join(out, 'hsd'); os.makedirs(tmp, exist_ok=True)
    nx, ny = int(round((LON1 - LON0) / RES)), int(round((LAT0 - LAT1) / RES))
    area = AreaDefinition('wa', 'WA', 'wa', {'proj': 'longlat', 'datum': 'WGS84'}, nx, ny, (LON0, LAT1, LON1, LAT0))
    slot = slot or latest_slot()
    if not slot: print('No Himawari slot found'); return
    t = dt.datetime.strptime(slot, '%Y%m%d_%H%M').replace(tzinfo=dt.timezone.utc)
    prev = (t - dt.timedelta(minutes=20)).strftime('%Y%m%d_%H%M')
    b13, b15, b08 = load(slot, tmp, area)
    p13 = None
    try: p13, = load(prev, tmp, area, want_wv=False)
    except Exception as e: print('No earlier slot for motion:', e)
    import cv2
    try: sh = shear(slot, tmp, b13.shape)
    except Exception as e: sh = None; print('no shear:', str(e)[:100])
    rate, core, f = compute(b13, b15, b08, sh); rain = rate
    n, lab, st, cen = cv2.connectedComponentsWithStats(core.astype(np.uint8), 8)
    # motion (pixels per 20 min) from optical flow on the B13 fields
    flow = None
    if p13 is not None:
        a = np.clip((300 - np.nan_to_num(p13, nan=300)) * 3, 0, 255).astype(np.uint8)
        b = np.clip((300 - f) * 3, 0, 255).astype(np.uint8)
        flow = cv2.calcOpticalFlowFarneback(a, b, None, 0.5, 4, int(25 * SC), 5, 7, 1.5, 0)
    cores = []
    for i in range(1, n):
        if st[i, cv2.CC_STAT_AREA] < 3 * SC * SC: continue
        cx, cy = cen[i]; lo = LON0 + (cx + 0.5) * RES; la = LAT0 - (cy + 0.5) * RES
        m = lab == i; tmin = float(f[m].min())
        c = {'lat': round(la, 2), 'lng': round(lo, 2), 'px': int(st[i, cv2.CC_STAT_AREA]), 'tmin': round(tmin - 273.15, 1)}
        if flow is not None:
            u, v = float(np.median(flow[..., 0][m])), float(np.median(flow[..., 1][m]))   # px per 20 min
            ekm = u * RES * 111.2 * math.cos(math.radians(la)) * 3; nkm = -v * RES * 111.2 * 3   # km/h
            c['spd'] = round(math.hypot(ekm, nkm)); c['dir'] = round((math.degrees(math.atan2(ekm, nkm)) + 360) % 360)
        cores.append(c)
    np.savez_compressed(os.path.join(out, 'himarad-grid.npz'), b13=b13, b15=b15, b08=b08, rate=rate)
    render(out, slot, rain, core, cores, nx, ny)
    json.dump({'slot': slot, 'made': dt.datetime.now(AWST).isoformat(timespec='minutes'), 'cores': cores}, open(os.path.join(out, 'himarad.json'), 'w'), separators=(',', ':'))
    print('Himawari', slot, 'cores', len(cores), 'rain px', int((rain > 0.1).sum()), 'max mm/h %.0f' % float(rain.max()))


def render(out, slot, rain, core, cores, nx, ny):
    from PIL import Image, ImageDraw, ImageFont
    W = 900; kx = W / (LON1 - LON0)
    def merc(la): return math.log(math.tan(math.pi / 4 + math.radians(la) / 2))
    ky = kx * 180 / math.pi; y0 = merc(LAT0); top = 90; H = int((y0 - merc(LAT1)) * ky) + top + 90
    P = lambda lo, la: ((lo - LON0) * kx, top + (y0 - merc(la)) * ky)
    img = Image.new('RGB', (W, H), (226, 236, 242)); d = ImageDraw.Draw(img, 'RGBA')
    st = json.load(open(os.path.join(ROOT, 'wxvideo', 'aus_states.json')))
    for nm, g in st.items():
        for poly in (g['coordinates'] if g['type'] == 'MultiPolygon' else [g['coordinates']]):
            d.polygon([P(*c) for c in poly[0]], fill=(248, 247, 242) if nm == 'Western Australia' else (238, 238, 234))
    # rain layer, sampled per output pixel (Mercator rows -> lat rows of the grid)
    ys = np.arange(top, H - 90) + 0.5; lat = np.degrees(2 * np.arctan(np.exp(y0 - (ys - top) / ky)) - math.pi / 2)
    import cv2
    rs = cv2.GaussianBlur(rain.astype(np.float32), (0, 0), 1.0 * SC)
    fy = np.clip((LAT0 - lat) / RES - 0.5, 0, ny - 1.001); fx = np.clip(((np.arange(W) + 0.5) / kx) / RES - 0.5, 0, nx - 1.001)
    mx, my = np.meshgrid(fx.astype(np.float32), fy.astype(np.float32))
    r = cv2.remap(rs, mx, my, cv2.INTER_LINEAR)
    cm = cv2.remap(core.astype(np.uint8) * 255, mx, my, cv2.INTER_NEAREST) > 0
    edge = cm & ~cv2.erode(cm.astype(np.uint8), np.ones((3, 3), np.uint8)).astype(bool)   # cores drawn as outlines
    dbz = np.where(r > 0.1, 10 * np.log10(200 * np.power(np.maximum(r, 0.1), 1.6)), -99)
    stops = [(15, (170, 210, 245)), (20, (110, 170, 240)), (25, (60, 120, 220)), (30, (40, 175, 90)), (35, (30, 140, 50)), (40, (250, 215, 40)),
             (45, (245, 150, 30)), (50, (225, 50, 40)), (55, (170, 20, 60)), (60, (120, 20, 120))]
    lay = np.zeros(r.shape + (4,), np.uint8)
    for th, c in stops: lay[dbz >= th] = c + (215,)
    lay[edge] = (60, 0, 50, 255)
    ov = Image.new('RGBA', (W, H), (0, 0, 0, 0)); ov.paste(Image.fromarray(lay, 'RGBA'), (0, top)); img.paste(ov, (0, 0), ov); d = ImageDraw.Draw(img, 'RGBA')
    D = json.load(open(os.path.join(ROOT, 'data', 'districts.json')))
    for x in D['districts']:
        for ring in x['rings']: d.line([P(*c) for c in ring] + [P(*ring[0])], fill=(130, 140, 150, 200), width=1)
    drawn = []
    for c in sorted(cores, key=lambda c: -c['px']):   # motion arrows on the bigger cores, spaced out: where it'd be in an hour
        if not (c.get('spd') and c['px'] >= 30 * SC * SC and c['spd'] >= 10) or len(drawn) >= 14: continue
        xa, ya = P(c['lng'], c['lat'])
        if any((xa - u) ** 2 + (ya - w) ** 2 < 70 ** 2 for u, w in drawn): continue
        drawn.append((xa, ya))
        if True:
            x0, y0p = P(c['lng'], c['lat']); a = math.radians(c['dir']); L = 36   # direction (fixed length), speed written on
            x1, y1 = x0 + L * math.sin(a), y0p - L * math.cos(a)
            d.line([(x0, y0p), (x1, y1)], fill=(30, 30, 30, 230), width=3)
            for s in (-0.5, 0.5): d.line([(x1, y1), (x1 - 10 * math.sin(a + s), y1 + 10 * math.cos(a + s))], fill=(30, 30, 30, 230), width=3)
            d.text((x1 + 4, y1 - 8), '%d km/h' % c['spd'], font=ImageFont.truetype(os.path.join(ROOT, 'wxvideo', 'Lexend.ttf'), 12), fill=(30, 30, 30), stroke_width=2, stroke_fill=(255, 255, 255))
    tw = json.load(open(os.path.join(ROOT, 'wxvideo', 'towns.json')))
    F = lambda s: ImageFont.truetype(os.path.join(ROOT, 'wxvideo', 'Lexend.ttf'), s)
    for t in tw:
        if t['n'] in ('Perth', 'Geraldton', 'Carnarvon', 'Exmouth', 'Karratha', 'Port Hedland', 'Broome', 'Kununurra', 'Halls Creek', 'Newman', 'Meekatharra', 'Kalgoorlie', 'Esperance', 'Albany', 'Wiluna', 'Fitzroy Crossing', 'Derby', 'Onslow'):
            x, y = P(t['lng'], t['lat']); d.ellipse([x - 3, y - 3, x + 3, y + 3], fill=(40, 50, 60)); d.text((x + 6, y - 9), t['n'], font=F(14), fill=(40, 50, 60), stroke_width=2, stroke_fill=(255, 255, 255))
    tt = dt.datetime.strptime(slot, '%Y%m%d_%H%M').replace(tzinfo=dt.timezone.utc).astimezone(AWST)
    d.rectangle([0, 0, W, top], fill=(18, 30, 48)); d.rectangle([0, H - 90, W, H], fill=(18, 30, 48))
    d.text((20, 16), 'Pseudo radar from satellite (shadow test)', font=F(30), fill='white')
    d.text((22, 56), 'Himawari-9 infrared · ' + tt.strftime('%a %-d %b %-I:%M %p AWST').replace('AM', 'am').replace('PM', 'pm') + ' · estimate, not radar', font=F(16), fill=(205, 215, 228))
    x = 20
    for th, c in stops: d.rectangle([x, H - 72, x + 30, H - 56], fill=c); x += 31
    for lbl, i in (('Light', 0), ('Moderate', 4), ('Heavy', 7), ('Extreme', 9)): d.text((20 + 31 * i, H - 50), lbl, font=F(12), fill=(205, 215, 228))
    d.text((20, H - 30), 'Radar-style scale (dBZ 15 to 60+), estimated from the satellite', font=F(11), fill=(160, 172, 188))
    d.rectangle([350, H - 72, 380, H - 56], outline=(255, 255, 255), width=2); d.text((388, H - 72), 'Overshooting tops (storm cores)', font=F(12), fill=(205, 215, 228))
    d.text((W - 300, H - 72), 'Arrows: which way the big cores are moving', font=F(12), fill=(205, 215, 228))
    img.save(os.path.join(out, 'himarad.png'))


DBZ_STOPS = [(15, (170, 210, 245)), (20, (110, 170, 240)), (25, (60, 120, 220)), (30, (40, 175, 90)), (35, (30, 140, 50)), (40, (250, 215, 40)),
             (45, (245, 150, 30)), (50, (225, 50, 40)), (55, (170, 20, 60)), (60, (120, 20, 120))]


def overlay(rate, path, W=2200):
    """See-through radar-style overlay in Web Mercator rows (so it sits right on the web map) over LON0..LON1, LAT1..LAT0."""
    import cv2
    from PIL import Image
    ny, nx = rate.shape
    def merc(la): return math.log(math.tan(math.pi / 4 + math.radians(la) / 2))
    H = int(round(W * (merc(LAT0) - merc(LAT1)) / math.radians(LON1 - LON0)))
    ys = (np.arange(H) + 0.5) / H; lat = np.degrees(2 * np.arctan(np.exp(merc(LAT0) - ys * (merc(LAT0) - merc(LAT1)))) - math.pi / 2)
    fy = np.clip((LAT0 - lat) / RES - 0.5, 0, ny - 1.001).astype(np.float32); fx = np.clip((np.arange(W) + 0.5) / W * nx - 0.5, 0, nx - 1.001).astype(np.float32)
    mx, my = np.meshgrid(fx, fy)
    r = cv2.remap(cv2.GaussianBlur(rate.astype(np.float32), (0, 0), 0.8 * SC), mx, my, cv2.INTER_LINEAR)
    dbz = np.where(r > 0.1, 10 * np.log10(200 * np.power(np.maximum(r, 0.1), 1.6)), -99)
    lay = np.zeros((H, W, 4), np.uint8)
    for th, c in DBZ_STOPS: lay[dbz >= th] = c + (225,)
    Image.fromarray(lay, 'RGBA').save(path)


_GFS = {}
def _gkey(slot):
    t = dt.datetime.strptime(slot, '%Y%m%d_%H%M')
    newest = dt.datetime.utcnow() - dt.timedelta(hours=4, minutes=40)   # a GFS run is on NOMADS about 4.5 h after its time
    c = min(t, newest); cyc = c.replace(hour=c.hour // 6 * 6, minute=0, second=0, microsecond=0); return cyc, int(round((t - cyc).total_seconds() / 3600))


def steer(slot, tmp):
    """GFS 0.25 deg steering wind for the slot's time (mean of 850/700/500 hPa, NOAA NOMADS, free): fn(lat, lng) ->
    (km/h east, km/h north), or None if it can't be had."""
    key = _gkey(slot); cyc, fh = key
    if key not in _GFS:
        _GFS[key] = None
        try:
            import xarray as xr
            d, h = cyc.strftime('%Y%m%d'), cyc.strftime('%H')
            u = ('https://nomads.ncep.noaa.gov/cgi-bin/filter_gfs_0p25.pl?dir=%%2Fgfs.%s%%2F%s%%2Fatmos&file=gfs.t%sz.pgrb2.0p25.f%03d'
                 '&var_UGRD=on&var_VGRD=on&lev_850_mb=on&lev_700_mb=on&lev_500_mb=on&lev_250_mb=on&subregion=&toplat=%d&leftlon=%d&rightlon=%d&bottomlat=%d') % (d, h, h, fh, int(LAT0) + 1, int(LON0) - 1, int(LON1) + 1, int(LAT1) - 1)
            pth = os.path.join(tmp, 'gfs_%s%s_%03d.grb' % (d, h, fh))
            open(pth, 'wb').write(urllib.request.urlopen(u, timeout=60).read())
            ds = xr.open_dataset(pth, engine='cfgrib', backend_kwargs={'filter_by_keys': {'typeOfLevel': 'isobaricInhPa'}, 'indexpath': ''})
            lo3 = ds.isobaricInhPa.isin([850, 700, 500])
            uu, vv = ds.u.where(lo3, drop=True).mean('isobaricInhPa').load(), ds.v.where(lo3, drop=True).mean('isobaricInhPa').load()
            hu, hv = ds.u.sel(isobaricInhPa=250).load(), ds.v.sel(isobaricInhPa=250).load()
            _GFS[key] = (uu, vv, hu, hv); print('steering wind: GFS %s %sz +%dh' % (d, h, fh))
        except Exception as e: print('no GFS steering wind:', str(e)[:120])
    if not _GFS[key]: return None
    uu, vv = _GFS[key][:2]
    return lambda la, lo: (float(uu.sel(latitude=la, longitude=lo, method='nearest')) * 3.6, float(vv.sel(latitude=la, longitude=lo, method='nearest')) * 3.6)


def shear(slot, tmp, shape):
    """24 Dec (Tom: the anvil blown off the top by the high-level shear makes storms look like they travel that way):
    the 250 hPa wind minus the steering wind, on our grid, as (east, south) unit vectors and a 0-1 strength
    (full at 40 km/h+). None without GFS."""
    if not steer(slot, tmp): return None
    uu, vv, hu, hv = _GFS[_gkey(slot)]
    ny, nx = shape
    lats = LAT0 - (np.arange(ny) + 0.5) * RES; lons = LON0 + (np.arange(nx) + 0.5) * RES
    su = (hu - uu).interp(latitude=lats, longitude=lons).values * 3.6; sv = (hv - vv).interp(latitude=lats, longitude=lons).values * 3.6
    su = np.nan_to_num(su); sv = np.nan_to_num(sv); mag = np.hypot(su, sv)
    return (su / np.maximum(mag, 1e-3)).astype(np.float32), (-sv / np.maximum(mag, 1e-3)).astype(np.float32), np.clip((mag - 10) / 30, 0, 1).astype(np.float32)


def cells(slot, f, b13, b15, rate, tmp, area, path):
    """Storm cells and growing storms for one frame (24 Dec, Tom: "show storm movement" + growing-storm test).
    Against the frame 10 minutes earlier: optical flow gives each rain cell's movement; the earlier frame moved along
    that flow gives each pixel's cloud-top cooling. Tops cooling 10 K or more in 10 minutes while still warmer than
    -60 C = an updraft building (the cloud-top cooling idea used in satellite nowcasting), usually before lightning.
    Writes {cells: [[lat, lng, km/h, toward deg, max mm/h, km2]], grow: [[lat, lng, K per 10 min, top C]]}."""
    import cv2
    t = dt.datetime.strptime(slot, '%Y%m%d_%H%M'); prev = (t - dt.timedelta(minutes=10)).strftime('%Y%m%d_%H%M')
    p13, p15, p08 = load(prev, tmp, area)
    for x in glob.glob(os.path.join(tmp, '*' + prev + '*')): os.remove(x)
    g = np.nan_to_num(p13, nan=300).astype(np.float32)
    a = np.clip((300 - g) * 3, 0, 255).astype(np.uint8); b = np.clip((300 - f) * 3, 0, 255).astype(np.uint8)
    flow = cv2.calcOpticalFlowFarneback(a, b, None, 0.5, 4, int(15 * SC), 5, 7, 1.5, 0)   # cloud tops, pixels per 10 min (for the cooling)
    # 24 Dec (Tom: arrows opposite to the radar): the tops are mostly anvil, blown east by the 200-300 hPa winds, while
    # the storms on radar went west with the 850-500 hPa winds. So cells move with the GFS steering wind (mean of
    # 850/700/500 hPa). No GFS = no arrows (better none than wrong).
    st_uv = steer(slot, tmp)
    ny, nx = f.shape; X, Y = np.meshgrid(np.arange(nx, dtype=np.float32), np.arange(ny, dtype=np.float32))
    adv = cv2.remap(g, X - flow[..., 0], Y - flow[..., 1], cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    dT = cv2.GaussianBlur(f - adv, (0, 0), 1.0)
    px_km = RES * 111.2
    out = {'v': 5, 'cells': [], 'grow': []}   # v2: stricter growing-storm rule; v4: GFS steering wind; v5: anvil cut downshear
    n, lab, st, cen = cv2.connectedComponentsWithStats((cv2.GaussianBlur(rate, (0, 0), 1.0) >= 5).astype(np.uint8), 8)
    for i in range(1, n):
        if st[i, cv2.CC_STAT_AREA] < 25 * SC * SC: continue
        m = lab == i; cx, cy = cen[i]; la = LAT0 - (cy + 0.5) * RES; lo = LON0 + (cx + 0.5) * RES
        e, nn = st_uv(la, lo) if st_uv else (0.0, 0.0)   # km/h east, north
        out['cells'].append([round(la, 3), round(lo, 3), round(math.hypot(e, nn)), round((math.degrees(math.atan2(e, nn)) + 360) % 360), round(float(rate[m].max()), 1), round(st[i, cv2.CC_STAT_AREA] * px_km * px_km * math.cos(math.radians(la)))])
    # 24 Dec: stricter after the first look (82 rings, too busy): 10 K+ in 10 min, ~25 km2+, rings within 30 km merged
    grow = (dT <= -10) & (f < 263) & (f > 213) & ((b13 - b15) < 4)
    n, lab, st, cen = cv2.connectedComponentsWithStats(grow.astype(np.uint8), 8)
    cand = []
    for i in range(1, n):
        if st[i, cv2.CC_STAT_AREA] < 6 * SC * SC: continue
        m = lab == i; cx, cy = cen[i]
        cand.append([round(LAT0 - (cy + 0.5) * RES, 3), round(LON0 + (cx + 0.5) * RES, 3), round(float(dT[m].min()), 1), round(float(f[m].min()) - 273.15)])
    for c in sorted(cand, key=lambda c: c[2]):   # strongest cooling first
        if all(111.2 * math.hypot(c[0] - k[0], (c[1] - k[1]) * math.cos(math.radians(c[0]))) > 30 for k in out['grow']): out['grow'].append(c)
    json.dump(out, open(path, 'w'), separators=(',', ':'))


def frames(out, keep_h=6, back=7):
    """Frames for the /satradar/ page: OUT/frames/<slot>.png for every 10-min slot in the last hour not already there,
    then OUT/frames.json listing the last keep_h hours (older frames deleted)."""
    from pyresample.geometry import AreaDefinition
    fd = os.path.join(out, 'frames'); os.makedirs(fd, exist_ok=True); tmp = os.path.join(out, 'hsd'); os.makedirs(tmp, exist_ok=True)
    nx, ny = int(round((LON1 - LON0) / RES)), int(round((LAT0 - LAT1) / RES))
    area = AreaDefinition('wa', 'WA', 'wa', {'proj': 'longlat', 'datum': 'WGS84'}, nx, ny, (LON0, LAT1, LON1, LAT0))
    last = latest_slot()
    if not last: print('No Himawari slot found'); return
    t = dt.datetime.strptime(last, '%Y%m%d_%H%M')
    # the newest slots first, then any gap in the last 24 hours (24 Dec: a 12-2 am gap), up to 12 of those a run
    want = [(t - dt.timedelta(minutes=10 * k)).strftime('%Y%m%d_%H%M') for k in range(back)]
    def jv(x):
        try: return json.load(open(os.path.join(fd, x + '.json'))).get('v', 1)
        except Exception: return 0
    done = lambda x: os.path.exists(os.path.join(fd, x + '.png')) and (jv(x) >= 5 or x < (t - dt.timedelta(hours=6)).strftime('%Y%m%d_%H%M'))
    gaps = [x for x in ((t - dt.timedelta(minutes=10 * k)).strftime('%Y%m%d_%H%M') for k in range(back, 144)) if not done(x)]   # missing frames, or (last 6 h) frames without movement yet
    for sl in want + gaps[:12]:
        pth = os.path.join(fd, sl + '.png')
        if done(sl): continue
        try:
            b13, b15, b08 = load(sl, tmp, area)
            try: sh = shear(sl, tmp, b13.shape)
            except Exception as e: sh = None; print('no shear:', str(e)[:100])
            rate, core, f = compute(b13, b15, b08, sh); overlay(rate, pth)
            try: cells(sl, f, b13, b15, rate, tmp, area, os.path.join(fd, sl + '.json'))
            except Exception as e: print('cells', sl, 'not made:', str(e)[:120])
            print('frame', sl)
        except Exception as e: print('frame', sl, 'not made:', str(e)[:120])
        for x in glob.glob(os.path.join(tmp, '*' + sl + '*')): os.remove(x)
    cut = (t - dt.timedelta(hours=keep_h)).strftime('%Y%m%d_%H%M')
    have = sorted(os.path.basename(x)[:-4] for x in glob.glob(os.path.join(fd, '*.png')))
    for sl in have:
        if sl < cut:
            os.remove(os.path.join(fd, sl + '.png'))
            if os.path.exists(os.path.join(fd, sl + '.json')): os.remove(os.path.join(fd, sl + '.json'))
    have = [sl for sl in have if sl >= cut]
    json.dump({'made': dt.datetime.now(AWST).isoformat(timespec='minutes'), 'bounds': [LON0, LAT1, LON1, LAT0],
               'frames': [dict({'s': sl, 't': dt.datetime.strptime(sl, '%Y%m%d_%H%M').replace(tzinfo=dt.timezone.utc).isoformat()}, **({'c': 1} if os.path.exists(os.path.join(fd, sl + '.json')) else {})) for sl in have]},
              open(os.path.join(out, 'frames.json'), 'w'), separators=(',', ':'))
    print('frames kept', len(have))


if __name__ == '__main__':
    if len(sys.argv) > 2 and sys.argv[1] == 'frames': frames(sys.argv[2], keep_h=168, back=int(sys.argv[3]) if len(sys.argv) > 3 else 7); sys.exit()   # 7 days kept for the page's date picker
    main(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else None)
