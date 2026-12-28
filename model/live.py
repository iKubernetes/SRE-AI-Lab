"""Observe one new local read-only window. No control API is called."""
import time
from pathlib import Path
from experiments.controller import sample,millis,request
from datasets.pipeline import window_rows
from datasets.sources import collect
from .engine import require,predict

def observe(m,port):
    require(not m['synthetic'],'合成模型禁止参与在线诊断，请使用真实已复核数据训练')
    seconds=m['window_seconds']
    require(seconds in (5,10,15,30,60),'不支持的窗口长度')
    start=millis();end=start+seconds*1000
    deadline=time.monotonic()+seconds
    requests=[]
    while time.monotonic()<deadline:
        before=time.monotonic()
        r=sample(port)
        if start<=r['end_ms']<end:requests.append(r)
        time.sleep(max(0,min(.5-(time.monotonic()-before),deadline-time.monotonic())))
    require(requests,'本窗口没有完成的请求')
    # Allow the Collector and Alloy to flush, without including later observations.
    time.sleep(3)
    meta={'experiment_id':'live','environment':'sre10','scenario':'baseline','start_ms':start,'end_ms':end}
    extra,quality=collect(meta,requests,24,False)
    extra['incomplete_logs']='loki:limit' in quality['issues']
    notices=[];seen=set()
    try:
        cursor=0
        while True:
            rows=request('/events?from=%d&to=%d&after=%d'%(start,end-1,cursor))
            for row in rows:
                if row['kind'] not in ('firing','resolved'):continue
                b=row['body'];key=(b.get('fingerprint') or str(b.get('labels')),b.get('startsAt'),row['kind'])
                if key not in seen:
                    notices.append({'at_ms':row['received_ms'],'kind':row['kind']});seen.add(key)
            if len(rows)<500:break
            cursor=rows[-1]['id']
        extra['alerts_available']=True
    except (ValueError,KeyError,RuntimeError,OSError):
        extra['alerts_available']=False;quality['issues'].append('events:unavailable')
    row=next(window_rows(meta,requests,[],notices,extra,seconds*1000))
    return {k:row[k] for k in ['start_ms','end_ms','features','trace_ids']} | dict(quality=quality,prediction=predict(m,row['features']))
