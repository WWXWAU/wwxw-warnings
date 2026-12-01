"""TestFlight external test group with a public link (no team invite needed), build added and sent to Apple's beta review.
Never touches the App Store version or submits it. Contact details are read from Apple and never printed.
Usage: python3 asc_beta.py KEY.p8 KEY_ID ISSUER_ID"""
import json, os, sys
sys.argv = sys.argv[:4] + ['-']
exec(open(os.path.join(os.path.dirname(__file__), 'asc_listing.py')).read().split("vs = call('GET'")[0])   # call(), AID, L
GROUP = 'Public testers'
D = L['description']
def has(x): return 'set' if x else 'MISSING'

# 1. Beta app review contact (Apple needs a name, phone and email for external testing)
rd = call('GET', f'/apps/{AID}/betaAppReviewDetail')['data']; ra = rd['attributes']
print('Beta review contact: first', has(ra.get('contactFirstName')), '| last', has(ra.get('contactLastName')), '| phone', has(ra.get('contactPhone')), '| email', has(ra.get('contactEmail')))
fix = {}
if not ra.get('contactFirstName'): fix['contactFirstName'] = 'Tom'
if not ra.get('contactLastName'): fix['contactLastName'] = 'Marsh'
for k, e in (('contactPhone', 'BETA_PHONE'), ('contactEmail', 'BETA_EMAIL')):
    if not ra.get(k) and os.environ.get(e): fix[k] = os.environ[e]
fix['demoAccountRequired'] = False
full = dict(ra, **fix)
missing = [k for k in ('contactPhone', 'contactEmail') if not full.get(k)]
if not missing: call('PATCH', f'/betaAppReviewDetails/{rd["id"]}', {'data': {'type': 'betaAppReviewDetails', 'id': rd['id'], 'attributes': fix}})
ra = full

# 2. Beta app description and feedback email
bl = call('GET', f'/apps/{AID}/betaAppLocalizations')['data']
mine = [x for x in bl if x['attributes']['locale'] in (L['locale'], 'en-US')]
fe = (mine[0]['attributes'].get('feedbackEmail') if mine else None) or ra.get('contactEmail')
attrs = {'description': D[:4000], 'marketingUrl': L['marketingUrl'], 'privacyPolicyUrl': L['privacyPolicyUrl']}
if fe: attrs['feedbackEmail'] = fe
if mine: call('PATCH', f'/betaAppLocalizations/{mine[0]["id"]}', {'data': {'type': 'betaAppLocalizations', 'id': mine[0]['id'], 'attributes': attrs}})
else: call('POST', '/betaAppLocalizations', {'data': {'type': 'betaAppLocalizations', 'attributes': dict(attrs, locale=L['locale']), 'relationships': {'app': {'data': {'type': 'apps', 'id': AID}}}}}, ok_fail=True)
print('Beta description set; feedback email', has(fe))

# 3. Newest processed build, its export answer and "what to test"
b = call('GET', f'/builds?filter[app]={AID}&filter[processingState]=VALID&sort=-uploadedDate&limit=1')['data'][0]; BID = b['id']
print('Build', b['attributes']['version'], '| encryption answer', b['attributes'].get('usesNonExemptEncryption'))
if b['attributes'].get('usesNonExemptEncryption') is None:
    call('PATCH', f'/builds/{BID}', {'data': {'type': 'builds', 'id': BID, 'attributes': {'usesNonExemptEncryption': False}}}, ok_fail=True)
wl = call('GET', f'/builds/{BID}/betaBuildLocalizations')['data']
what = 'Please try every tab: Obs, Rainfall, Alerts (add a postcode), Farm, Rivers and the map. Tell us anything that looks wrong or is slow.'
if wl: call('PATCH', f'/betaBuildLocalizations/{wl[0]["id"]}', {'data': {'type': 'betaBuildLocalizations', 'id': wl[0]['id'], 'attributes': {'whatsNew': what}}}, ok_fail=True)
else: call('POST', '/betaBuildLocalizations', {'data': {'type': 'betaBuildLocalizations', 'attributes': {'locale': L['locale'], 'whatsNew': what}, 'relationships': {'build': {'data': {'type': 'builds', 'id': BID}}}}}, ok_fail=True)

# 4. The external group with a public link
gs = call('GET', f'/apps/{AID}/betaGroups?limit=50')['data']
for g in gs: print('  group', g['attributes']['name'], 'internal' if g['attributes'].get('isInternalGroup') else 'external')
g = [x for x in gs if x['attributes']['name'] == GROUP]
if g: GID = g[0]['id']
else:
    GID = call('POST', '/betaGroups', {'data': {'type': 'betaGroups', 'attributes': {'name': GROUP, 'publicLinkEnabled': True, 'publicLinkLimitEnabled': True, 'publicLinkLimit': 200, 'feedbackEnabled': True},
                                              'relationships': {'app': {'data': {'type': 'apps', 'id': AID}}}}})['data']['id']
    print('Created group', GROUP)
call('PATCH', f'/betaGroups/{GID}', {'data': {'type': 'betaGroups', 'id': GID, 'attributes': {'publicLinkEnabled': True, 'publicLinkLimitEnabled': True, 'publicLinkLimit': 200}}}, ok_fail=True)
call('POST', f'/betaGroups/{GID}/relationships/builds', {'data': [{'type': 'builds', 'id': BID}]}, ok_fail=True)
print('Build added to', GROUP)

# 5. Beta review (TestFlight only)
if missing: print('NOT SENT for beta review: Apple needs', ', '.join(missing), '(add GitHub secrets BETA_PHONE / BETA_EMAIL, or fill in TestFlight > Test Information)')
else:
    st = call('GET', f'/builds/{BID}/betaAppReviewSubmission', ok_fail=True)
    if st and st.get('data'): print('Beta review already', st['data']['attributes'].get('betaReviewState'))
    else:
        r = call('POST', '/betaAppReviewSubmissions', {'data': {'type': 'betaAppReviewSubmissions', 'relationships': {'build': {'data': {'type': 'builds', 'id': BID}}}}}, ok_fail=True)
        print('Sent for beta review:', r['data']['attributes'].get('betaReviewState') if r else 'failed')
g = call('GET', f'/betaGroups/{GID}')['data']['attributes']
print('PUBLIC LINK', g.get('publicLink') or '(appears after beta review approval)')
