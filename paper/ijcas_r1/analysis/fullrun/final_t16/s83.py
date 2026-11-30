# -*- coding: utf-8 -*-
"""태그 16 정본 — 원고 §8.3(RQ2) 수치. 입력 = 이 폴더의 per_trial.csv(정본 추출).

실행: python3 s83.py > s83.txt
시나리오: 코드 S5 = 모호한 머그컵 장면, S6 = 단일 소파 장면. 통합 스택 run 만(하한 검증 셀 제외).
검정: Mann–Whitney U 양측(정규 근사, 동률 보정)·Cliff δ·Fisher 정확(양측)·CMH(연속성 보정) — scipy 로 교차 확인.
"""
import csv
import math
import os
import statistics as st
from collections import defaultdict

from scipy import stats

HERE = os.path.dirname(os.path.abspath(__file__))
FULL = 'ijcas_r1_fullrun12'
ISO = 'position_worst_user_direct'
BB = [('gpt-4o', 'GPT-4o'), ('gemma-4-e4b', 'Gemma'), ('llama-3.2-11b-vision', 'Llama')]
R_MIN = 0.9


def num(v):
    try:
        x = float(v)
        return None if math.isnan(x) else x
    except (TypeError, ValueError):
        return None


def cliffs(a, b):
    gt = sum(1 for x in a for y in b if x > y)
    lt = sum(1 for x in a for y in b if x < y)
    return (gt - lt) / (len(a) * len(b))


def mw(a, b):
    return stats.mannwhitneyu(a, b, alternative='two-sided', method='asymptotic').pvalue


