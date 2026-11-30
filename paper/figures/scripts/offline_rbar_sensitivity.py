"""파라미터 민감도 구성별 반사실 $\\bar r$ — 효율 예측 (ADR-0051 D19, R2-13).

민감도 구성(scenario_params.SENSITIVITY_CONFIGS)마다 기록된 B2 · 결함 없음 시행의 평균 회피 반경 $\\bar r$ 을
비행 없이 계산한다. 비행 셀(run_sensitivity.sh) 결과와 대조하는 기준이자, 사전 주장의 효율 수치다.

두 입력:
  - **bag (정본)**: ``<run_dir> ...`` — 기록 추정기 보고를 구성별 $\\dot c_{\\max}$(가용성 등호로 재파생)로
    다시 재생한 뒤 그 구성의 $r_\\text{min}$·$r_\\text{max}$ 로 $\\bar r$ (`eval_metrics.counterfactual`, D14 셀 C 와
    같은 방식). 시행별 최소 거리가 구성의 최대 집행 반경($r_\\text{max}$ + 버퍼)보다 크면 CBF 비활성이라 궤적이
    구성과 무관해 재생이 정확하다(``cbf_inactive``). **투고본 정본 조합**(`extract_per_trial._source_run` — S5
    gemma·llama 는 s5fix run 만, 격리 run 에 섞인 live 시행 제외)을 기본으로 적용해 대체된 재실행이 섞이지 않게
    한다(Codex 리뷰 #547). ``--all-trials`` 면 run 의 해당 시행 전부. 정본 조합은 eval_runner 의존이라
    PYTHONPATH 에 eval/runner·eval/baselines·eval/faults·intent/sigma_bridge·intent/confidence 가 필요하다.
  - **c_r_traj (근사)**: ``--c-traj paper/figures/data/c_r_traj.csv`` — 로컬 그림 데이터(llama, B2, 결함 없음)의
    기록 $\\tilde c$ 를 그대로 쓴다. 변화율 제한을 다시 재생할 수 없어 $\\dot c_{\\max}$ 차이의 과도 구간 효과가 빠진다
    (정상 상태 $\\tilde c$ 가 같다는 가정). bag 이 없을 때의 1 차 예측용.

실행:
  .venv/bin/python paper/figures/scripts/offline_rbar_sensitivity.py <run_dir> [...] [--buffer 0.15(종전 고정 버퍼 run)]
  .venv/bin/python paper/figures/scripts/offline_rbar_sensitivity.py --c-traj paper/figures/data/c_r_traj.csv
"""

from __future__ import annotations

import argparse
import csv
import glob
import math
import os
import sys
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from offline_rbar_profiles import REPO, _read_trial  # noqa: E402
from eval_metrics.counterfactual import parse_reports, r_bar_from_c, replay_c_tilde  # noqa: E402
from scenario_params.params import SENSITIVITY_IDS, enforced_radius, tier1_cbf_params  # noqa: E402

_SUFFIXES = ('__c-', '__k-', '__u-', '__m-', '__g-', '__p-', '__l-')


def keep_canonical(run: str, backbone: str, trial_id: str) -> bool:
    """투고본 정본 조합 규칙상 이 run 이 trial 의 출처인가(extract_per_trial._source_run 과 같은 규칙)."""
    try:
        import extract_per_trial as ept
    except ImportError as exc:  # pragma: no cover - 환경 의존
        raise SystemExit(f'정본 조합에 extract_per_trial 이 필요 — PYTHONPATH 확인(모듈 docstring): {exc}')
    return Path(ept._source_run(backbone, trial_id)).name == Path(os.path.normpath(run)).name


def _rows_from_bags(runs, scenarios, buffer, canonical=True):
    rows = []
    for run in runs:
        for meta in sorted((m for m in glob.glob(os.path.join(run, '**', 'trial_meta.yaml'), recursive=True)
                               if '/_superseded/' not in m.replace(os.sep, '/'))):  # 이전 시도 보관본(_superseded) 제외
            tdir = os.path.dirname(meta)
            tid = os.path.basename(tdir)
            parts = tid.split('__')
            if (len(parts) < 5 or parts[0] not in scenarios or parts[1] != 'b2'
                    or parts[2] != 'none' or any(m in tid for m in _SUFFIXES)):
                continue
            backbone = os.path.basename(os.path.dirname(tdir))
            if canonical and not keep_canonical(run, backbone, tid):
                continue  # 정본 조합상 다른 run 이 출처(대체된 재실행 등)
            raw, pos = _read_trial(tdir)
            if len(raw) < 2 or not pos:
                continue
            reps = parse_reports(raw)
            row = {'source': 'bag', 'backbone': backbone, 'run': os.path.basename(os.path.normpath(run)), 'trial_id': tid,
                   'scenario': parts[0]}
            user = None
            for cfg in SENSITIVITY_IDS:
                p = tier1_cbf_params(parts[0], cfg)
                if user is None:
                    user = (p['user_local_x'], p['user_local_y'], p['user_local_z'])
                    row['min_dist'] = round(min(math.dist(q, user) for q in pos), 3)
                c = replay_c_tilde(reps, None, dot_c_max=p['dot_c_max'])
                row[f'rbar_{cfg}'] = round(r_bar_from_c(c, p['r_min'], p['r_max']), 4)
                row[f'inactive_{cfg}'] = int(row['min_dist'] > (p['r_max'] + buffer if buffer is not None
                                                                 else enforced_radius(p['r_max'], p['brake_buffer_ratio'])))
            rows.append(row)
    return rows


