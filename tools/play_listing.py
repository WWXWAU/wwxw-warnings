"""
Google Play store listing (Dec 2026). python tools/play_listing.py <service-account.json> show
                                       python tools/play_listing.py <service-account.json> set <listing.json>
'set' changes only the fields given in listing.json ({"lang": "en-AU", "shortDescription": ..., "fullDescription": ..., "title": ...})
and commits the edit. Package com.westweatherwatchers.app.
"""
import json, sys
from google.oauth2 import service_account
from googleapiclient.discovery import build
PKG = 'com.westweatherwatchers.app'
cred = service_account.Credentials.from_service_account_file(sys.argv[1], scopes=['https://www.googleapis.com/auth/androidpublisher'])
api = build('androidpublisher', 'v3', credentials=cred, cache_discovery=False)
e = api.edits().insert(packageName=PKG, body={}).execute()['id']
L = api.edits().listings().list(packageName=PKG, editId=e).execute().get('listings', [])
if sys.argv[2] == 'show':
    for l in L: print('LISTING', json.dumps(l, ensure_ascii=False))
    api.edits().delete(packageName=PKG, editId=e).execute()
else:
    want = json.load(open(sys.argv[3])); lang = want.pop('lang')
    cur = next((l for l in L if l['language'] == lang), {'language': lang}); cur.update(want)
    api.edits().listings().update(packageName=PKG, editId=e, language=lang, body=cur).execute()
    api.edits().commit(packageName=PKG, editId=e).execute()
    print('Listing updated:', lang, ', '.join(want))
