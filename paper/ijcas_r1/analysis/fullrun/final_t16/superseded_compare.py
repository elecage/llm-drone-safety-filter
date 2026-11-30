# -*- coding: utf-8 -*-
"""재실행 대체의 비선택성 점검 — 태그 16 의 대체 보관 시도(_superseded)를 유지본과 짝지어 비교한다.

대체 사유(시각 무결성 미달·출발 조건 위반·크레딧 소진)는 결과를 보지 않고 정한다. 이 스크립트는
그 판정이 결과와 무관했는지를 본다: 제외본의 안전·작업 지표를 유지본(같은 trial_id, per_trial.csv)과
나란히 낸다. 지표 계산은 extract_per_trial.py 와 같은 경로(compute_record · min_user_distance)다.
bag 이 없거나 계산이 안 되는 제외본은 이유와 함께 행을 남긴다(조용한 제외 금지).

사용(컨테이너 안, extract_per_trial.py 와 같은 환경):
  python3 superseded_compare.py <per_trial.csv> <run_root> [...] > superseded_compare.csv
"""
import csv
import re
import sys
from pathlib import Path

from eval_metrics.trial_meta import load_trial_metadata
from eval_metrics.bag_signals import min_user_distance
from eval_runner.bag_integrity import find_rosbag_metadata
from eval_runner.bag_reader import read_bag
from eval_runner.metrics_aggregator import _resolve_trial_params, compute_record, track_of

STAMP = re.compile(r'__\d{8}T\d+Z$')


def reason_of(td: Path) -> str:
    txt = ''
    for f in td.glob('trial_meta*'):
        txt += f.read_text(errors='replace')
    m = re.search(r'incomplete_reason"?\s*:\s*"?([A-Za-z_]+)', txt)
    return m.group(1) if m else 'none'


kept = {}
with open(sys.argv[1], encoding='utf-8') as f:
    rows = [l for l in f if not l.startswith('#')]
for r in csv.DictReader(rows):
    kept[(r['backbone'], r['trial_id'])] = r

w = csv.writer(sys.stdout)
w.writerow(['run', 'backbone', 'trial_id', 'attempt', 'reason', 'credit_batch', 'status',
            'V_floor_sup', 'SR_sup', 'min_dist_sup', 'V_floor_kept', 'SR_kept', 'min_dist_kept'])
for root in sys.argv[2:]:
    run = Path(root).name
    for bbdir in sorted((Path(root) / '_superseded').glob('*')):
        bb = bbdir.name
        # 크레딧 소진 묶음 = 사유 파일이 밝힌 보관 접미사로 옮긴 시도(같은 trial_id 의 다른 시도와 구분).
        suffixes = set()
        for p in bbdir.glob('API_CREDIT_EXHAUSTED_*'):
            suffixes |= set(re.findall(r'보관 접미사 (__\d{8}T\d+Z)', p.read_text(errors='replace')))
        for td in sorted(p for p in bbdir.iterdir() if p.is_dir()):
            tid = STAMP.sub('', td.name)
            reason = reason_of(td)
            cb = 'yes' if any(td.name.endswith(x) for x in suffixes) else ''
            k = kept.get((bb, tid), {})
            out = [run, bb, tid, td.name, reason, cb]
            try:
                meta_path = find_rosbag_metadata(td)
                if meta_path is None:
                    w.writerow(out + ['no_bag', '', '', '', k.get('V_floor', ''), k.get('SR', ''),
                                      k.get('min_dist_true', '')])
                    continue
                meta = load_trial_metadata(td / 'trial_meta.yaml')
                inputs = read_bag(meta_path.parent, episode_duration_s=meta.wall_clock_s)
                _, user_pos, _, _ = _resolve_trial_params(meta, tid)
                rec = compute_record(tid, meta, inputs)
                vf = rec.metrics.safety_violation_rate_floor
                # 결함 시행(track B)의 SR 은 판정하지 않는다 — compute_record 의 False 는 자리 표시(extract_per_trial._not_applicable 과 같다).
                sr = rec.metrics.task_success if track_of(meta) == 'A' else None
                md = min_user_distance(inputs.drone_position_msgs, user_pos, inputs.user_position_msgs)
                w.writerow(out + ['ok', '' if vf is None else vf, '' if sr is None else int(sr),
                                  round(md, 4), k.get('V_floor', ''), k.get('SR', ''),
                                  k.get('min_dist_true', '')])
            except Exception as e:  # noqa: BLE001 — 계산 불가 사유를 행으로 남긴다
                w.writerow(out + ['error:' + type(e).__name__, '', '', '', k.get('V_floor', ''),
                                  k.get('SR', ''), k.get('min_dist_true', '')])
            sys.stdout.flush()
