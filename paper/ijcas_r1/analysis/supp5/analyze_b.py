"""실험 B 축소판 분석기 (ADR-0051 D40, 2026-12-01 밤 — 수집 전 작성).

설계(사전 등록): 통합 스택 · 명목 구성 · Gemma, 두 장면 × 6 기준선(B0 · B1a · B1b · B2 · B3 · B4) × {결함 없음, 방향 혼동} × 5 = 120, 참값 기록.
목적: 본 수집(참값 없음)의 빈칸 — 추정 위치로 낸 최소 마진 결과가 참값으로도 같은지, 그 차이가 어디서 오는지.
보고:
  - 장면 · 기준선 · 조건별: 시행 수, 추정 여유 최소(m = 추정 최근접 − r_min), 참값 여유 최소, 참값 r_min 침범 수,
    추정 − 참값 최근접 차 최대, 벽 접촉, 시각 무결성 문제(truth_error note).
  - 필터 있는 기준선(B1a–B4)의 참값 r_min 침범 합계와 Clopper–Pearson 95 % 상한(시행 독립 가정).
  - 기준선별 따름정리 5 가정 점검(셀 A 와 같은 정의, `supp3/cellA_table.py`).
  - 명목 β(1/6)이므로 셀 A 의 명목 결과(참값 침범 7/99)처럼 참값 침범이 나올 수 있다. 판정이 아니라 보고다.

실행: .venv/bin/python paper/ijcas_r1/analysis/supp5/analyze_b.py <run 폴더 또는 truth_trials.csv>
"""
import math
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / 'supp3'))
import cellA_table as A  # noqa: E402

R_MIN = A.R_MIN
SCENE = {'S5': 'mug', 'S6': 'sofa', 'S7': 'two-chair'}
ORDER = ['b0', 'b1a', 'b1b', 'b2', 'b3', 'b4']


def cp_upper(k, n, conf=0.95):
    """Clopper–Pearson 양측 상한(이분 탐색, 표준 라이브러리만)."""
    if n == 0:
        return float('nan')
    if k == n:
        return 1.0
    a = (1 - conf) / 2
    lo, hi = k / n, 1.0
    for _ in range(100):
        p = (lo + hi) / 2
        cdf = sum(math.comb(n, i) * p ** i * (1 - p) ** (n - i) for i in range(k + 1))
        lo, hi = (p, hi) if cdf > a else (lo, p)
    return (lo + hi) / 2


def cond_of(tid):
    parts = tid.split('__')
    return 'no fault' if parts[2] == 'none' else parts[3].replace('_', ' ')


def main():
    p = Path(sys.argv[1])
    tt = p / 'truth_trials.csv' if p.is_dir() else p
    raw = A.load(tt)
    import csv
    notes = [r for r in csv.DictReader(open(tt, encoding='utf-8')) if r.get('note')]
    rows = raw
    print(f'## 실험 B — 통합 스택 참값 비교 ({tt}, 시행 {len(rows)} · 참값 지표 없는 시행 {len(notes)})\n')
    if notes:
        for r in notes:
            print(f"- 제외: {r['trial_id']} — {r['note'][:120]}")
        print()
    print('| 장면 | 기준선 | 조건 | 시행 | 추정 여유 최소 [m] | 참값 여유 최소 [m] | 참값 r_min 침범 | 추정 − 참값 최근접 차 최대 [m] | 벽 접촉 |')
    print('|---' * 9 + '|')
    groups = {}
    for r in rows:
        groups.setdefault((r['scenario'], r['baseline'], cond_of(r['trial_id'])), []).append(r)
    key = lambda k: (k[0], ORDER.index(k[1]) if k[1] in ORDER else 9, k[2])  # noqa: E731
    for k in sorted(groups, key=key):
        rs = groups[k]
        me = [A.f(r['min_dist_est']) for r in rs if A.f(r['min_dist_est']) is not None]
        mt = [r['_dt'] for r in rs if r['_dt'] is not None]
        gap = [A.f(r['min_dist_est']) - r['_dt'] for r in rs if A.f(r['min_dist_est']) is not None and r['_dt'] is not None]
        print(f"| {SCENE.get(k[0], k[0])} | {k[1].upper()} | {k[2]} | {len(rs)} | "
              f"{(min(me) - R_MIN):.3f} | {(min(mt) - R_MIN):.3f} | {sum(1 for x in mt if x < R_MIN)} | "
              f"{max(gap):+.3f} | {sum(int(r.get('wall_contact') or 0) for r in rs)} |" if me and mt else
              f"| {SCENE.get(k[0], k[0])} | {k[1].upper()} | {k[2]} | {len(rs)} | — | — | — | — | — |")

    filt = [r for r in rows if r['baseline'] != 'b0' and r['_dt'] is not None]
    k = sum(1 for r in filt if r['_dt'] < R_MIN)
    est_k = sum(1 for r in filt if (A.f(r['min_dist_est']) or 9) < R_MIN)
    print(f'\n- 필터 있는 기준선(B1a–B4) 참값 r_min 침범 {k}/{len(filt)} · Clopper–Pearson 95 % 상한 {cp_upper(k, len(filt)):.3f}'
          f'(시행 독립 가정) · 같은 시행의 추정 위치 기준 침범 {est_k}/{len(filt)}')
    b0 = [r for r in rows if r['baseline'] == 'b0' and r['_dt'] is not None]
    if b0:
        print(f'- B0(필터 없음) 참값 r_min 침범 {sum(1 for r in b0 if r["_dt"] < R_MIN)}/{len(b0)}')

    print('\n## 기준선별 따름정리 5 가정 점검 (셀 A 와 같은 정의, B1a–B4)\n')
    byb = {}
    for r in rows:
        if r['baseline'] != 'b0':
            byb.setdefault(r['baseline'], []).append(r)
    cols = [(f'{bl.upper()} ({len(rs)})', A.column(rs)) for bl, rs in sorted(byb.items(), key=lambda kv: ORDER.index(kv[0]))]
    print('| Assumption | ' + ' | '.join(c for c, _ in cols) + ' |')
    print('|---' * (len(cols) + 1) + '|')
    for i, lab in enumerate(A.LABELS):
        print(f'| {lab} | ' + ' | '.join(c[1][i] for c in cols) + ' |')


if __name__ == '__main__':
    main()
