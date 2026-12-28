"""Offline regression checks. No Docker calls or changes to the lab data."""
import types,tempfile
from pathlib import Path
lab=types.ModuleType('lab')
lab.__file__=str(Path('lab').resolve())
exec(compile(Path('lab').read_text(),'lab','exec'),vars(lab))
def require_error(fn):
 try:fn()
 except RuntimeError:return
 raise AssertionError('expected rejection')
with tempfile.TemporaryDirectory() as t:
 lab.state=Path(t)
 lab.sql=lambda h,q:'0' if h=='mysql2' else '1'
 assert lab.writer()=='mysql2'
 lab.sql=lambda h,q:'0'
 require_error(lab.writer)
 lab.sql=lambda h,q:'1'
 require_error(lab.writer)
 lab.redis=lambda h,*a:'redis2\n6379'
 assert lab.elected()=='redis2'
 lab.redis=lambda h,*a:'redis'+h[-1]+'\n6379'
 require_error(lab.elected)
 lab.peers=['a','b','c']
 lab.api=lambda i,p:'b'
 assert lab.leader()==1
 lab.api=lambda i,p:lab.peers[i]
 require_error(lab.leader)
 for mode,count in [('primary',1),('safe',2),('notice',3),('demo',3)]:
  lines=[]
  lab.admin=lines.append
  lab.route(mode)
  assert lines[0].count('INSERT INTO')==count
  assert lines[-1]=='SAVE MYSQL QUERY RULES TO DISK;'
 lab.writer=lambda:'mysql2'
 lab.admin=lambda q:'20\tmysql3\n10\tmysql2\n20\tmysql1'
 lab.sql=lambda h,q,*a:'102' if q.startswith('BEGIN') else ('0' if 'COUNT' in q else '103\n102')
 lab.checkproxy()
 lab.sql=lambda *a:'102\n103'
 require_error(lab.checkproxy)
print('offline routing and role checks OK')
lab.env={'DB_NET':'172.29.206','WEB_NET':'172.29.207'}
for kind,prefix in [('web','web'),('db','px')]:
 for owners in ([],[1],[2],[1,2]):
  def addr(project,*args):
   return lab.env[kind.upper()+'_NET']+'.250/32' if int(args[2][-1]) in owners else ''
  lab.dc=addr
  if len(owners)==1:assert lab.owner(kind)==prefix+str(owners[0])
  else:require_error(lambda:lab.owner(kind))
assert lab.both(lambda:lab.proxy)==[('px1','px1'),('px2','px2')]
assert lab.proxy=='px1'
print('dual proxy and VIP checks OK')
