"""Puts the App Store listing (app/store/ios/listing.json) and screenshots on the version waiting in App Store Connect.
Never submits for review. Usage: python3 asc_listing.py KEY.p8 KEY_ID ISSUER_ID SHOTS_DIR"""
import hashlib, json, os, subprocess, sys, time, urllib.request, urllib.error
KEY, KID, ISS, SHOTS = sys.argv[1:5]
API = 'https://api.appstoreconnect.apple.com/v1'
L = json.load(open(os.path.join(os.path.dirname(__file__), '..', 'app', 'store', 'ios', 'listing.json')))
ORDER = ['2-obs', '1-rainfall', '3-alerts', '6-farm', '5-ripper', '4-rivers', '7-home']

def tok(): return subprocess.run(['python3', os.path.join(os.path.dirname(__file__), '..', 'app', 'ios-patch', 'asc-jwt.py'), KEY, KID, ISS], capture_output=True, text=True, check=True).stdout.strip()
def call(method, path, body=None, ok_fail=False):
    req = urllib.request.Request(path if path.startswith('http') else API + path, method=method, data=json.dumps(body).encode() if body is not None else None,
                                 headers={'Authorization': 'Bearer ' + tok(), 'Content-Type': 'application/json'})
    try:
        with urllib.request.urlopen(req) as r: t = r.read(); return json.loads(t) if t else {}
    except urllib.error.HTTPError as e:
        msg = e.read().decode()[:1500]
        if ok_fail: print('  (Apple said no:', e.code, msg[:400], ')'); return None
        print('ERROR', method, path, e.code, msg); raise SystemExit(1)

app = call('GET', '/apps?filter[bundleId]=com.westweatherwatchers.app')['data'][0]; AID = app['id']; print('App', AID, app['attributes'].get('name'))
vs = call('GET', f'/apps/{AID}/appStoreVersions?filter[platform]=IOS&limit=10')['data']
for v in vs: print('  version', v['attributes']['versionString'], v['attributes'].get('appStoreState'))
v = [x for x in vs if x['attributes'].get('appStoreState') in ('PREPARE_FOR_SUBMISSION', 'DEVELOPER_REJECTED', 'REJECTED', 'METADATA_REJECTED')]
if not v: print('No version waiting to be prepared'); raise SystemExit(1)
v = v[0]; VID = v['id']
# the newest processed build decides the version number (each build is 1.0.<run>)
B = call('GET', f'/builds?filter[app]={AID}&filter[processingState]=VALID&sort=-uploadedDate&limit=1&include=preReleaseVersion')
VER = B['included'][0]['attributes']['version'] if B.get('data') and B.get('included') else '1.0.7'
call('PATCH', f'/appStoreVersions/{VID}', {'data': {'type': 'appStoreVersions', 'id': VID, 'attributes': {'versionString': VER, 'copyright': L['copyright']}}})
print('Version set to', VER)

# the version's text
locs = call('GET', f'/appStoreVersions/{VID}/appStoreVersionLocalizations')['data']
print('  version languages:', [x['attributes']['locale'] for x in locs])
loc = [x for x in locs if x['attributes']['locale'] == L['locale']] or locs
LID = loc[0]['id']
call('PATCH', f'/appStoreVersionLocalizations/{LID}', {'data': {'type': 'appStoreVersionLocalizations', 'id': LID, 'attributes': {
    'description': L['description'], 'keywords': L['keywords'], 'promotionalText': L['promotionalText'], 'supportUrl': L['supportUrl'], 'marketingUrl': L['marketingUrl']}}})
print('Description, keywords, promotional text and links set for', loc[0]['attributes']['locale'])

# the app's name, subtitle, privacy policy and category
infos = call('GET', f'/apps/{AID}/appInfos')['data']
info = [i for i in infos if i['attributes'].get('appStoreState') != 'READY_FOR_SALE'][0]; IID = info['id']
il = call('GET', f'/appInfos/{IID}/appInfoLocalizations')['data']
il = [x for x in il if x['attributes']['locale'] == L['locale']] or il
call('PATCH', f"/appInfoLocalizations/{il[0]['id']}", {'data': {'type': 'appInfoLocalizations', 'id': il[0]['id'], 'attributes': {'name': L['name'], 'subtitle': L['subtitle'], 'privacyPolicyUrl': L['privacyPolicyUrl']}}})
print('Name, subtitle and privacy policy link set')
call('PATCH', f'/appInfos/{IID}', {'data': {'type': 'appInfos', 'id': IID, 'relationships': {'primaryCategory': {'data': {'type': 'appCategories', 'id': 'WEATHER'}}}}}, ok_fail=True)
print('Category: Weather')

# screenshots (6.9-inch iPhone slot, 1290 x 2796); replaces any already there
sets = call('GET', f'/appStoreVersionLocalizations/{LID}/appScreenshotSets')['data']
TYPE = 'APP_IPHONE_67'
s = [x for x in sets if x['attributes']['screenshotDisplayType'] == TYPE]
if s: SID = s[0]['id']
else: SID = call('POST', '/appScreenshotSets', {'data': {'type': 'appScreenshotSets', 'attributes': {'screenshotDisplayType': TYPE}, 'relationships': {'appStoreVersionLocalization': {'data': {'type': 'appStoreVersionLocalizations', 'id': LID}}}}})['data']['id']
for old in call('GET', f'/appScreenshotSets/{SID}/appScreenshots')['data']: call('DELETE', f"/appScreenshots/{old['id']}")
for n in ORDER:
    f = os.path.join(SHOTS, n + '.png'); data = open(f, 'rb').read()
    r = call('POST', '/appScreenshots', {'data': {'type': 'appScreenshots', 'attributes': {'fileName': n + '.png', 'fileSize': len(data)}, 'relationships': {'appScreenshotSet': {'data': {'type': 'appScreenshotSets', 'id': SID}}}}})['data']
    for op in r['attributes']['uploadOperations']:
        part = data[op['offset']:op['offset'] + op['length']]
        req = urllib.request.Request(op['url'], method=op['method'], data=part, headers={h['name']: h['value'] for h in op['requestHeaders']})
        urllib.request.urlopen(req).read()
    call('PATCH', f"/appScreenshots/{r['id']}", {'data': {'type': 'appScreenshots', 'id': r['id'], 'attributes': {'uploaded': True, 'sourceFileChecksum': hashlib.md5(data).hexdigest()}}})
    print('Screenshot uploaded:', n)

# the newest processed build, attached to this version (not submitted)
time.sleep(3)
b = B.get('data') or []
if b:
    call('PATCH', f'/appStoreVersions/{VID}/relationships/build', {'data': {'type': 'builds', 'id': b[0]['id']}}, ok_fail=True)
    print('Build attached:', b[0]['attributes']['version'])
else: print('No processed build yet to attach')
print('Done. Nothing was submitted for review.')
