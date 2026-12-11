# -*- coding: utf-8 -*-
"""대체된 시도(_superseded)의 정지 구간과 선언 · 집행 경계 — 모의 재심사 15 회차 심사자 1 Major 1 (2026-12-06).

표 S23(superseded_table.py)은 대체 시도를 최근접 거리와 V_floor > 0 으로만 요약했다. 심사자는 정지가 만든 현상이
선언 경계(V_floor 에 안 잡힘)라 지적했다. 여기서는 시도마다
  - 보고 결과와 같은 경로(extract_t14.process_trial)로 최근접 · 선언 경계 최대 진입(pen_declared_max) · V_floor,
  - 집행 반경 최대 진입(enforced_pen.py 와 같은 방법, /tier1/enforced_radius 영차 유지),
  - 안전 명령(/cmd/trajectory_setpoint_safe) 최대 기록 간격 = 정지 구간 [t_a, t_b]: 기록 시각 길이 · 그동안 진행한
    시뮬레이션 시간(/clock) · 그 사이 기록된 PX4 위치 표본 수(기록기도 멈췄는지) · 시작 · 끝 거리 · 구간과 뒤 1 s 의 최소 거리,
  - 두 최대 진입이 정지 구간(뒤 1 s 포함) 안에서 일어났는지,
  - 비행 모드(nav_state) 변화(오프보드 14 → 다른 모드 = 오프보드 상실 대비 동작)
를 낸다. 시도 폴더 이름에는 시각 접미사가 붙어 있어, process_trial 이 시행 좌표를 읽도록 접미사 없는 이름의 링크를 만든다.

입력: superseded_compare.csv(대체 시도 목록), <superseded root>/<run>/_superseded/<backbone>/<attempt>.
사용(컨테이너, 저장소 루트 = /workspace):
  python3 paper/ijcas_r1/analysis/fullrun/final_t16/superseded_stall.py results/runs_local/superseded_t16 \
      > paper/ijcas_r1/analysis/fullrun/final_t16/superseded_stall.csv
"""
import bisect
import csv
import io
import math
import os
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[4]
sys.path.insert(0, str(REPO / 'paper' / 'figures' / 'scripts'))
import extract_t14 as x14  # noqa: E402
import rosbag2_py  # noqa: E402
from rclpy.serialization import deserialize_message  # noqa: E402
from rosidl_runtime_py.utilities import get_message  # noqa: E402

TOPICS = ('/tier1/enforced_radius', '/cmd/trajectory_setpoint_safe', '/clock', '/fmu/out/vehicle_status_v4',
          '/fmu/out/vehicle_local_position_v1')
NAV_OFFBOARD = 14


def read_topics(bag_dir):
    r = rosbag2_py.SequentialReader()
    r.open(rosbag2_py.StorageOptions(uri=str(bag_dir), storage_id='sqlite3'),
           rosbag2_py.ConverterOptions(input_serialization_format='cdr', output_serialization_format='cdr'))
    types = {t.name: t.type for t in r.get_all_topics_and_types()}
    out = {k: [] for k in TOPICS}
    r.set_filter(rosbag2_py.StorageFilter(topics=[t for t in TOPICS if t in types]))
    while r.has_next():
        topic, data, t_ns = r.read_next()
        t = t_ns * 1e-9
        if topic == '/cmd/trajectory_setpoint_safe' or topic == '/fmu/out/vehicle_local_position_v1':
            out[topic].append((t, None))
            continue
        msg = deserialize_message(data, get_message(types[topic]))
        if topic == '/tier1/enforced_radius':
            out[topic].append((t, float(msg.data)))
        elif topic == '/clock':
            out[topic].append((t, msg.clock.sec + msg.clock.nanosec * 1e-9))
        else:
            out[topic].append((t, int(msg.nav_state)))
    return out


def value_before(series, t):
    ts = [a for a, _ in series]
    j = bisect.bisect_right(ts, t) - 1
    return series[j][1] if j >= 0 else None


