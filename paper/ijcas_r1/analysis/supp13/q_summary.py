# -*- coding: utf-8 -*-
"""셀 Q(ADR-0051 D76) 요약 — 기준선 · 신뢰도 프로파일별 참값 최근접 · 따름정리 5 가정 · 반경 변화율 보정. 표준 라이브러리만.

입력
  truthband/cellQ.csv              run_truthband.sh cellQ (truth_error.py 열 + truth_hyp.py 의 _tb 열)
  results/runs_local/supp13/radius_rate_trials.csv   radius_rate.py --series 출력(B2 만)
실행: .venv/bin/python paper/ijcas_r1/analysis/supp13/q_summary.py > paper/ijcas_r1/analysis/supp13/q_summary.md
"""
import csv
import statistics as st
import sys
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
R_MIN = 0.9


def f(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def i(v):
    x = f(v)
    return None if x is None else int(x)


def rng(vals):
    vals = [v for v in vals if v is not None]
    return '--' if not vals else f'{min(vals):.3f} / {st.median(vals):.3f} / {max(vals):.3f}'


def main():
    tq = HERE.parent / 'truthband' / 'cellQ.csv'
    rq = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / 'results/runs_local/supp13/radius_rate_trials.csv'
    truth = [r for r in csv.DictReader(open(tq, encoding='utf-8')) if not r.get('note')]
    rate = {r['trial_id']: r for r in csv.DictReader(open(rq, encoding='utf-8'))} if rq.exists() else {}
    groups = defaultdict(list)
    for r in truth:
        groups[(r['baseline'], r['confidence'] or '-')].append(r)
    print('## 1. 참값 최근접 · 따름정리 5 가정(참값 띠)\n')
    print('| 기준선 | 신뢰도 | 시행 | 참값 최근접 최소/중앙/최대 [m] | r_min 침범 | 참값 띠 진입 | H7 | H8 | 둘 다 | 결론 성립 '
          '| 이론 하한 − 참값 최근접 최대 [m] | ε 최대 | ē 최대 |')
    print('|---|---|---|---|---|---|---|---|---|---|---|---|---|')
    for (bl, conf), rows in sorted(groups.items()):
        d = [f(r['min_dist_truth']) for r in rows]
        tb = [r for r in rows if i(r.get('entered_band_tb')) == 1]
        both = [r for r in tb if i(r.get('h7_tb')) == 1 and i(r.get('h8_tb')) == 1]
        held = sum(1 for r in both if i(r.get('bound_held_tb')) == 1)
        gap = [f(r['bound_tb']) - f(r['min_dist_truth']) for r in rows
               if f(r.get('bound_tb')) is not None and f(r.get('min_dist_truth')) is not None]
        print(f"| {bl} | {conf} | {len(rows)} | {rng(d)} | {sum(1 for v in d if v is not None and v < R_MIN)}/{len(rows)} "
              f"| {len(tb)} | {sum(1 for r in tb if i(r.get('h7_tb')) == 1)}/{len(tb)} "
              f"| {sum(1 for r in tb if i(r.get('h8_tb')) == 1)}/{len(tb)} | {len(both)} | {held}/{len(both)} "
              f"| {'--' if not gap else format(max(gap), '.3f')} "
              f"| {max((f(r.get('eps_tb')) or 0) for r in rows):.3f} | {max([f(r.get('e_bar_tb')) or 0 for r in tb] or [0]):.3f} |")
    if not rate:
        return
    print('\n## 2. 반경 변화율 보정(B2, /tier1/radius_rate)\n')
    print('| 신뢰도 | 시행 | 보정 전 ṙ < 0 시각 (합) | 보정 작동 시각 (합) | 만료 | 보정 최대 [m/s] | 순서 · κ 위반 '
          '| r 가 r_min 에 닿은 시각 [s] | 참값 최근접 시각 [s] | 최근접이 r_min 도달 뒤 | 보정 시각의 참값 거리 최소 [m] '
          '| 반경 넓어짐 시각 중 참값이 집행 반경 안 (시행 수) |')
    print('|---|---|---|---|---|---|---|---|---|---|---|---|')
    by = defaultdict(list)
    for r in rate.values():
        by[r['profile']].append(r)
    for prof, rows in sorted(by.items()):
        s = lambda k: sum(i(r.get(k)) or 0 for r in rows)  # noqa: E731
        after = [r for r in rows if f(r.get('t_r_at_min')) is not None and f(r.get('t_d_truth_min')) is not None]
        print(f"| {prof} | {len(rows)} | {s('n_raw_negative')} | {s('n_corrected')} | {s('n_expired')} "
              f"| {max(f(r.get('max_correction')) or 0 for r in rows):.3f} | {s('n_violation_order')} · {s('n_violation_kappa')} "
              f"| {rng([f(r.get('t_r_at_min')) for r in rows])} | {rng([f(r.get('t_d_truth_min')) for r in rows])} "
              f"| {sum(1 for r in after if f(r['t_d_truth_min']) >= f(r['t_r_at_min']))}/{len(after)} "
              f"| {rng([f(r.get('d_truth_min_at_correction')) for r in rows])} "
              f"| {s('n_widen_inside_enf')} ({sum(1 for r in rows if (i(r.get('n_widen_inside_enf')) or 0) > 0)}) |")


if __name__ == '__main__':
    main()
