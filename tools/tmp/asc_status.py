import json, os, subprocess, sys, urllib.request, urllib.error
KEY, KID, ISS = sys.argv[1:4]
API = 'https://api.appstoreconnect.apple.com/v1'
def tok(): return subprocess.run(['python3', 'app/ios-patch/asc-jwt.py', KEY, KID, ISS], capture_output=True, text=True).stdout.strip()
def get(p):
    req = urllib.request.Request(p if p.startswith('http') else API + p, headers={'Authorization': 'Bearer ' + tok()})
    try:
        with urllib.request.urlopen(req) as r: return json.loads(r.read())
    except urllib.error.HTTPError as e: print('R ERR', p, e.code, e.read().decode()[:300]); return {}
app = get('/apps?filter[bundleId]=com.westweatherwatchers.app')['data'][0]; AID = app['id']
for v in get(f'/apps/{AID}/appStoreVersions?filter[platform]=IOS&limit=5').get('data', []):
    a = v['attributes']; print('R version', a['versionString'], a.get('appStoreState'), a.get('appVersionState'), 'created', a.get('createdDate'), 'release', a.get('releaseType'))
for s in get(f'/reviewSubmissions?filter[app]={AID}&limit=5').get('data', []):
    a = s['attributes']; print('R submission', a.get('state'), 'submitted', a.get('submittedDate'))
