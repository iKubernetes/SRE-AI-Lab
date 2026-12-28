"""Test the live path with isolated HTTP fixtures and a test-only model."""
import threading,json,tempfile,contextlib
from pathlib import Path
from http.server import HTTPServer
from test_datasets import Fixture
from model import live,engine
from datasets import sources
from experiments import controller

class Local(Fixture):
    def do_GET(self):
        if self.path.startswith('/events?') or self.path=='/prod-api/lab/trace':
            self.send_response(200)
            self.send_header('X-Trace-ID','a'*32)
            self.end_headers()
            self.wfile.write(b'[]' if self.path.startswith('/events') else b'{"code":200}')
        else:super().do_GET()

if __name__=='__main__':
    with HTTPServer(('127.0.0.1',0),Local) as server:
        threading.Thread(target=server.serve_forever,daemon=True).start()
        for k in sources.PORTS:sources.PORTS[k]=server.server_port
        controller.RECORDER_PORT=server.server_port
        m={'synthetic':False,'window_seconds':5,'scale':{'error_ratio':{'mean':.5,'median':0,'std':.5}},'threshold':.65,'classes':['normal','app'],'weights':[[0,-1],[0,1]]}
        result=live.observe(m,server.server_port)
        assert result['features']['requests']>=5 and result['prediction']['candidate']=='normal'
        server.shutdown()
        print('PASS local HTTP fixture window and live inference')
