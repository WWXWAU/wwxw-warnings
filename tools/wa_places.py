"""
WA place names for naming weather stations (Dec 2026, Tom: Wunderground stations named after actual places, not
"south of Onslow"). From GeoNames (CC BY 4.0, AU.zip): towns and localities, pastoral stations and homesteads, and mine
sites in WA. Writes data/wa-places-names.json: [[name, lat, lng, kind, population]], kind P = town/locality,
H = station/homestead, M = mine.   python tools/wa_places.py AU.txt data/wa-places-names.json
"""
import json, sys
src, out = sys.argv[1], sys.argv[2]
rows = []
for line in open(src, encoding='utf-8'):
    f = line.rstrip('\n').split('\t')
    if len(f) < 15 or f[10] != '08': continue            # admin1 08 = Western Australia
    fc, code = f[6], f[7]
    if fc == 'P': k = 'P'
    elif fc == 'S' and code in ('HMSD', 'RNCH', 'FRM', 'FRMS'): k = 'H'
    elif fc == 'S' and code.startswith('MN'): k = 'M'
    else: continue
    rows.append([f[1], round(float(f[4]), 4), round(float(f[5]), 4), k, int(f[14] or 0)])
json.dump(rows, open(out, 'w'), separators=(',', ':'), ensure_ascii=False)
print(len(rows), 'places:', {k: sum(1 for r in rows if r[3] == k) for k in 'PHM'})
