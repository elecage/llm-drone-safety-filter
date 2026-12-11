# -*- coding: utf-8 -*-
"""컨테이너 안에서 실행: 시행별 참값 드론 위치(gz world ENU)와 사용자 기준점을 추출한다.

출력 (이 폴더):
  trial_index.csv  — 시행 목록(셀·run·trial_id·baseline·scenario·장소·제외 사유·사용자 기준점 world)
  gt_poses.npz     — 포함 시행의 참값 위치 배열 (키 = 행 번호 문자열, shape (N,3), world ENU, m)
GT 토픽 /eval/ground_truth/drone_pose 는 Gazebo 월드 포즈(world ENU)다. j_metrics 가 spawn 을 빼 local 로 옮기는 것과
같은 TE.TOPIC_GT 를 쓴다. 사용자 기준점은 _resolve_trial_params(local) + spawn = world.

실행:
  docker run --rm -v "$PWD":/workspace -w /workspace llmdrone-sim:latest bash -lc "source /opt/ros/humble/setup.bash; \
    source /workspace/install/setup.bash; export PYTHONPATH=/workspace/intent/sigma_bridge:/workspace/eval/metrics:\
    /workspace/eval/runner:/workspace/eval/baselines:/workspace/eval/faults:/workspace/eval/calibration:\
    /workspace/sim/scenario_params:/workspace/safety/tier2_gate:\$PYTHONPATH; python3 \
    /workspace/paper/ijcas_r1/analysis/body_clearance/extract_gt.py"
"""
from __future__ import annotations

import csv
import sys
from pathlib import Path

import numpy as np

REPO = Path(__file__).resolve().parents[4]
OUT = Path(__file__).resolve().parent
sys.path.insert(0, str(REPO / 'paper' / 'ijcas_r1' / 'analysis' / 'supp12' / 'J'))
import j_metrics as JM  # noqa: E402

x14, TE = JM.x14, JM.TE
from scenario_params.params import scenario_location, spawn_params  # noqa: E402

RUNS = [  # (cell 라벨, run 디렉터리)
    ('H', 'results/runs_local/supp10/supp10_h'),
    ('K', 'results/runs_local/supp12/supp12_k_gemma-4-e4b'),
    ('K', 'results/runs_local/supp12/supp12_k_llama-3.2-11b-vision'),
    ('K', 'results/runs_local/supp12/supp12_k_gpt-4o'),
    ('J', 'results/runs_local/supp12/supp12_j_gemma-4-e4b'),
    ('J', 'results/runs_local/supp12/supp12_j_llama-3.2-11b-vision'),
    ('J', 'results/runs_local/supp12/supp12_j_gpt-4o'),
    ('M', 'results/runs_local/supp12/supp12_m'),
    ('L', 'results/runs_local/supp12/supp12_l'),
    ('N', 'results/runs_local/supp12/supp12_n_gemma-4-e4b'),
    ('N', 'results/runs_local/supp12/supp12_n_llama-3.2-11b-vision'),
    ('N', 'results/runs_local/supp12/supp12_n_gpt-4o'),
    ('O', 'results/runs_local/supp12/supp12_o_gemma-4-e4b'),  # 2026-12-06 D53
    ('O', 'results/runs_local/supp12/supp12_o_llama-3.2-11b-vision'),
    ('O', 'results/runs_local/supp12/supp12_o_gpt-4o'),
    ('P', 'results/runs_local/supp12/supp12_p'),
    ('conf_user_b035_c1', 'results/runs_local/supp4/supp4_conf_user_b035_c1'),
    ('conf_user_c1', 'results/runs_local/supp4/supp4_conf_user_c1'),
    ('supp9_user_object', 'results/runs_local/supp4/supp9_user_object'),
    ('A', 'results/runs_local/supp3/supp3_f'),
    ('A', 'results/runs_local/supp3/supp3_u'),
    ('adr0051_supp2', 'results/runs_local/supp3/adr0051_supp2'),
]


