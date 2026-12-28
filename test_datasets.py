"""Self-contained integration tests. Uses a temporary loopback API fixture."""
import json,tempfile,threading,zipfile
from pathlib import Path
from http.server import HTTPServer,BaseHTTPRequestHandler
from datasets import pipeline as p,sources,demo

def reject(fn):
    try:fn()
    except ValueError:return
    raise AssertionError('invalid input accepted')

class Fixture(BaseHTTPRequestHandler):
    def log_message(self,*args):pass
    def do_GET(self):
        if self.path.startswith('/api/v1/'):
            data={'status':'success','data':{'result':[{'values':[[100,'2'],[110,'NaN']]}]}}
        elif self.path.startswith('/loki/'):
            data={'status':'success','data':{'result':[{'stream':{'service':'app1'},'values':[['101000000000','ERROR secret=PRIVATE']]*2}]}}
        else:
            data={'batches':[{'resource':{'attributes':[{'key':'service.name','value':{'stringValue':'ruoyi-backend'}}]},'scopeSpans':[{'spans':[{'spanId':'abc','startTimeUnixNano':'101000000000','endTimeUnixNano':'101003000000','attributes':[{'key':'db.system','value':{'stringValue':'redis'}}]}]}]}]}
        self.send_response(200);self.end_headers();self.wfile.write(json.dumps(data).encode())

def main():
    with tempfile.TemporaryDirectory() as td:
        root=Path(td);src=root/'demo';demo.generate(src)
        m=p.load(src/'manifest.json');rows=p.read(src/'windows.jsonl')
        assert len(rows)==36 and m['synthetic']
        assert m['quality']['EXP-DEMO-01']['discarded']=={'invalid':1,'duplicate':1}
        assert [x['suggestion'] for x in rows[:6]]==['normal','unknown','app','app','unknown','normal']
        assert rows[3]['features']['alerts_firing']==1
        rev=root/'review.json';dest=root/'release'
        p.save(rev,dict(snapshot=m['snapshot'],decisions={}))
        reject(lambda:p.export(src,rev,dest))
        choices={r['id']:r['suggestion'] for r in rows}
        p.save(rev,dict(snapshot='not-this-snapshot',decisions=choices))
        reject(lambda:p.export(src,rev,dest))
        p.save(rev,dict(snapshot=m['snapshot'],decisions=choices))
        p.export(src,rev,dest)
        reject(lambda:p.export(src,rev,dest))
        index=p.read(dest/'index.jsonl');ids={x['id']:x['experiment_id'] for x in index};used=set()
        for split,n in [('train',16),('validation',4),('test',4)]:
            data=p.read(dest/(split+'.jsonl'))
            assert len(data)==n
            groups={ids[r['id']] for r in data}
            assert not used & groups
            used.update(groups)
            for row in data:
                assert not set(row['features']) & {'id','scenario','experiment_id','phase','trace_id','target','label','suggestion'}
                assert row['label'] in ('normal','app')
        with zipfile.ZipFile(dest.with_suffix('.zip')) as z:assert not z.testzip()
        s=HTTPServer(('127.0.0.1',0),Fixture)
        threading.Thread(target=s.serve_forever,daemon=True).start()
        old=sources.PORTS
        try:
            sources.PORTS={k:s.server_port for k in old}
            folder=root/'EXP-01';folder.mkdir()
            base=dict(start_ms=100000,end_ms=120000,experiment_id=folder.name,environment='sre08',status='completed',scenario='baseline')
            p.save(folder/'run.json',base)
            p.lines(folder/'events.jsonl',[])
            p.lines(folder/'requests.jsonl',[dict(experiment_id=folder.name,start_ms=t,end_ms=t+10,elapsed_ms=10,ok=True,trace_id='a'*32) for t in (101000,111000)])
            p.build(root/'live',[folder])
            a,b=p.read(root/'live/windows.jsonl')
            assert a['features']['app_up']==2 and a['features']['logs_errors']==1 and a['features']['redis_span_ms']==3
            assert b['features']['app_up'] is None
            assert all(b'PRIVATE' not in f.read_bytes() for f in (root/'live').rglob('*') if f.is_file())
            p.build(root/'offline',[folder],offline=True)
            assert p.read(root/'offline/windows.jsonl')[0]['features']['logs_count'] is None
            reject(lambda:p.build(root/'twice',[folder,folder],offline=True))
        finally:
            sources.PORTS=old;s.shutdown();s.server_close()
    print('PASS: cleaning, HTTP sources, redaction, review binding, splitting and ZIP')
if __name__=='__main__':main()
