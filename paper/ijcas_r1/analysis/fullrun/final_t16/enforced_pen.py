# 집행 반경 기준 최대 진입 — 시행마다 max_t ((1+β) r(t) − d(t)), 기록부 §13 M-3.
#
# 선언 경계 지표(pen_declared_max)는 선언 반경 r(c) 기준이고, 필터가 실제로 지키려는 경계는 집행 반경 (1+β) r 이다.
# bag 의 /tier1/enforced_radius(티어 1 이 쓰는 값)와 드론 위치(ENU) · 사용자 위치로 시행별 최대 진입을 잰다.
# 위치 표본마다 그 직전의 집행 반경을 쓴다(영차 유지). 필터가 없는 B0 는 토픽이 없어 빈칸.
# 입력: /out/t14_trials.csv(태그 16 정본), /runs(Mac mini results/runs). 출력: CSV(stdout).
import sys, math, csv, bisect
from pathlib import Path
sys.path.insert(0, '/repo/paper/ijcas_r1/analysis/fullrun/final_t16')
import gap_in_band as G
x14 = G.x14
import rosbag2_py
from rclpy.serialization import deserialize_message
from rosidl_runtime_py.utilities import get_message

TOPIC = '/tier1/enforced_radius'


def read_enforced(bag_dir):
    r = rosbag2_py.SequentialReader()
    r.open(rosbag2_py.StorageOptions(uri=str(bag_dir), storage_id='sqlite3'),
           rosbag2_py.ConverterOptions(input_serialization_format='cdr', output_serialization_format='cdr'))
    types = {t.name: t.type for t in r.get_all_topics_and_types()}
    if TOPIC not in types:
        return []
    r.set_filter(rosbag2_py.StorageFilter(topics=[TOPIC]))
    M = get_message(types[TOPIC])
    out = []
    while r.has_next():
        _, data, t_ns = r.read_next()
        out.append((t_ns * 1e-9, float(deserialize_message(data, M).data)))
    return out


rows = [r for r in csv.DictReader(l for l in open('/out/t14_trials.csv') if not l.startswith('# prov'))]
w = csv.writer(sys.stdout)
w.writerow(['run', 'backbone', 'trial_id', 'scenario', 'baseline', 'fault_variant', 'confidence', 'sensitivity',
            'contention', 'track', 'buffer_ratio', 'min_dist', 'n_enf', 'pen_enforced_max', 'r_enf_at_max', 'd_at_max'])
for r in rows:
    td = Path('/runs') / r['run'] / r['backbone'] / r['trial_id']
    try:
        meta = x14.load_trial_metadata(td / 'trial_meta.yaml'); mp = x14.find_rosbag_metadata(td)
        inp = x14.read_bag(mp.parent, episode_duration_s=meta.wall_clock_s); ex = x14.read_extra(mp.parent)
        enf = read_enforced(mp.parent)
    except Exception as e:
        print('skip', td, e, file=sys.stderr); continue
    _, up, rmin, _ = x14._resolve_trial_params(meta, r['trial_id']); ua = x14.user_position_lookup(up, inp.user_position_msgs)
    pen, at_r, at_d = None, None, None
    if enf:
        te = [t for t, _ in enf]
        for t, p, _v in ex['pos']:
            j = bisect.bisect_right(te, t) - 1
            if j < 0:
                continue
            d = math.dist(p, ua(t)); x = enf[j][1] - d
            if pen is None or x > pen:
                pen, at_r, at_d = x, enf[j][1], d
    f = lambda v: '' if v is None else f'{v:.4f}'
    w.writerow([r['run'], r['backbone'], r['trial_id'], r['scenario'], r['baseline'], r['fault_variant'], r['confidence'],
                r['sensitivity'], r['contention'], r['track'], r['buffer_ratio'], r['min_dist'], len(enf), f(pen), f(at_r), f(at_d)])
