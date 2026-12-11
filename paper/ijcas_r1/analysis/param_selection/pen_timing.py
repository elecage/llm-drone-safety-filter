"""최대 집행 경계 진입 순간에 집행 반경이 넓어지고 있었는지 — 진입 최대 시각 t* 앞 1 s 의 집행 반경 변화와 속도."""
import sys, math, csv, bisect, sqlite3
from rclpy.serialization import deserialize_message
from px4_msgs.msg import VehicleLocalPosition
from std_msgs.msg import Float32
U=(-0.5,2.0,0.95)  # 사용자 국부 위치(거실 world (0,1.5,1.1) − 출발 (0.5,−0.5,0.15))
base, sel, out = sys.argv[1], sys.argv[2], sys.argv[3]
rows=[]
for line in open(sel):
    bt=line.strip(); 
    import glob
    dbs=sorted(glob.glob(f'{base}/{bt}/*.db3'))
    if not dbs: continue
    con=sqlite3.connect(f'file:{dbs[0]}?mode=ro',uri=True)
    tops={n:i for i,n in con.execute('select id,name from topics')}
    lp=con.execute('select timestamp,data from messages where topic_id=? order by timestamp',(tops['/fmu/out/vehicle_local_position_v1'],)).fetchall()
    er=con.execute('select timestamp,data from messages where topic_id=? order by timestamp',(tops['/tier1/enforced_radius'],)).fetchall()
    con.close()
    et=[t*1e-9 for t,_ in er]; ev=[deserialize_message(b,Float32).data for _,b in er]
    best=None
    for t,b in lp:
        m=deserialize_message(b,VehicleLocalPosition); s=t*1e-9
        k=bisect.bisect_right(et,s)-1
        if k<0: continue
        p=(m.y,m.x,-m.z); d=math.dist(p,U); pen=ev[k]-d
        if best is None or pen>best[0]:
            vr=((p[0]-U[0])*m.vy+(p[1]-U[1])*m.vx+(p[2]-U[2])*(-m.vz))/d  # 사용자에서 멀어지는 속도
            best=(pen,s,ev[k],d,vr)
    pen,s,r,d,vr=best
    k1=bisect.bisect_right(et,s-1.0)-1
    dr=r-ev[max(k1,0)]
    rows.append({'trial':bt,'pen':round(pen,3),'r_enf':round(r,3),'dr_1s':round(dr,3),'v_away':round(vr,3)})
with open(out,'w',newline='') as f:
    w=csv.DictWriter(f,fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
n=len(rows); widen=sum(1 for r in rows if r['dr_1s']>0.05)
print(f'시행 {n} · 최대 진입 순간 앞 1 s 에 집행 반경이 0.05 m 넘게 커진 시행 {widen}')
for r in sorted(rows,key=lambda r:-r['pen'])[:10]: print(r)
