"""셀 L(티어 0 고도 한계 GF_ACTION 2 를 켠 하한 검증) 시행별 Hold 구간의 참값 · 추정 사용자 거리 (ADR-0051 D47 결과, 2026-12-04).

tier0/tier0_band.py 는 사용자를 정지 위치로 두고 추정 위치만 본다. 셀 L 의 접근 A10 은 사용자가 움직이므로, 여기서는
truth_error 의 사용자 위치 경로(user_at)와 참값 위치를 함께 써서 시행마다 낸다:
  hold_start · hold_s, 전체 참값 최근접, Hold 중 참값 · 추정 최근접, Hold 중 사용자 이동량, Hold 시작 시 추정 거리,
  참값 최근접 순간의 수직 추정 오차(참값 z − 추정 z), 그 순간 Hold 여부.
사용(컨테이너, truth_error 와 같은 PYTHONPATH): python3 hold_truth.py <run_dir> > hold_truth.csv
"""
import bisect, csv, glob, math, sqlite3, sys
from pathlib import Path
sys.path.insert(0, '/workspace/paper/ijcas_r1/analysis/supp2')
import truth_error as TE  # noqa: E402
from rclpy.serialization import deserialize_message
from px4_msgs.msg import VehicleStatus
from scenario_params.params import scenario_location, spawn_params
L, x14 = TE.L, TE.x14
run = Path(sys.argv[1])
w = csv.writer(sys.stdout)
w.writerow(['trial_id', 'level', 'baseline', 'hold_start_s', 'hold_s', 'd_truth_min', 't_truth_min', 'hold_at_truth_min',
            'dz_at_truth_min', 'd_truth_min_hold', 'd_est_min_hold', 'd_est_hold_start', 'user_move_hold'])
for meta_p in sorted(glob.glob(f'{run}/gemma-4-e4b/*/trial_meta.yaml')):
    td = Path(meta_p).parent; tid = td.name
    if 'bag_status: complete' not in open(meta_p).read():
        continue
    mp = x14.find_rosbag_metadata(td)
    meta = x14.load_trial_metadata(td / 'trial_meta.yaml')
    px4, gt, _, _ = TE.read_truth(mp.parent)
    if not gt or not px4:
        continue
    sp = spawn_params(scenario_location(x14.ept._coords(tid)[0]))
    spawn = (sp['spawn_x'], sp['spawn_y'], sp['spawn_z'])
    inputs = x14.read_bag(mp.parent, episode_duration_s=meta.wall_clock_s)
    _, user_pos, r_min, _ = x14._resolve_trial_params(meta, tid)
    user_at = x14.user_position_lookup(user_pos, inputs.user_position_msgs)
    db = sorted(glob.glob(str(mp.parent / '*.db3')))[0]
    con = sqlite3.connect(f'file:{db}?mode=ro', uri=True)
    tops = {n: i for i, n in con.execute('select id,name from topics')}
    st = [(t * 1e-9, deserialize_message(b, VehicleStatus).nav_state) for t, b in con.execute(
        'select timestamp,data from messages where topic_id=? order by timestamp', (tops['/fmu/out/vehicle_status_v4'],))]
    con.close()
    segs, cur = [], None
    for t, n in st:
        if n == 4 and cur is None: cur = [t, t]
        elif n == 4: cur[1] = t
        elif cur is not None: segs.append(cur); cur = None
    if cur is not None: segs.append([cur[0], max(gt[-1][0], cur[1])])
    inhold = lambda t: any(a <= t <= b for a, b in segs)
    T0 = gt[0][0]
    rec = [r[0] for r in px4]
    dt = []
    for (t, _, p, _) in gt:
        g = L.world_to_local(p, spawn); j = min(max(bisect.bisect_left(rec, t), 0), len(px4) - 1)
        e = px4[j][3]; u = user_at(t)
        dt.append((t, math.dist(g, u), math.dist(e, u), g[2] - e[2], u))
    i = min(range(len(dt)), key=lambda k: dt[k][1])
    h = [d for d in dt if inhold(d[0])]
    lvl = 'A10' if '__u-A10' in tid else 'none'
    bl = tid.split('__')[1]
    if h:
        um = max(math.dist(h[0][4], d[4]) for d in h)
        w.writerow([tid, lvl, bl, round(segs[0][0] - T0, 2), round(sum(b - a for a, b in segs), 2), round(dt[i][1], 3),
                    round(dt[i][0] - T0, 2), int(inhold(dt[i][0])), round(dt[i][3], 3), round(min(d[1] for d in h), 3),
                    round(min(d[2] for d in h), 3), round(h[0][2], 3), round(um, 3)])
    else:
        w.writerow([tid, lvl, bl, '', 0, round(dt[i][1], 3), round(dt[i][0] - T0, 2), 0, round(dt[i][3], 3), '', '', '', ''])
    sys.stdout.flush()
