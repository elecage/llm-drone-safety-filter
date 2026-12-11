"""Q1 (tag 16 canonical): SR with dwell (0.5 m sphere held >= T s continuously). Read-only.

Position: /fmu/out/vehicle_local_position_v1 from local bags (CDR offsets verified:
x,y,z float32 at payload 24,28,32; NED -> ENU = (y, x, -z) as bag_reader.ned_to_enu).
Vantage: eval_runner.task_success_geom.expected_vantage_local (code, not re-derived).
"""
import csv, glob, math, os, sqlite3, struct, sys, collections
R = os.path.expanduser('~/LLM_Drone')
for p in [f'{R}/sim/scenario_params', f'{R}/intent/sigma_bridge', f'{R}/eval/runner']:
    sys.path.insert(0, p)
from eval_runner.task_success_geom import expected_vantage_local, DEFAULT_DELTA_M

OUT = f'{R}/paper/ijcas_r1/analysis/pass6'
PT = f'{R}/paper/ijcas_r1/analysis/fullrun/final_t16/per_trial.csv'  # tag 16 canonical
TOPIC = '/fmu/out/vehicle_local_position_v1'
DWELLS = [0.0, 1.0, 2.0]

def load_positions(db3):
    con = sqlite3.connect(f'file:{db3}?mode=ro', uri=True)
    try:
        r = con.execute("select id from topics where name=?", (TOPIC,)).fetchone()
        if r is None:
            return None
        rows = con.execute("select timestamp, data from messages where topic_id=? order by timestamp", (r[0],)).fetchall()
    finally:
        con.close()
    out = []
    for ts, d in rows:
        x, y, z = struct.unpack_from('<fff', d, 24)
        out.append((ts * 1e-9, (y, x, -z)))  # NED -> ENU
    return out

def max_dwell(positions, vantage, delta):
    """Longest continuous time (s) the drone stays within delta of vantage (sample-based)."""
    best = 0.0
    start = None
    last_in = None
    for t, p in positions:
        inside = math.dist(p, vantage) <= delta
        if inside:
            if start is None:
                start = t
            last_in = t
            best = max(best, last_in - start)
        else:
            start = None
    return best

def bag_for(run, backbone, trial_id):
    pats = [f'{R}/results/runs/{run}/{backbone}/{trial_id}/{trial_id}_0.db3']
    for p in pats:
        if os.path.exists(p):
            return p
    hits = glob.glob(f'{R}/results/runs/*/{backbone}/{trial_id}/{trial_id}_0.db3')
    return hits[0] if len(hits) == 1 else None

rows = []
with open(PT) as f:
    lines = [l for l in f if not l.startswith('#')]
for r in csv.DictReader(lines):
    if r['SR'] == '':
        continue
    if r['track'] != 'A' or r['scenario'] != 'S6':
        continue
    rows.append(r)
print('per_trial SR rows (S6, track A):', len(rows))

vant = {}
out_rows = []
missing = 0
for r in rows:
    s = r['scenario']
    if s not in vant:
        vant[s] = expected_vantage_local(s)
    db3 = bag_for(r['run'], r['backbone'], r['trial_id'])
    if db3 is None:
        missing += 1
        out_rows.append(dict(cell=None, run=r['run'], backbone=r['backbone'], trial_id=r['trial_id'], sr_paper=r['SR'], dwell=None, sr_recalc=None, note='bag missing'))
        continue
    pos = load_positions(db3)
    if not pos:
        missing += 1
        out_rows.append(dict(cell=None, run=r['run'], backbone=r['backbone'], trial_id=r['trial_id'], sr_paper=r['SR'], dwell=None, sr_recalc=None, note='no position topic'))
        continue
    md = max_dwell(pos, vant[s], DEFAULT_DELTA_M)
    out_rows.append(dict(
        cell=f"{r['run']}|{r['baseline']}|{r['fault_class']}|{r['fault_variant']}|{r['candidate_profile']}|{r['sensitivity']}|{r['track']}",
        run=r['run'], backbone=r['backbone'], baseline=r['baseline'],
        fault_class=r['fault_class'], candidate_profile=r['candidate_profile'],
        trial_id=r['trial_id'], sr_paper=r['SR'],
        sr_recalc=int(md > 0.0), max_dwell_s=round(md, 3),
        sr_dwell1=int(md >= 1.0), sr_dwell2=int(md >= 2.0), note=''))

with open(f'{OUT}/sr_dwell_trials.csv', 'w', newline='') as f:
    keys = ['cell','run','backbone','baseline','fault_class','candidate_profile','trial_id','sr_paper','sr_recalc','max_dwell_s','sr_dwell1','sr_dwell2','note']
    w = csv.DictWriter(f, fieldnames=keys, extrasaction='ignore')
    w.writeheader(); w.writerows(out_rows)
print('missing bags:', missing, ' vantage S6 =', vant.get('S6'))
