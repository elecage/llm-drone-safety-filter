"""ESM 보조 셀 참값 표 초안 — 셀(장면 · 기준선 · 사용자 수준)별 (ADR-0051 D35 결과, 기록부 A-ESM-T-truth). 표준 라이브러리만.

사용: python3 truth_table.py results/truth_trials.csv > results/esm_truth_table.md
열: 시행(분석 가능) · 실측 ε 중앙/최대 [m] · 추정 오차 띠 최대의 최대 [m] · 띠 안 ē 최대 [m/s] · 후퇴 · 버퍼 조건 성립 수 ·
벽 접촉 · 추정 최근접 최소 · 참값 최근접 최소 [m] · 참값 침범(< r_min 0.9 m) 수.
"""
import csv
import statistics as st
import sys
from collections import defaultdict

R_MIN = 0.9
SCENE = {'S5': 'mug', 'S6': 'sofa'}
BASE = {'b1a': 'B1a', 'b2': 'B2 ($c = 1$)'}
LEVEL = {'none': 'stationary', 'A05': '0.05 m/s', 'A10': '0.10 m/s'}


def f(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def main() -> None:
    rows = list(csv.DictReader(open(sys.argv[1], encoding='utf-8')))
    cells = defaultdict(list)
    for r in rows:
        if r.get('note'):
            continue
        cells[(r['level'], r['scenario'], r['baseline'])].append(r)
    order = [(lv, s, b) for lv in ('none', 'A05', 'A10') for s in ('S5', 'S6') for b in ('b1a', 'b2')]
    print('| User | Scene | Baseline | Trials | $\\varepsilon$ median / max [m] | Estimate error max [m] | '
          '$\\bar e$ max [m/s] | Retreat cond. | Buffer cond. | Wall contact | Closest, estimate [m] | '
          'Closest, ground truth [m] | Below $r_\\text{min}$ |')
    print('|' + '---|' * 13)
    tot = defaultdict(int)
    for k in order:
        rs = cells.get(k, [])
        if not rs:
            continue
        eps = [f(r['eps_measured']) for r in rs if f(r['eps_measured']) is not None]
        ret = sum(f(r['e_max_R3']) <= f(r['allowed_retreat']) for r in rs
                  if f(r['e_max_R3']) is not None and f(r['allowed_retreat']) is not None)
        buf = sum(f(r['e_max_R3']) <= f(r['allowed_buffer']) for r in rs
                  if f(r['e_max_R3']) is not None and f(r['allowed_buffer']) is not None)
        n_eps = len(eps)
        wall = sum(int(r['wall_contact'] or 0) for r in rs)
        below = sum(f(r['min_dist_truth']) < R_MIN for r in rs if f(r['min_dist_truth']) is not None)
        for key, v in (('n', len(rs)), ('ret', ret), ('buf', buf), ('n_eps', n_eps), ('wall', wall), ('below', below)):
            tot[key] += v
        print(f"| {LEVEL[k[0]]} | {SCENE[k[1]]} | {BASE[k[2]]} | {len(rs)} | "
              f"{st.median(eps):.3f} / {max(eps):.3f} | {max(f(r['est_band_max']) for r in rs):.3f} | "
              f"{max(f(r['e_max_R3']) for r in rs):.2f} | {ret}/{n_eps} | {buf}/{n_eps} | {wall}/{len(rs)} | "
              f"{min(f(r['min_dist_est']) for r in rs):.3f} | {min(f(r['min_dist_truth']) for r in rs):.3f} | "
              f"{below}/{len(rs)} |")
    print(f"| all | | | {tot['n']} | | | | {tot['ret']}/{tot['n_eps']} | {tot['buf']}/{tot['n_eps']} | "
          f"{tot['wall']}/{tot['n']} | | | {tot['below']}/{tot['n']} |")


if __name__ == '__main__':
    main()
