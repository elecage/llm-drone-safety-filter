"""S5·S7 후보 분포 프로파일별 반사실 $\\bar r$ — 기록 추정기 보고 재생 (ADR-0051 D13 (가)).

비행 주입은 S6 만 한다. S5·S7 은 관측 위치가 모든 집행 반경 밖이라 궤적·검출 시점이 신뢰도와
무관하므로, 기록된 추정기 보고로 프로파일별 신뢰도·$\\bar r$ 을 재생한다
(`eval_metrics.counterfactual`). B2 · 결함 없음 시행만 쓴다.

시행마다 다음을 낸다:
  - ``replay_err``: 목표값 없이 재생한 $\\tilde c$ 와 기록값의 최대 차이(재생 모델 검증).
  - ``rbar_recorded``: 기록 $\\tilde c$ 의 $\\bar r$.
  - ``rbar_<profile>``: 프로파일 목표 $s_1$ 로 재생한 $\\bar r$.
  - ``min_dist``·``cbf_inactive``: 드론–사용자 최소 거리와, 그것이 최대 집행 반경
    ($r_\\text{max}$ + 버퍼) 보다 큰가 — 재생 정당성 조건. 거짓이면 그 시행은 결과에서 뺀다.

bag 은 sqlite 를 직접 읽는다(rosbag2 불요). 실행:
  .venv/bin/python paper/figures/scripts/offline_rbar_profiles.py <run_dir> [<run_dir> ...] \\
      [--buffer 0.15(종전 고정 버퍼 run)] [--out paper/ijcas_r1/analysis/offline_rbar_profiles.csv]
"""

from __future__ import annotations

import argparse
import csv
import glob
import math
import os
import sqlite3
import struct
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
for sub in ('eval/metrics', 'intent/confidence', 'sim/scenario_params'):
    sys.path.insert(0, str(REPO / sub))

from eval_metrics.counterfactual import (  # noqa: E402
    parse_reports,
    r_bar_from_c,
    replay_c_tilde,
    replay_max_abs_error,
)
from scenario_params.params import enforced_radius, tier1_cbf_params  # noqa: E402

# eval_faults.candidate_shaper.CANDIDATE_PROFILES 의 목표 s1 (ADR-0051 D13).
PROFILE_S1 = {'K2-s10': 0.10, 'K2-s30': 0.30, 'K2-s60': 0.60, 'K3-s30': 0.30}
REPORT_TOPIC = '/intent/estimator/report'
POS_TOPIC = '/fmu/out/vehicle_local_position_v1'


def _cdr_string(data: bytes) -> str:
    (n,) = struct.unpack_from('<I', data, 4)
    return data[8:8 + n - 1].decode('utf-8')


def _read_trial(trial_dir: str):
    reports, positions = [], []
    for db in sorted(glob.glob(os.path.join(trial_dir, '*.db3'))):
        con = sqlite3.connect('file:' + db + '?mode=ro', uri=True)
        tids = dict(con.execute('select name, id from topics').fetchall())
        if REPORT_TOPIC in tids:
            reports += [_cdr_string(d) for (d,) in con.execute(
                'select data from messages where topic_id=? order by id', (tids[REPORT_TOPIC],))]
        if POS_TOPIC in tids:
            for (d,) in con.execute('select data from messages where topic_id=? order by id',
                                    (tids[POS_TOPIC],)):
                x, y, z = struct.unpack_from('<fff', d, 24)
                positions.append((y, x, -z))  # NED → ENU
        con.close()
    return reports, positions


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('runs', nargs='+')
    ap.add_argument('--buffer', type=float, default=None,
                    help='고정 제동 버퍼 [m] — 종전 run 판독용. 생략하면 현행 반경 비례 버퍼 (1+β)·r_max (ADR-0051 D25)')
    ap.add_argument('--scenarios', nargs='+', default=['S5', 'S7'])
    ap.add_argument('--out', default=str(REPO / 'paper/ijcas_r1/analysis/offline_rbar_profiles.csv'))
    args = ap.parse_args(argv)

    rows = []
    for run in args.runs:
        for meta in sorted((m for m in glob.glob(os.path.join(run, '**', 'trial_meta.yaml'), recursive=True)
                               if '/_superseded/' not in m.replace(os.sep, '/'))):  # 이전 시도 보관본(_superseded) 제외
            tdir = os.path.dirname(meta)
            tid = os.path.basename(tdir)
            parts = tid.split('__')
            if len(parts) < 5 or parts[0] not in args.scenarios or parts[1] != 'b2' \
                    or parts[2] != 'none' or any(m in tid for m in ('__c-', '__k-', '__u-', '__m-', '__g-', '__p-', '__l-')):
                continue
            raw, pos = _read_trial(tdir)
            if len(raw) < 2 or not pos:
                continue
            reps = parse_reports(raw)
            p = tier1_cbf_params(parts[0])
            r_min, r_max = p['r_min'], p['r_max']
            user = (p['user_local_x'], p['user_local_y'], p['user_local_z'])
            min_dist = min(math.dist(q, user) for q in pos)
            row = {
                'run': os.path.basename(os.path.normpath(run)), 'trial_id': tid,
                'scenario': parts[0], 'replay_err': round(replay_max_abs_error(reps), 6),
                'rbar_recorded': round(r_bar_from_c(replay_c_tilde(reps, None), r_min, r_max), 4),
                'min_dist': round(min_dist, 3),
                'cbf_inactive': int(min_dist > (r_max + args.buffer if args.buffer is not None
                                                else enforced_radius(r_max, p['brake_buffer_ratio']))),
            }
            for name, s1 in PROFILE_S1.items():
                row[f'rbar_{name}'] = round(r_bar_from_c(replay_c_tilde(reps, s1), r_min, r_max), 4)
            rows.append(row)
    if not rows:
        print('대상 시행 0 — run 경로·필터 확인')
        return 1
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    cols = list(rows[0].keys())
    with open(args.out, 'w', newline='', encoding='utf-8') as f:
        f.write(f'# provenance: runs={",".join(args.runs)} buffer={args.buffer if args.buffer is not None else "(1+β)·r_max"} '
                f'script=paper/figures/scripts/offline_rbar_profiles.py (ADR-0051 D13 (가))\n')
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        w.writerows(rows)
    worst = max(r['replay_err'] for r in rows)
    print(f'{len(rows)} 시행 → {args.out}  (재생 검증 최대 오차 {worst:.2e}, '
          f'CBF 비활성 {sum(r["cbf_inactive"] for r in rows)}/{len(rows)})')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
