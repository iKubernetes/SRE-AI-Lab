"""End-to-end local training and actual HTTP inference. No Docker required."""
import json,tempfile,threading,urllib.request,urllib.error
from pathlib import Path
from model import cli,engine,service
from datasets.demo import generate
from datasets.pipeline import save,load,read

def reject(fn):
    try:fn()
    except ValueError:return
    raise AssertionError('expected rejection')
def main():
    with tempfile.TemporaryDirectory() as t:
        root=Path(t);demo=root/'demo';src=Path('examples/demo-export.zip')
        cli.fit(src,demo,.65)
        m=load(demo/'model.json')
        assert m['classes']==['app','normal'] and m['synthetic']
        from model.live import observe
        reject(lambda:observe(m,8080))
        parts,_,_=engine.dataset(src)
        assert engine.evaluate(m,parts['test'])==load(demo/'evaluation.json')['metrics']['test']
        assert m==engine.train(src)[0]
        generate(root/'windows');cli.diagnosis(m,root/'windows',root/'report')
        assert len(read(root/'report/diagnoses.jsonl'))==36
        reject(lambda:cli.diagnosis(dict(m,synthetic=False),root/'windows',root/'wrong'))
        with service.server(('127.0.0.1',0),demo) as s:
            threading.Thread(target=s.serve_forever,daemon=True).start()
            url='http://127.0.0.1:'+str(s.server_port)
            def call(body):
                req=urllib.request.Request(url+'/predict',json.dumps(body).encode(),{'Content-Type':'application/json'})
                return json.load(urllib.request.urlopen(req,timeout=3))
            try:
                assert json.load(urllib.request.urlopen(url+'/health'))['ready']
                sample=load(demo/'sample.json')
                for r in parts['test']:
                    out=call(dict(sample,features=r['features']))
                    assert out['candidate']==r['label']
                    assert abs(sum(out['scores'].values())-1)<1e-4
                sparse=dict.fromkeys(engine.FIELDS);sparse.update(requests=1,error_ratio=0)
                assert call(dict(sample,features=sparse))['candidate']=='unknown'
                for bad in (dict(sample,window_seconds=1),dict(sample,features={'label':'web'}),dict(sample,features=dict(sparse,p95_ms=float('nan')))):
                    try:call(bad)
                    except urllib.error.HTTPError as e:assert e.code==400
                    else:raise AssertionError('invalid input accepted')
                assert 'result="rejected"} 3' in urllib.request.urlopen(url+'/metrics').read().decode()
            finally:s.shutdown()
    print('PASS model, eval, reproducibility, HTTP, invalid inputs, abstention and diagnosis')
if __name__=='__main__':main()
