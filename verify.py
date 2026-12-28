import sys,json,urllib.request as http,urllib.parse as parse,time
def get(port,path):
    with http.urlopen('http://127.0.0.1:'+port+path,timeout=10) as r:
        return r.headers,r.read()
def check(ok,info):
    if not ok: raise SystemExit('FAIL '+str(info))
    print('OK',info)
for i,p in enumerate(sys.argv[1:],1):
    check(b'<html' in get(p,'/')[1].lower(),'Vue '+p)
    nodes=set()
    for _ in range(8):
        h,b=get(p,'/prod-api/captchaImage')
        if json.loads(b)['code']!=200 or h.get('X-Web')!='web'+str(i): raise SystemExit('API error')
        nodes.add(h['X-Backend'].split(', ')[-1])
    check(len(nodes)==1,(p,nodes))
