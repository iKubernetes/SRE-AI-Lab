import json,time,threading
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
from .engine import predict,FIELDS

def server(where,folder):
    folder=Path(folder)
    m=json.loads((folder/'model.json').read_text())
    info=json.loads((folder/'evaluation.json').read_text())
    case=json.loads((folder/'sample.json').read_text())
    page=Path(__file__).with_name('index.html').read_bytes()
    counts={'ok':0,'rejected':0,'unknown':0};lock=threading.Lock()
    class Handler(BaseHTTPRequestHandler):
        def setup(self):
            super().setup();self.connection.settimeout(8)
        def send(self,obj,status=200,mime='application/json'):
            data=obj if isinstance(obj,bytes) else json.dumps(obj,ensure_ascii=False,allow_nan=False).encode()
            self.send_response(status);self.send_header('Content-Type',mime+'; charset=utf-8')
            self.send_header('Content-Length',str(len(data)));self.send_header('Cache-Control','no-store')
            self.end_headers();self.wfile.write(data)
        def do_GET(self):
            if self.path=='/':return self.send(page,mime='text/html')
            if self.path=='/health':return self.send({'ready':True})
            if self.path=='/model':return self.send(dict(classes=m['classes'],window_seconds=m['window_seconds'],features=FIELDS,synthetic=m['synthetic'],threshold=m['threshold'],evaluation=info,sample=case))
            if self.path=='/metrics':
                with lock:text=''.join('sre_model_requests_total{result="%s"} %s\n'%pair for pair in counts.items())
                return self.send(text.encode(),mime='text/plain')
            self.send({},404)
        def do_POST(self):
            if self.path!='/predict':return self.send({},404)
            try:
                n=int(self.headers.get('Content-Length','0'))
                if not 0<n<=32768 or self.headers.get_content_type()!='application/json':raise ValueError('请使用 JSON')
                x=json.loads(self.rfile.read(n))
                if not isinstance(x,dict) or set(x)!={'features','window_seconds'} or x['window_seconds']!=m['window_seconds']:raise ValueError('输入字段或时间窗不匹配')
                result=predict(m,x['features'])
            except (ValueError,TypeError,OverflowError,RecursionError) as e:
                with lock:counts['rejected']+=1
                return self.send({'error':str(e)},400)
            with lock:counts['unknown' if result['candidate']=='unknown' else 'ok']+=1
            self.send(result)
    return ThreadingHTTPServer(where,Handler)
if __name__=='__main__':server(('0.0.0.0',8090),'/artifact').serve_forever()
