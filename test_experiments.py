"""Isolated HTTP/SQLite integration test. Docker actions are simulated."""
import os,sys,json,types,tempfile,threading,time,http.server
from pathlib import Path
from events.server import server
from experiments import controller as e
lab=types.ModuleType('lab_fixture')
lab.__file__=str(Path('lab').resolve())
exec(compile(Path('lab').read_text(),'lab','exec'),vars(lab))
class Probe(http.server.BaseHTTPRequestHandler):
    down=False
    def log_message(self,*a):pass
    def do_GET(self):
        assert self.path=='/prod-api/lab/trace'
        self.send_response(503 if self.down else 200)
        self.send_header('X-Request-ID','1'*32)
        self.send_header('X-Trace-ID','2'*32)
        self.end_headers()
        self.wfile.write(b'{"code":200}')
def serve(s):
    threading.Thread(target=s.serve_forever,daemon=True).start()
def simulate(*args,**kwargs):
    if 'stop' in args:
        Probe.down=True
        e.request('/alerts',{'alerts':[{'labels':{'alertname':'FixtureDown'},'status':'firing'}]})
    if 'start' in args:
        Probe.down=False
        e.request('/alerts',{'alerts':[{'labels':{'alertname':'FixtureDown'},'status':'resolved'}]})
    return '{"code":200}'
with tempfile.TemporaryDirectory() as td:
    e.ROOT=Path(td)/'runs'
    rec=server(('127.0.0.1',0),str(Path(td)/'test.db'))
    e.RECORDER_PORT=rec.server_port
    probe=http.server.HTTPServer(('127.0.0.1',0),Probe)
    serve(rec);serve(probe)
    lab.env={'WEBVIP':str(probe.server_port)}
    lab.run=simulate;lab.init=lambda:None;lab.checkha=lambda:True
    try:
        for case in ['baseline','app']:
            e.main(lab,['run',case,'--before','5','--after','5','--hold','5','--rps','3'])
            folder=sorted(e.ROOT.glob('EXP-*'))[-1]
            r=e.report(folder)
            assert r['status']=='completed' and r['recorder_errors']==0
            assert r['total']['requests']>=15
            if case=='app':
                assert r['targets']==['app1'] and r['by_phase']['fault']['errors']>0
                assert r['alert_notifications']==2 and r['stop_to_verified_ms']>=5000
                assert r['by_phase']['observation']['success_pct']==100
            else:assert r['total']['errors']==0
            assert (folder/'phases.csv').stat().st_size>0
        try:e.main(lab,['run','mysql'])
        except RuntimeError as x:assert '--allow-promotion' in str(x)
        else:raise AssertionError('missing guard')
        print('PASS experiment HTTP + SQLite + simulated app recovery')
    finally:
        for s in (probe,rec):s.shutdown();s.server_close()
