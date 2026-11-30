"""사상별 반사실 $\\bar r$ — 셀 C(효율), 기록 추정기 보고 재생 (ADR-0051 D14, R2-12).

기록된 B2 · 결함 없음 시행(S5·S6·S7)의 추정기 보고로 사상 4 개 × 변화율 조건 2 개의 $\\bar r$ 을
계산한다(`eval_metrics.counterfactual`).
  - shared : 기록 $\\tilde c$ 그대로, 사상만 바꿔 $\\bar r$.
  - matched: 사상별 $\\dot c_{\\max} = u_\\text{max} / L_r$ 로 $\\tilde c$ 를 재생한 뒤 $\\bar r$.

재생 정당성: 사상을 바꾸면 집행 반경이 바뀌어 궤적·검출 시점이 달라질 수 있다. 시행별 최소 거리가
최대 집행 반경($r_\\text{max}$ + 버퍼)보다 크면(CBF 비활성) 궤적이 사상과 무관하므로 재생이 정확하다
(``cbf_inactive`` = 1). S6 처럼 경계 근처를 지나는 시행은 근사이며, 그 비교는 비행 셀 B 가 맡는다.

실행:
  .venv/bin/python paper/figures/scripts/offline_rbar_maps.py <run_dir> [...] [--buffer 0.15(종전 고정 버퍼 run)] \\
      [--out paper/ijcas_r1/analysis/offline_rbar_maps.csv]
"""

from __future__ import annotations

import argparse
import csv
import glob
import math
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from offline_rbar_profiles import REPO, _read_trial  # noqa: E402

from eval_metrics.counterfactual import (  # noqa: E402
    parse_reports,
    r_bar_from_c,
    replay_c_tilde,
    replay_max_abs_error,
)
from scenario_params.params import enforced_radius, tier1_cbf_params  # noqa: E402
from scenario_params.radius_maps import RADIUS_MAP_NAMES, matched_dot_c_max  # noqa: E402


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('runs', nargs='+')
    ap.add_argument('--buffer', type=float, default=None,
                    help='고정 제동 버퍼 [m] — 종전 run 판독용. 생략하면 현행 반경 비례 버퍼 (1+β)·r_max (ADR-0051 D25)')
    ap.add_argument('--scenarios', nargs='+', default=['S5', 'S6', 'S7'])
    ap.add_argument('--out', default=str(REPO / 'paper/ijcas_r1/analysis/offline_rbar_maps.csv'))
    args = ap.parse_args(argv)

    rows = []
    for run in args.runs:
        for meta in sorted((m for m in glob.glob(os.path.join(run, '**', 'trial_meta.yaml'), recursive=True)
                               if '/_superseded/' not in m.replace(os.sep, '/'))):  # 이전 시도 보관본(_superseded) 제외
            tdir = os.path.dirname(meta)
            tid = os.path.basename(tdir)
            parts = tid.split('__')
            if (len(parts) < 5 or parts[0] not in args.scenarios or parts[1] != 'b2'
                    or parts[2] != 'none' or any(m in tid for m in ('__c-', '__k-', '__u-', '__m-', '__g-', '__p-', '__l-'))):
                continue
            raw, pos = _read_trial(tdir)
            if len(raw) < 2 or not pos:
                continue
            reps = parse_reports(raw)
            p = tier1_cbf_params(parts[0])
            r_min, r_max, u_max = p['r_min'], p['r_max'], p['u_max']
            user = (p['user_local_x'], p['user_local_y'], p['user_local_z'])
            min_dist = min(math.dist(q, user) for q in pos)
            recorded = replay_c_tilde(reps, None)
            row = {
                'run': os.path.basename(os.path.normpath(run)), 'trial_id': tid,
                'scenario': parts[0], 'replay_err': round(replay_max_abs_error(reps), 6),
                'min_dist': round(min_dist, 3),
                'cbf_inactive': int(min_dist > (r_max + args.buffer if args.buffer is not None
                                                else enforced_radius(r_max, p['brake_buffer_ratio']))),
            }
            for m in RADIUS_MAP_NAMES:
                row[f'rbar_{m}_shared'] = round(r_bar_from_c(recorded, r_min, r_max, m), 4)
                # 비행 구성(launch_composition)과 같은 β — 집행 반경 변화율 (1 + β) 배 (ADR-0051 D25, Codex #592)
                dcm = matched_dot_c_max(m, r_min, r_max, u_max, p['brake_buffer_ratio'])
                row[f'rbar_{m}_matched'] = round(
                    r_bar_from_c(replay_c_tilde(reps, None, dot_c_max=dcm), r_min, r_max, m), 4)
            rows.append(row)
    if not rows:
        print('대상 시행 0 — run 경로·필터 확인')
        return 1
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    with open(args.out, 'w', newline='', encoding='utf-8') as f:
        f.write(f'# provenance: runs={",".join(args.runs)} buffer={args.buffer if args.buffer is not None else "(1+β)·r_max"} '
                f'script=paper/figures/scripts/offline_rbar_maps.py (ADR-0051 D14 셀 C)\n')
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    print(f'{len(rows)} 시행 → {args.out} (재생 검증 최대 오차 {max(r["replay_err"] for r in rows):.2e}, '
          f'CBF 비활성 {sum(r["cbf_inactive"] for r in rows)}/{len(rows)})')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