def _rows_from_c_traj(path):
    series = defaultdict(list)
    with open(path) as f:
        for r in csv.DictReader(line for line in f if not line.startswith('#')):
            series[(r['series'], r['ep'])].append((float(r['t']), float(r['c'])))
    rows = []
    for (scenario, ep), c in sorted(series.items()):
        c.sort()
        row = {'source': 'c_r_traj', 'run': Path(path).name, 'trial_id': f'{scenario}__b2__ep{int(ep):02d}',
               'scenario': scenario, 'min_dist': ''}
        for cfg in SENSITIVITY_IDS:
            p = tier1_cbf_params(scenario, cfg)
            row[f'rbar_{cfg}'] = round(r_bar_from_c(c, p['r_min'], p['r_max']), 4)
            row[f'inactive_{cfg}'] = ''
        rows.append(row)
    return rows


def summarize(rows):
    """시나리오 × 구성별 평균 r̄ 과 nominal 대비 차이."""
    out = []
    for sc in sorted({r['scenario'] for r in rows}):
        rs = [r for r in rows if r['scenario'] == sc]
        nom = sum(r['rbar_nominal'] for r in rs) / len(rs)
        for cfg in SENSITIVITY_IDS:
            m = sum(r[f'rbar_{cfg}'] for r in rs) / len(rs)
            out.append((sc, cfg, len(rs), round(m, 3), round(m - nom, 3)))
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('runs', nargs='*')
    ap.add_argument('--c-traj', default=None, dest='c_traj')
    ap.add_argument('--buffer', type=float, default=None,
                    help='고정 제동 버퍼 [m] — 종전 run 판독용. 생략하면 현행 반경 비례 버퍼 (1+β)·r_max (ADR-0051 D25)')
    ap.add_argument('--all-trials', action='store_true', dest='all_trials',
                    help='bag 경로에서 정본 조합을 적용하지 않고 run 의 해당 시행을 전부 쓴다')
    ap.add_argument('--scenarios', nargs='+', default=['S5', 'S6', 'S7'])
    ap.add_argument('--out', default=None)
    args = ap.parse_args(argv)
    if bool(args.runs) == bool(args.c_traj):
        ap.error('run 디렉터리(bag, 정본) 또는 --c-traj(근사) 중 하나만')
    rows = _rows_from_bags(args.runs, args.scenarios, args.buffer, canonical=not args.all_trials) if args.runs \
        else _rows_from_c_traj(args.c_traj)
    if not rows:
        print('대상 시행 0 — 입력 확인')
        return 1
    default = 'offline_rbar_sensitivity.csv' if args.runs else 'offline_rbar_sensitivity_approx.csv'
    out = Path(args.out or REPO / 'paper/ijcas_r1/analysis' / default)
    out.parent.mkdir(parents=True, exist_ok=True)
    src = (f"{','.join(args.runs)} ({'run 전부' if args.all_trials else '투고본 정본 조합'})" if args.runs
           else f'{args.c_traj} (근사 — 기록 c̃, 변화율 재생 없음)')
    with open(out, 'w', newline='', encoding='utf-8') as f:
        f.write(f'# provenance: {src} buffer={args.buffer if args.buffer is not None else "(1+β)·r_max"} '
                f'script=paper/figures/scripts/offline_rbar_sensitivity.py (ADR-0051 D19 효율 예측)\n')
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    print(f'{len(rows)} 시행 → {out}')
    print('시나리오  구성       n   r̄[m]   nominal 대비')
    for sc, cfg, n, m, dm in summarize(rows):
        print(f'{sc:8s} {cfg:9s} {n:3d}  {m:.3f}  {dm:+.3f}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
