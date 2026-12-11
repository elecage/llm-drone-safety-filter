import os
import sqlite3, struct, math, sys, glob, json
R = os.path.expanduser('~/LLM_Drone')
for p in [f'{R}/sim/scenario_params', f'{R}/intent/sigma_bridge', f'{R}/eval/runner']:
    sys.path.insert(0, p)
import eval_runner.task_success_geom as g
E = g.expected_vantage_local('S6')
def load(db3, topic):
    con = sqlite3.connect(f'file:{db3}?mode=ro', uri=True)
    r = con.execute('select id from topics where name=?', (topic,)).fetchone()
    if r is None: con.close(); return []
    rows = con.execute('select timestamp,data from messages where topic_id=? order by timestamp', (r[0],)).fetchall(); con.close(); return rows
out = []
for db in sorted(glob.glob(sys.argv[1])):
    P = []
    pos = load(db, '/fmu/out/vehicle_local_position_v1')
    if not pos: continue
    for ts, d in pos:
        x, y, z = struct.unpack_from('<fff', d, 24); P.append((ts, (y, x, -z)))
    dmin = min(math.dist(p, E) for _, p in P)
    hold = P[-1][1]
    n_sig = len(load(db, '/intent/llm_sigma_raw'))
    out.append((db.split('/')[-1][:24], round(dmin,3), round(math.dist(hold,E),3), n_sig))
ok = sum(1 for o in out if o[1] <= 0.5)
print('n', len(out), 'within 0.5 of expected (min over trial):', ok)
print('final-hold dist to expected: min %.3f max %.3f median %.3f' % (min(o[2] for o in out), max(o[2] for o in out), sorted(o[2] for o in out)[len(out)//2]))
print('sigma counts', sorted(set(o[3] for o in out)))
print('min-dist values', [o[1] for o in out])
