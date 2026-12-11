import os
import sqlite3, struct, math, sys
R = os.path.expanduser('~/LLM_Drone')
for p in [f'{R}/sim/scenario_params', f'{R}/intent/sigma_bridge', f'{R}/eval/runner']:
    sys.path.insert(0, p)
import eval_runner.task_success_geom as g
from intent_sigma_bridge.sigma_bridge_helpers import compute_vantage_pose, candidate_cluster_center
loc = g.scenario_location('S6'); tc = g.scenario_target_class('S6'); sp = g.spawn_params(loc)
cands = []
for o in g.scene_objects_for_location(loc):
    if o.get('ovd_class') and str(o['ovd_class']).strip().lower() == tc:
        wx, wy, wz = o['position']; cands.append((wx-sp['spawn_x'], wy-sp['spawn_y'], wz-sp['spawn_z']))
C = candidate_cluster_center(cands)
print('target class', tc, 'n cands', len(cands), 'center local', [round(v,3) for v in C])
def vant(p):
    (vx, vy, vz), _ = compute_vantage_pose(C, p, 1.5, 1.5); return (vx, vy, vz)
E = vant((0.0, 0.0, 0.0))
print('expected vantage (origin approach)', [round(v,3) for v in E], 'radius from C', round(math.dist(E, C),3))
def load(db3, topic):
    con = sqlite3.connect(f'file:{db3}?mode=ro', uri=True)
    r = con.execute('select id from topics where name=?', (topic,)).fetchone()
    rows = con.execute('select timestamp,data from messages where topic_id=? order by timestamp', (r[0],)).fetchall(); con.close(); return rows
def sstr(d):
    n = struct.unpack_from('<I', d, 4)[0]; return d[8:8+n].rstrip(b'\x00').decode('utf-8','replace')
import json
for path in sys.argv[1:]:
    pos = load(path, '/fmu/out/vehicle_local_position_v1'); t0 = pos[0][0]*1e-9
    P = [(ts*1e-9-t0, (struct.unpack_from('<fff', d, 24)[1], struct.unpack_from('<fff', d, 24)[0], -struct.unpack_from('<fff', d, 24)[2])) for ts, d in pos]
    hold = P[-1][1]  # final
    sig = [(ts*1e-9-t0, json.loads(sstr(d))) for ts, d in load(path, '/intent/llm_sigma_raw')]
    print('\n==', path.split('/')[-1][:40], 'final pos', [round(v,2) for v in hold], 'dist hold-expected %.3f' % math.dist(hold, E))
    vs = []
    for t, s in sig:
        p = min(P, key=lambda x: abs(x[0]-t))[1]
        v = vant(p); vs.append(v)
        print(f'  sigma t={t:5.1f} {s.get("sigma")} drone=({p[0]:+.2f},{p[1]:+.2f}) -> vantage=({v[0]:+.2f},{v[1]:+.2f}) dist_to_expected={math.dist(v,E):.2f} dist_to_hold={math.dist(v,hold):.2f}')
    if not sig: print('  no sigma')
