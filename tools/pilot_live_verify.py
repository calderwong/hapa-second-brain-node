"""Read-only verification against the existing owner server; never print note text."""
import http.cookiejar
import json
import urllib.error
import urllib.request

base='http://127.0.0.1:8767'
jar=http.cookiejar.CookieJar()
client=urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
headers={'Origin':base,'Sec-Fetch-Site':'same-origin','X-Hapa-Pilot-Intent':'owner-read','Content-Type':'application/json'}

def call(path,data=None,owner=True):
    request=urllib.request.Request(base+path,data=b'' if data is None else json.dumps(data).encode(),
                                   headers=headers if owner else {},method='POST')
    try:
        with client.open(request,timeout=15) as response:return response.status,json.load(response),dict(response.headers)
    except urllib.error.HTTPError as e:return e.code,json.load(e),dict(e.headers)

code,_,_=call('/v1/pilots/read',{'op':'status'},False)
assert code==403
code,data,_=call('/v1/pilots/read',{'op':'status'})
assert code==401 and data['pre_dispatch']
code,data,response=call('/v1/pilots/session')
assert code==200 and data=={'ok':True} and 'HttpOnly' in response['Set-Cookie']
code,data,response=call('/v1/pilots/read',{'op':'status'})
assert code==200 and data['profile']['kind']=='pilot' and response['Cache-Control']=='no-store'
counts=data['counts']
code,data,_=call('/v1/pilots/read',{'op':'search','query':'','limit':1})
assert code==200 and len(data['items'])==1
source=data['items'][0]
code,data,_=call('/v1/pilots/read',{'op':'item','source_id':source['source_id'],'revision_id':source['revision_id']})
assert code==200 and data['item']['id']==source['revision_id']
assert isinstance(data['item']['text'],str)
code,_,_=call('/v1/pilots/read',{'op':'status','agent_id':'untrusted'})
assert code==400
print(json.dumps({'ok':True,'private_owner_reads':True,'unauthenticated_denied':True,
                  'caller_identity_injection_denied':True,'exact_revision_resolved':True,'counts':counts}))
