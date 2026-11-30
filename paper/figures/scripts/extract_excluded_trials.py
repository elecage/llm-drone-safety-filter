"""시각 무결성 미달로 제외된 시행 목록과 결과값 — ESM 데이터 처리 절 표 (ADR-0051 D9 결정 3).

run 디렉터리마다 보관된 이전 시도(`_superseded/`), 자리에 남은 시각 미달 미완료, (선택) complete 로 기록됐지만
시각 판정에 걸리는 시행을 모아 PX4 시각 기준으로 결과값을 다시 계산한다. 계산 규칙·대상 종류는
`eval_runner.excluded_values` 머리말. bag 을 읽으므로 rosbag2 가 있는 컨테이너에서 돈다.

실행 (컨테이너, run_t14_analysis.sh 와 같은 PYTHONPATH):
  python3 paper/figures/scripts/extract_excluded_trials.py results/runs/<run> [...] [--scan-complete] [--out <csv>]
  --scan-complete: complete 시행도 bag 을 읽어 시각 판정 — 시행 직후 판정 도입(ADR-0051 D9 T11) 이전 run(투고본)용.

`canonical` 열: 그 기록이 투고본 정본 조합(`extract_per_trial._source_run`)의 출처인지(1/0). run 디렉터리에는 정본
조합 밖 기록(대체된 S5 재실행 전 기록, 격리 run 에 섞인 live 시행 등)도 있으므로, 원고·응답서의 제외 수는 정본
조합 기준(`canonical` = 1)으로 세고 전체 기록 수와 구분한다(Codex 리뷰 #555). 보관된 이전 시도는 정본 조합의 시행이
아니라 0. 정본 규칙을 정할 수 없으면(모듈 없음) 빈칸.
"""

from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]

from eval_metrics.trial_meta import load_trial_metadata  # noqa: E402
from eval_runner.bag_integrity import find_rosbag_metadata  # noqa: E402
from eval_runner.bag_reader import read_positions_timing  # noqa: E402
from eval_runner.excluded_values import COLUMNS, excluded_row, iter_candidates  # noqa: E402
from eval_runner.metrics_aggregator import _resolve_trial_params  # noqa: E402
from eval_runner.timing_integrity import judge_timing  # noqa: E402


def _canonical(run: str, cand) -> str:
    if cand.kind == 'superseded':
        return '0'
    try:
        import extract_per_trial as ept
    except ImportError:
        return ''
    return '1' if Path(ept._source_run(cand.backbone, cand.trial_id)).name == Path(run).name else '0'


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('runs', nargs='+')
    ap.add_argument('--scan-complete', action='store_true', dest='scan_complete')
    ap.add_argument('--out', default=str(REPO / 'paper/ijcas_r1/analysis/excluded_trials.csv'))
    args = ap.parse_args(argv)
    rows = []
    for run in args.runs:
        for cand in iter_candidates(run, scan_complete=args.scan_complete):
            row = excluded_row(cand, Path(run).name, read_positions_timing, find_rosbag_metadata,
                               _resolve_trial_params, judge_timing, load_trial_metadata)
            if row is not None:
                row['canonical'] = _canonical(run, cand)
                rows.append(row)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, 'w', newline='', encoding='utf-8') as f:
        f.write(f"# provenance: runs={','.join(Path(r).name for r in args.runs)} scan_complete={args.scan_complete} "
                'script=paper/figures/scripts/extract_excluded_trials.py (PX4 시각 재정렬, ADR-0051 D9 결정 3)\n')
        w = csv.DictWriter(f, fieldnames=COLUMNS)
        w.writeheader()
        w.writerows(rows)
    by_kind = {}
    for r in rows:
        by_kind[r['kind']] = by_kind.get(r['kind'], 0) + 1
    n_canon = sum(1 for r in rows if r.get('canonical') == '1')
    print(f'{len(rows)} 행 → {out}  ({by_kind}, 정본 조합 {n_canon})')
    return 0


if __name__ == '__main__':
    sys.exit(main())