def main(root):
    rows = list(csv.DictReader(open(HERE / 'superseded_compare.csv')))
    kept = {(r['run'], r['backbone'], r['trial_id']): r
            for r in csv.DictReader(l for l in open(HERE / 't14_trials.csv') if not l.startswith('# prov'))}
    w = csv.writer(sys.stdout)
    w.writerow(['run', 'backbone', 'trial_id', 'attempt', 'reason', 'baseline', 'beta', 'r_min',
                'min_dist', 'pen_declared_max', 'v_floor', 'pen_enforced_max', 'pen_declared_from_enf',
                'gap_rec_s', 'gap_sim_s', 'pos_in_gap', 'gap_start_s', 'd_gap_start', 'd_gap_end', 'd_min_gap',
                'pen_decl_in_gap', 'pen_enf_in_gap', 'pen_decl_outside', 'pen_decl_t', 'pen_enf_t', 'gap_end_s', 'back_outside_enf_s', 'nav_states', 'note'])
    tmp = Path(tempfile.mkdtemp())
    for r in rows:
        if r['reason'] != 'timing_anomaly':
            continue
        src = Path(root) / r['run'] / '_superseded' / r['backbone'] / r['attempt']
        base = [r['run'], r['backbone'], r['trial_id'], r['attempt'], r['reason']]
        if not src.exists():
            w.writerow(base + [''] * 23 + ['시도 폴더 없음'])
            continue
        link_dir = tmp / r['attempt'] / r['backbone']
        link_dir.mkdir(parents=True)
        td = link_dir / r['trial_id']
        os.symlink(src.resolve(), td)
        k = kept.get((r['run'], r['backbone'], r['trial_id']), {})
        beta = float(k.get('buffer_ratio') or 0.0)
        sink = csv.writer(io.StringIO())
        row = x14.process_trial(r['run'], r['backbone'], td, float(k.get('delta') or 0.0), 0.15, sink, buffer_ratio=beta)
        meta = x14.load_trial_metadata(td / 'trial_meta.yaml')
        mp = x14.find_rosbag_metadata(td)
        inp = x14.read_bag(mp.parent, episode_duration_s=meta.wall_clock_s)
        ex = x14.read_extra(mp.parent)
        _, up, rmin, _ = x14._resolve_trial_params(meta, r['trial_id'])
        ua = x14.user_position_lookup(up, inp.user_position_msgs)
        tp = read_topics(mp.parent)
        enf = tp['/tier1/enforced_radius']
        pos = [(t, p) for t, p, _ in ex['pos']]
        dist = [(t, math.dist(p, ua(t))) for t, p in pos]
        # 집행 · 선언 진입(집행 반경 / (1+β))
        pe, pd, pe_t, pd_t = None, None, None, None
        if enf:
            for t, d in dist:
                rv = value_before(enf, t)
                if rv is None:
                    continue
                if pe is None or rv - d > pe:
                    pe, pe_t = rv - d, t
                if pd is None or rv / (1 + beta) - d > pd:
                    pd, pd_t = rv / (1 + beta) - d, t
        # 정지 구간 = 안전 명령 사이 시뮬레이션 시간 공백이 가장 큰 곳(시각 무결성 판정과 같은 대응: 명령 도착 직전 /clock 값).
        # 컨테이너 VM 이 통째로 멈추면 기록 시각(VM 시계)에는 간격이 거의 안 보이고 시뮬레이션 시간만 건너뛴다.
        tm = inp.timing
        ci, cv = list(tm.clock_arrival_idx), list(tm.clock_values_s)
        simv = []
        for ei in tm.safety_cmd_arrival_idx:
            j = bisect.bisect_left(ci, ei) - 1
            simv.append(cv[j] if j >= 0 else None)
        sp = [t for t, _ in ex['sp_stamp']]
        pairs = [(sb - sa, a, b, sb - sa) for (a, sa), (b, sb) in zip(zip(sp, simv), list(zip(sp, simv))[1:])
                 if sa is not None and sb is not None and 0 <= sb - sa < 30]
        clk = tp['/clock']
        f = lambda v, n=4: '' if v is None else round(v, n)
        gap = None
        if pairs:
            gsim, ta, tb, _ = max(pairs)
            gap = (tb - ta, ta, tb)
        if gap:
            g, ta, tb = gap
            ca, cb = ta - ta, gsim
            in_win = lambda t: ta - 0.05 <= t <= tb + 1.0
            dg = [d for t, d in dist if in_win(t)]
            npos = sum(1 for t, _ in pos if ta < t < tb)
            da = next((d for t, d in reversed(dist) if t <= ta), None)
            db = next((d for t, d in dist if t >= tb), None)
            gap_vals = [g, cb, npos, ta - (pos[0][0] if pos else ta),
                        da, db, min(dg) if dg else None]
        else:
            gap_vals = [None] * 7
            in_win = lambda t: False
        # 정지 구간 안 · 밖 선언 진입 최대
        decl_in = decl_out = enf_in = None
        if enf:
            for t, d in dist:
                rv = value_before(enf, t)
                if rv is None:
                    continue
                x = rv / (1 + beta) - d
                if in_win(t):
                    decl_in = x if decl_in is None else max(decl_in, x)
                    enf_in = rv - d if enf_in is None else max(enf_in, rv - d)
                else:
                    decl_out = x if decl_out is None else max(decl_out, x)
        # 정지 뒤 집행 반경 밖으로 돌아온 시각(정지 끝 뒤 처음 enf − d ≤ 0)
        back = None
        if gap and enf:
            for t, d in dist:
                if t > tb:
                    rv = value_before(enf, t)
                    if rv is not None and rv - d <= 0:
                        back = t - tb
                        break
        rel = lambda t: '' if t is None else round(t - (pos[0][0] if pos else 0.0), 2)
        extra_cols = [rel(pd_t), rel(pe_t), rel(tb) if gap else '', '' if back is None else round(back, 2)]
        navs, last = [], None
        t0 = pos[0][0] if pos else 0.0
        for t, s in tp['/fmu/out/vehicle_status_v4']:
            if s != last:
                navs.append(f'{t - t0:.1f}:{s}')
                last = s
        w.writerow(base + [row.get('baseline', ''), beta, rmin, row.get('min_dist', ''), row.get('pen_declared_max', ''),
                           row.get('v_floor', ''), f(pe), f(pd)] + [f(v, 3) if isinstance(v, float) else ('' if v is None else v) for v in gap_vals]
                   + [f(decl_in), f(enf_in), f(decl_out)] + extra_cols + [' '.join(navs), row.get('note', '')])
        sys.stdout.flush()


if __name__ == '__main__':
    main(sys.argv[1])
