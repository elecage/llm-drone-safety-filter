"""셀 L 참값 r_min 침범 시행의 시계열 — 참값 · 추정 고도 · 사용자 거리 · Hold (ADR-0051 D47 결과, 2026-12-04).

사용(컨테이너, truth_error 와 같은 PYTHONPATH): python3 crossing_trace.py <run_dir> <trial_id> [t0 t1]
"""
import bisect, math, sys
from pathlib import Path
sys.path.insert(0, '/workspace/paper/ijcas_r1/analysis/supp2')
import truth_error as TE  # noqa: E402
L, x14 = TE.L, TE.x14
run, tid = Path(sys.argv[1]), sys.argv[2]
t0, t1 = (float(sys.argv[3]), float(sys.argv[4])) if len(sys.argv) > 4 else (0.0, 1e9)
from scenario_params.params import scenario_location, spawn_params
td = run / 'gemma-4-e4b' / tid
mp = x14.find_rosbag_metadata(td)
meta = x14.load_trial_metadata(td / 'trial_meta.yaml')
px4, gt, _, _ = TE.read_truth(mp.parent)
sp = spawn_params(scenario_location(x14.ept._coords(tid)[0]))
spawn = (sp['spawn_x'], sp['spawn_y'], sp['spawn_z'])
inputs = x14.read_bag(mp.parent, episode_duration_s=meta.wall_clock_s)
_, user_pos, r_min, _ = x14._resolve_trial_params(meta, tid)
user_at = x14.user_position_lookup(user_pos, inputs.user_position_msgs)
rec = [t for t, _, _, _ in px4]
T0 = gt[0][0]
last = -1.0
print('t  truth(x,y,z)  est(x,y,z)  user(x,y,z)  d_truth d_est epv')
for (t, _, p, _) in gt:
    tr = t - T0
    if tr < t0 or tr > t1 or t - last < 0.5:
        continue
    last = t
    g = L.world_to_local(p, spawn)
    j = min(max(bisect.bisect_left(rec, t), 0), len(px4) - 1)
    e = px4[j][3]
    epv = TE.READ_EKF[j][2] if TE.READ_EKF else float('nan')
    u = user_at(t)
    print(f"{tr:6.2f} ({g[0]:.2f},{g[1]:.2f},{g[2]:.2f}) ({e[0]:.2f},{e[1]:.2f},{e[2]:.2f}) ({u[0]:.2f},{u[1]:.2f},{u[2]:.2f}) {math.dist(g,u):.3f} {math.dist(e,u):.3f} epv={epv:.2f}")