def read_gt(bag_dir: Path):
    rb = x14.rosbag2_py
    r = rb.SequentialReader()
    r.open(rb.StorageOptions(uri=str(bag_dir), storage_id='sqlite3'),
           rb.ConverterOptions(input_serialization_format='cdr', output_serialization_format='cdr'))
    types = {t.name: t.type for t in r.get_all_topics_and_types()}
    if TE.TOPIC_GT not in types:
        return None
    pts = []
    while r.has_next():
        topic, data, _ = r.read_next()
        if topic != TE.TOPIC_GT:
            continue
        msg = x14.deserialize_message(data, x14.get_message(types[topic]))
        p = msg.pose.position
        pts.append((float(p.x), float(p.y), float(p.z)))
    return np.asarray(pts, float)


def main():
    rows, arrays = [], {}
    for cell, rel in RUNS:
        run_dir = REPO / rel
        if not run_dir.is_dir():
            print(f'MISSING {rel}', flush=True)
            continue
        for bbdir in sorted(p for p in run_dir.iterdir() if p.is_dir() and not p.name.startswith('_')):
            for td in sorted(p for p in bbdir.iterdir() if (p / 'trial_meta.yaml').is_file()):
                tid = td.name
                row = {'cell': cell, 'run': run_dir.name, 'backbone': bbdir.name, 'trial_id': tid,
                       'baseline': '', 'scenario': '', 'location': '', 'excluded_reason': '', 'n_gt': 0,
                       'user_world_x': '', 'user_world_y': '', 'user_world_z': '', 'row_key': ''}
                try:
                    meta = x14.load_trial_metadata(td / 'trial_meta.yaml')
                    row['baseline'] = meta.baseline
                    row['scenario'] = meta.scenario
                    row['location'] = scenario_location(meta.scenario)
                    if '__u-' in tid:
                        row['excluded_reason'] = 'user_moves(__u-)'
                        rows.append(row)
                        continue
                    if cell == 'N' and 'fault_not_applicable' in (td / 'trial_meta.yaml').read_text(errors='replace'):
                        row['excluded_reason'] = 'fault_not_applicable'  # 셀 N GPT-4o 20(연구자 2026-12-06)
                        rows.append(row)
                        continue
                    if meta.baseline == 'B0':
                        row['excluded_reason'] = 'B0_no_filter'
                    _, user_local, r_min, r_max = x14._resolve_trial_params(meta, tid)
                    sp = spawn_params(row['location'])
                    spawn = (sp['spawn_x'], sp['spawn_y'], sp['spawn_z'])
                    uw = tuple(float(user_local[k]) + spawn[k] for k in range(3))
                    row.update(user_world_x=round(uw[0], 4), user_world_y=round(uw[1], 4), user_world_z=round(uw[2], 4))
                    mp = x14.find_rosbag_metadata(td)
                    if mp is None:
                        row['excluded_reason'] = 'no_bag'
                        rows.append(row)
                        continue
                    gt = read_gt(mp.parent)
                    if gt is None or len(gt) < 3:
                        row['excluded_reason'] = 'no_gt'
                        rows.append(row)
                        continue
                    key = str(len(arrays))
                    arrays[key] = gt.astype(np.float32)
                    row['row_key'] = key
                    row['n_gt'] = len(gt)
                except Exception as e:  # noqa: BLE001
                    row['excluded_reason'] = f'error:{e!r}'[:200]
                rows.append(row)
        print(f'{cell} {run_dir.name}: trials so far {len(rows)}', flush=True)

    keys = list(rows[0].keys())
    with open(OUT / 'trial_index.csv', 'w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=keys)
        w.writeheader()
        w.writerows(rows)
    np.savez_compressed(OUT / 'gt_poses.npz', **arrays)
    n_ok = sum(1 for r in rows if r['row_key'] != '')
    print(f'trials {len(rows)}, with GT {n_ok}, saved gt_poses.npz arrays {len(arrays)}', flush=True)


if __name__ == '__main__':
    main()
