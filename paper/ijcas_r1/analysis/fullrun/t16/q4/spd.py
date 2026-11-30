import glob, sqlite3, re, math, collections, sys
from rclpy.serialization import deserialize_message
from rosidl_runtime_py.utilities import get_message
mx=collections.defaultdict(float)
for td in sorted(glob.glob(sys.argv[1].rstrip('/')+'/*/')):
    dbs=glob.glob(td+'*.db3')
    if not dbs: continue
    con=sqlite3.connect(dbs[0]); tp={r[1]:(r[0],r[2]) for r in con.execute('select id,name,type from topics')}
    n='/cmd/trajectory_setpoint_safe'
    if n not in tp: print('no topic', td); continue
    i,t=tp[n]; M=get_message(t); v=0.
    for (b,) in con.execute('select data from messages where topic_id=?',(i,)):
        m=deserialize_message(b,M); l=m.twist.linear; v=max(v,math.sqrt(l.x**2+l.y**2+l.z**2))
    name=td.rstrip('/').split('/')[-1]; p=re.search(r'__p-([a-z0-9.]+)',name); cfg=p.group(1) if p else 'nominal'
    mx[('U' if '__none__none__' in name else 'S',cfg)]=max(mx[('U' if '__none__none__' in name else 'S',cfg)],v)
for k in sorted(mx): print(k,'%.3f'%mx[k])