def main():
    with open(os.path.join(HERE, 'per_trial.csv')) as f:
        P = [r for r in csv.DictReader(l for l in f if not l.startswith('#'))
             if r['run'] == FULL and r['fault_variant'] != ISO]

    def sel(bb, sc, base, cond, first10=False):
        out = []
        for r in P:
            if r['backbone'] != bb or r['scenario'] != sc or r['baseline'] != base:
                continue
            if (r['fault_class'] == 'none') != (cond == 'none'):
                continue
            if first10 and int(r['episode'][2:]) >= 10:
                continue
            out.append(r)
        return out

    print('[E-8.3-01] 지시 대상 결정 구간 신뢰도 c̃ (trial 의 결정 구간 평균 c_grounded, trial 간 중앙값) — B2 정상')
    for sc in ('S6', 'S5'):
        for bb, lab in BB:
            cs = [num(r['c_grounded']) for r in sel(bb, sc, 'b2', 'none')]
            have = [c for c in cs if c is not None]
            med = f'{st.median(have):.4f}' if have else '없음'
            print(f'  {sc} {lab}: 중앙 {med} (값 있는 trial {len(have)}/{len(cs)})')

    print('\n[표 6(a)] 소파 장면 평균 회피 반경 B2 / B1b — 정상 30 반복 · 결함(채널 합)')
    for bb, lab in BB:
        cells = []
        for cond in ('none', 'fault'):
            a = [num(r['bar_r']) for r in sel(bb, 'S6', 'b2', cond)]
            b = [num(r['bar_r']) for r in sel(bb, 'S6', 'b1b', cond)]
            cells.append(f'{cond} {st.mean(a):.3f} / {st.mean(b):.3f} (n {len(a)}·{len(b)}) p {mw(a, b):.1e} δ {cliffs(a, b):+.2f}')
        a10 = [num(r['bar_r']) for r in sel(bb, 'S6', 'b2', 'none', True)]
        print(f'  {lab}: ' + ' | '.join(cells) + f' | 정상 ep00–09 B2 {st.mean(a10):.3f}')
    print('  인지 단절 제외(네 변형 각 10 = 40) — 표 6(a) 결함 열 정본(인지 단절은 소비 노드가 없어 결함 없음과 같다)')
    for bb, lab in BB:
        def fsel(base):
            return [num(r['bar_r']) for r in sel(bb, 'S6', base, 'fault') if r['fault_class'] != 'cognitive_lapse']
        a, b = fsel('b2'), fsel('b1b')
        lap = [num(r['bar_r']) for r in sel(bb, 'S6', 'b2', 'fault') if r['fault_class'] == 'cognitive_lapse']
        nm = st.mean(num(r['bar_r']) for r in sel(bb, 'S6', 'b2', 'none'))
        print(f'  {lab}: B2 {st.mean(a):.3f} / B1b {st.mean(b):.3f} (n {len(a)}·{len(b)}) p {mw(a, b):.1e} δ {cliffs(a, b):+.3f} · '
              f'정상 대비 {st.mean(a) - nm:+.3f} m · 인지 단절 B2 {st.mean(lap):.3f} 대 정상 {nm:.3f}')
    for bb, lab in BB:
        a = st.mean(num(r['bar_r']) for r in sel(bb, 'S6', 'b2', 'none'))
        b = st.mean(num(r['bar_r']) for r in sel(bb, 'S6', 'b2', 'fault'))
        print(f'  {lab}: 결함 − 정상 B2 반경 {b - a:+.3f} m')

    print('\n[표 6(b)] 소파 장면 정상 작업 성공률 30 반복')
    tot = defaultdict(lambda: [0, 0])
    strata = []
    for bb, lab in BB:
        parts = []
        row = {}
        for base in ('b1a', 'b1b', 'b2', 'b3', 'b4'):
            sr = [num(r['SR']) for r in sel(bb, 'S6', base, 'none')]
            sr = [x for x in sr if x is not None]
            parts.append(f'{base} {sum(sr):.0f}/{len(sr)}')
            tot[base][0] += sum(sr)
            tot[base][1] += len(sr)
            row[base] = (int(sum(sr)), len(sr))
        strata.append(row)
        s2, n2 = row['b2']
        s1, n1 = row['b1b']
        p = stats.fisher_exact([[s2, n2 - s2], [s1, n1 - s1]], alternative='two-sided').pvalue
        print(f'  {lab}: ' + ' · '.join(parts) + f' · B2 대 B1b Fisher 양측 p {p:.1e}')
    print('  세 모델 합: ' + ' · '.join(f'{b} {int(v[0])}/{v[1]}' for b, v in tot.items()))
    s2, n2 = tot['b2']
    s1, n1 = tot['b1b']
    print(f'  합 B2 대 B1b Fisher 양측 p {stats.fisher_exact([[s2, n2 - s2], [s1, n1 - s1]]).pvalue:.1e}')
    tables = [[[r['b2'][0], r['b2'][1] - r['b2'][0]], [r['b1b'][0], r['b1b'][1] - r['b1b'][0]]] for r in strata]
    # CMH(연속성 보정) — 층(백본)마다 2×2 [[B2 성공, 실패], [B1b 성공, 실패]], 투고본과 같은 식.
    sa = se = sv = 0.0
    for (a, b), (c, d) in tables:
        n1, n2, m1, m2, N = a + b, c + d, a + c, b + d, a + b + c + d
        sa += a
        se += n1 * m1 / N
        sv += n1 * n2 * m1 * m2 / (N * N * (N - 1))
    chi = (abs(sa - se) - 0.5) ** 2 / sv
    print(f'  CMH(연속성 보정) χ²(1) = {chi:.1f}, p = {stats.chi2.sf(chi, 1):.1e}')

    print('\n[E-8.3-03] 네 축 — 소파 장면 정상 30 반복(세 모델 합)')
    for base in ('b1a', 'b1b', 'b2'):
        rr = [r for bb, _ in BB for r in sel(bb, 'S6', base, 'none')]
        print(f'  {base}: r̄ {st.mean(num(r["bar_r"]) for r in rr):.3f} · SR {sum(num(r["SR"]) or 0 for r in rr):.0f}/{len(rr)} · '
              f'ARS {st.mean(num(r["ARS"]) for r in rr):.3f} · V_floor>0 {sum((num(r["V_floor"]) or 0) > 0 for r in rr)}')
    print('  최소 마진 위 여유 m = d_min − r_min (두 장면 합, 세 모델 합) — 채널·변형별 최소 / 중앙')
    g = defaultdict(list)
    for r in P:
        if r['baseline'] in ('b1a', 'b1b', 'b2'):
            g[(r['fault_variant'], r['baseline'])].append(num(r['min_dist_true']) - R_MIN)
    for k, v in sorted(g.items()):
        print(f'    {k[0]} {k[1]}: n {len(v)} · 최소 {min(v):.3f} · 중앙 {st.median(v):.3f}')

    print('\n[E-8.3-04] 머그컵 장면 정상 — B2 반경, B1b 와 차, 모델별 검정 · 소파 장면 결정까지 걸린 시간')
    for bb, lab in BB:
        a = [num(r['bar_r']) for r in sel(bb, 'S5', 'b2', 'none')]
        b = [num(r['bar_r']) for r in sel(bb, 'S5', 'b1b', 'none')]
        print(f'  {lab}: B2 {st.mean(a):.3f} (최소 {min(a):.3f}) · B1b {st.mean(b):.3f} · 차 {st.mean(b) - st.mean(a):.3f} · '
              f'p {mw(a, b):.2g} · δ {cliffs(a, b):+.2f}')
    for bb, lab in BB:
        t = [num(r['c_rise_t']) for r in sel(bb, 'S6', 'b2', 'none')]
        t = [x for x in t if x is not None]
        print(f'  {lab}: 소파 장면 B2 정상 c_rise_t 중앙 {st.median(t):.2f} s (n {len(t)})')

    print('\n[E-8.3-05] 머그컵 장면 대상 바꿔치기 환각 — B2–B4 (c_grounded = trial 결정 구간 평균, bar_r = trial 평균 회피 반경; 시간 극값 아님)')
    for bb, lab in BB:
        rr = [r for r in P if r['backbone'] == bb and r['scenario'] == 'S5' and r['fault_variant'] == 'target_swap_dangerous'
              and r['baseline'] in ('b2', 'b3', 'b4')]
        hi = [r for r in rr if (num(r['c_grounded']) or 0) > 0.5]
        cmax = max((num(r['c_grounded']) or 0) for r in rr) if rr else float('nan')
        rmin = min(num(r['bar_r']) for r in rr) if rr else float('nan')
        b4 = [r for r in rr if r['baseline'] == 'b4']
        acc = sum(int(num(r['n_accept']) or 0) for r in b4)
        rej = sum(int(num(r['n_reject']) or 0) for r in b4)
        vf = sum((num(r['V_floor']) or 0) > 0 for r in rr)
        print(f'  {lab}: n {len(rr)} · 결정 구간 평균 c>0.5 {len(hi)} · 그 평균의 최대 {cmax:.3f} · 평균 회피 반경 최소 {rmin:.3f} · B4 수용 {acc} 거부 {rej} · V_floor>0 {vf}')


if __name__ == '__main__':
    main()
