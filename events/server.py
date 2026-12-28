"""Append-only lab event receiver. No Docker, shell or remote execution."""
import json, sqlite3, time, contextlib
from urllib.parse import urlsplit,parse_qs
from http.server import BaseHTTPRequestHandler,HTTPServer

def server(address,path):
    @contextlib.contextmanager
    def db():
        with contextlib.closing(sqlite3.connect(path,timeout=3)) as con:
            with con: yield con
    with db() as c:
        c.executescript("""PRAGMA journal_mode=WAL;
        CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY, received INTEGER, kind TEXT, body TEXT);
        CREATE INDEX IF NOT EXISTS event_time ON events(received);""")
    class Handler(BaseHTTPRequestHandler):
        def setup(self):
            super().setup()
            self.connection.settimeout(4)
        def respond(self,value,code=200,text=False):
            data=(value if text else json.dumps(value,ensure_ascii=False)).encode()
            self.send_response(code)
            self.send_header('Content-Type','text/plain; version=0.0.4' if text else 'application/json')
            self.send_header('Content-Length',str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        def do_POST(self):
            try:
                size=int(self.headers.get('Content-Length',0))
                if not 0<size<=1048576:raise ValueError()
                obj=json.loads(self.rfile.read(size))
                if not isinstance(obj,dict):raise ValueError()
                entries=[]
                if self.path=='/alerts':
                    for a in obj['alerts']:
                        status=a['status']
                        if status not in ('firing','resolved'):raise ValueError()
                        item={k:a.get(k) for k in ['fingerprint','startsAt','endsAt','status']}
                        item['labels']={k:v for k,v in a['labels'].items() if k in ('alertname','instance','job','severity','service_instance')}
                        entries.append((status,item))
                elif self.path=='/events':
                    if not all(isinstance(obj.get(k),str) for k in ('experiment_id','event','scenario')):raise ValueError()
                    entries.append(('experiment',obj))
                else:return self.respond({},404)
                if not entries:raise ValueError()
                with db() as c:
                    c.executemany('INSERT INTO events(received,kind,body) VALUES(?,?,?)',[(time.time_ns()//1000000,k,json.dumps(v)) for k,v in entries])
                for kind,body in entries:
                    print(json.dumps({'kind':kind,**body},ensure_ascii=False),flush=True)
                self.respond({'accepted':len(entries)})
            except (KeyError,ValueError,TypeError,AttributeError):self.respond({},400)
        def do_GET(self):
            u=urlsplit(self.path)
            with db() as c:
                if u.path=='/health':
                    c.execute('SELECT 1')
                    return self.respond({'ok':True})
                if u.path=='/metrics':
                    counts=dict(c.execute('SELECT kind,count(*) FROM events GROUP BY kind'))
                    return self.respond(''.join('sre_lab_events_total{kind="%s"} %d\n'%(k,counts.get(k,0)) for k in ['experiment','firing','resolved']),text=True)
                if u.path!='/events':return self.respond({},404)
                args=parse_qs(u.query)
                try:
                    start,end,after=[int(args.get(k,[v])[0]) for k,v in [('from',0),('to',2**62),('after',0)]]
                    rows=c.execute('SELECT * FROM events WHERE received BETWEEN ? AND ? AND id>? ORDER BY id LIMIT 500',(start,end,after))
                    self.respond([dict(id=i,received_ms=t,kind=k,body=json.loads(b)) for i,t,k,b in rows])
                except (ValueError,OverflowError):self.respond({},400)
    return HTTPServer(address,Handler)
if __name__=='__main__':server(('0.0.0.0',9188),'/data/events.db').serve_forever()
