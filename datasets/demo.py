"""Explicitly synthetic, deterministic teaching fixtures. No network or Docker."""
import tempfile
from pathlib import Path
from .pipeline import save,lines,build

def generate(dest):
    with tempfile.TemporaryDirectory() as tmp:
        folders=[]
        for i in range(6):
            t=1767225600000+120000*i
            eid=f'EXP-DEMO-{i+1:02d}'
            folder=Path(tmp)/eid;folder.mkdir();folders.append(folder)
            save(folder/'run.json',dict(start_ms=t,end_ms=t+60000,status='completed',environment='sre09',scenario='app',experiment_id=eid))
            ev=[(0,'started'),(15000,'stop_requested'),(16000,'stop_completed'),(41000,'start_requested'),(42000,'start_completed'),(48000,'stable')]
            lines(folder/'events.jsonl',[dict(at_ms=t+k,event=v,experiment_id=eid) for k,v in ev])
            req=[]
            for j in range(120):
                fail=32<=j<82 and (j+i)%7==0
                dur=(180 if fail else 42 if 32<=j<82 else 12)+(i+j)%11
                req.append(dict(experiment_id=eid,start_ms=t+j*500,end_ms=t+j*500+dur,elapsed_ms=dur,ok=not fail,request_id=f'{1000*i+j+1:032x}',trace_id=f'{10000*i+j+1:032x}'))
            lines(folder/'requests.jsonl',req+[req[0],dict(req[0],elapsed_ms=-1)])
            lines(folder/'alerts.jsonl',[dict(kind='firing',received_ms=t+36000,body={'fingerprint':'sample','startsAt':'demo'})]*2)
        def fixture(m,rr):
            t=m['start_ms']
            metrics=[dict(at_ms=t+j,metric='app_up',value=1 if 16000<=j<41000 else 2) for j in range(0,60000,5000)]
            logs=[dict(at_ms=r['end_ms'],service='web1',error=not r['ok']) for r in rr]
            spans=[dict(start_ms=r['start_ms'],end_ms=r['end_ms'],trace_id=r['trace_id'],component='java',duration_ms=r['elapsed_ms']-2,error=not r['ok']) for r in rr]
            return dict(metrics=metrics,logs=logs,spans=spans),dict(mode='synthetic',issues=[])
        build(dest,folders,fixture=fixture)
