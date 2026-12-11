# -*- coding: utf-8 -*-
"""대체 시도의 위치 · 시계 흐름 분리 — 모의 재심사 15 회차 심사자 1 Major 1 (2026-12-06).

시각 이상으로 대체된 시도 가운데 일부는 PX4 위치(/fmu/out/vehicle_local_position_v1)와 /clock 이 두 흐름으로
섞여 기록됐다(약 0.5 s 마다 번갈아, PX4 시각이 약 2 s 어긋남). 시도마다
  - 자기 흐름 = (PX4 시각 − 기록 시각) 오프셋의 최빈 구간 ±0.3 s, 나머지 = 다른 흐름,
  - 두 흐름 사이 전환 횟수(n_switch), PX4 시각 역행 횟수 · 최대(0.1 s 넘는 것),
  - 전체 · 자기 흐름 · 다른 흐름의 최근접 거리, 자기 흐름의 선언 · 집행 경계 최대 진입,
  - 자기 흐름 PX4 시각 최대 간격, 자기 /clock 기준 안전 명령 사이 시뮬레이션 시간 최대 간격
을 낸다. 분류(superseded_class.py): n_switch ≥ 150 = 두 흐름이 섞임, 다른 흐름 표본이 있으면 시계 계단
(정지 뒤 오프셋이 한 번 바뀌어 n_switch ≈ 2), 둘 다 아니면 작은 역행.

입력: superseded_compare.csv, t14_trials.csv, <superseded root>/<run>/_superseded/<backbone>/<attempt>.
사용(컨테이너, 저장소 루트 = /workspace):
  python3 paper/ijcas_r1/analysis/fullrun/final_t16/superseded_streams.py results/runs_local/superseded_t16 \
      > paper/ijcas_r1/analysis/fullrun/final_t16/superseded_streams.csv
"""
import sys, math, csv, os, tempfile, bisect
from pathlib import Path
from collections import Counter
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[4] / 'paper' / 'figures' / 'scripts'))
import extract_t14 as x14
import rosbag2_py
from rclpy.serialization import deserialize_message
from rosidl_runtime_py.utilities import get_message
root = Path(sys.argv[1]); H = HERE
rows = list(csv.DictReader(open(H / 'superseded_compare.csv')))
kept = {(r['run'], r['backbone'], r['trial_id']): r for r in csv.DictReader(l for l in open(H / 't14_trials.csv') if not l.startswith('# prov'))}
w = csv.writer(sys.stdout)
w.writerow(['run','backbone','trial_id','attempt','baseline','beta','n_pos','n_switch','n_rev_px4','max_rev_px4','n_foreign','n_clock','n_clock_foreign','d_min_all','d_min_own','d_min_foreign','pen_decl_own','pen_enf_own','own_px4_gap_max_s','own_safe_gap_sim_s'])
for r in rows:
    if r['reason'] != 'timing_anomaly':
        continue
    src = root / r['run'] / '_superseded' / r['backbone'] / r['attempt']
    tmp = Path(tempfile.mkdtemp()) / r['backbone']; tmp.mkdir(); td = tmp / r['trial_id']; os.symlink(src.resolve(), td)
    meta = x14.load_trial_metadata(td / 'trial_meta.yaml'); mp = x14.find_rosbag_metadata(td)
    inp = x14.read_bag(mp.parent, episode_duration_s=meta.wall_clock_s)
    _, up, rmin, _ = x14._resolve_trial_params(meta, r['trial_id']); ua = x14.user_position_lookup(up, inp.user_position_msgs)
    k = kept.get((r['run'], r['backbone'], r['trial_id']), {}); beta = float(k.get('buffer_ratio') or 0)
    rd = rosbag2_py.SequentialReader()
    rd.open(rosbag2_py.StorageOptions(uri=str(mp.parent), storage_id='sqlite3'), rosbag2_py.ConverterOptions('cdr','cdr'))
    types = {t.name: t.type for t in rd.get_all_topics_and_types()}
    pos, clk, enf, safe = [], [], [], []
    while rd.has_next():
        topic, data, tn = rd.read_next(); t = tn * 1e-9
        if topic == '/fmu/out/vehicle_local_position_v1':
            m = deserialize_message(data, get_message(types[topic]))
            pos.append((t, m.timestamp * 1e-6, x14.ned_to_enu((m.x, m.y, m.z))))
        elif topic == '/clock':
            m = deserialize_message(data, get_message(types[topic])); clk.append((t, m.clock.sec + m.clock.nanosec * 1e-9))
        elif topic == '/tier1/enforced_radius':
            m = deserialize_message(data, get_message(types[topic])); enf.append((t, float(m.data)))
        elif topic == '/cmd/trajectory_setpoint_safe':
            safe.append(t)
    # 자기 흐름 = PX4 시각 − 기록 시각 오프셋의 최빈 구간(±0.3 s)
    off = Counter(round((p - t) * 4) / 4 for t, p, _ in pos)
    o0 = off.most_common(1)[0][0]
    own = [(t, p, x) for t, p, x in pos if abs((p - t) - o0) <= 0.3]
    foreign = [(t, p, x) for t, p, x in pos if abs((p - t) - o0) > 0.3]
    coff = Counter(round((c - t) * 4) / 4 for t, c in clk); c0 = coff.most_common(1)[0][0]
    clk_own = [(t, c) for t, c in clk if abs((c - t) - c0) <= 0.3]
    d = lambda L: [math.dist(x, ua(t)) for t, _, x in L]
    et = [a for a, _ in enf]
    pdl = pen = None
    for t, _, x in own:
        j = bisect.bisect_right(et, t) - 1
        if j < 0: continue
        dd = math.dist(x, ua(t)); rv = enf[j][1]
        pen = rv - dd if pen is None else max(pen, rv - dd)
        pdl = rv / (1 + beta) - dd if pdl is None else max(pdl, rv / (1 + beta) - dd)
    gp = max((b[1] - a[1] for a, b in zip(own, own[1:])), default=None)
    ct = [a for a, _ in clk_own]
    sims = []
    for t in safe:
        j = bisect.bisect_right(ct, t) - 1
        if j >= 0: sims.append(clk_own[j][1])
    gs = max((b - a for a, b in zip(sims, sims[1:])), default=None)
    f = lambda v: '' if v is None else round(v, 4)
    da, do, dfo = d(pos), d(own), d(foreign)
    lab = [abs((p - t) - o0) <= 0.3 for t, p, _ in pos]
    nsw = sum(1 for a, b in zip(lab, lab[1:]) if a != b)
    revs = [a[1] - b[1] for a, b in zip(pos, pos[1:]) if b[1] < a[1] - 0.1]
    w.writerow([r['run'], r['backbone'], r['trial_id'], r['attempt'], k.get('baseline',''), beta, len(pos), nsw, len(revs), round(max(revs), 3) if revs else 0, len(foreign), len(clk), len(clk) - len(clk_own),
                f(min(da) if da else None), f(min(do) if do else None), f(min(dfo) if dfo else None), f(pdl), f(pen), f(gp), f(gs)])
    sys.stdout.flush()
