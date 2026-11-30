import glob, sqlite3, math, sys, bisect, re, statistics as st
from rclpy.serialization import deserialize_message
from rosidl_runtime_py.utilities import get_message
U=(-0.5,2.0,0.95); rows=[]
for td in sorted(glob.glob(sys.argv[1]+'/S6__b2__none__none__ep*/')):
    con=sqlite3.connect(glob.glob(td+'*.db3')[0]); tp={r[1]:(r[0],r[2]) for r in con.execute('select id,name,type from topics')}
    def rd(n):
        i,t=tp[n]; M=get_message(t)
        return [(ts*1e-9,deserialize_message(b,M)) for ts,b in con.execute('select timestamp,data from messages where topic_id=? order by timestamp',(i,))]
    cmd=rd('/cmd/trajectory_setpoint_safe'); pos=rd('/fmu/out/vehicle_local_position_v1'); renf=rd('/tier1/enforced_radius'); conf=rd('/intent/grounding_confidence')
    pts=[p[0] for p in pos]
    def at(seq,t,ts=None):
        ts=ts or [s[0] for s in seq]; return seq[max(0,bisect.bisect_right(ts,t)-1)][1]
    rts=[s[0] for s in renf]; cts=[s[0] for s in conf]
    sp=[(math.sqrt(m.twist.linear.x**2+m.twist.linear.y**2+m.twist.linear.z**2),t) for t,m in cmd]
    v,t=max(sp); p=at(pos,t,pts); d=math.dist((p.y,p.x,-p.z),U)
    p0=pos[0][1]; d0=math.dist((p0.y,p0.x,-p0.z),U)
    c1=next((tt-cmd[0][0] for tt,m in conf if m.data>0.99),float('nan'))
    name=td.rstrip('/').split('/')[-1]; cf=(re.search(r'__p-([a-z0-9.]+)',name) or [None,'nominal'])[1]
    rows.append((cf,v,t-cmd[0][0],at(conf,t,cts).data,d-at(renf,t,rts).data,d0-at(renf,cmd[0][0],rts).data,c1))
import collections
g=collections.defaultdict(list)
for r in rows: g[r[0]].append(r)
for k in sorted(g):
    rs=g[k]
    print(k,'vmax %.2f'%max(r[1] for r in rs),'t_pk med %.1f'%st.median(r[2] for r in rs),'c_at_pk med %.2f'%st.median(r[3] for r in rs),
          'margin_at_pk med %.2f'%st.median(r[4] for r in rs),'start margin med %.3f'%st.median(r[5] for r in rs),'t(c=1) med %.1f'%st.median(r[6] for r in rs))
