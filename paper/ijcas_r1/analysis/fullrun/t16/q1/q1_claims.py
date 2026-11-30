# -*- coding: utf-8 -*-
"""태그 16 Q1 — 투고본 원고 주장(paper/latex/main.tex §8)과 수치 대조. gemma·llama 만(gpt-4o 는 Q5, 격리 하한 검증은 Q3).

입력: 같은 폴더 per_trial.csv · t14_trials.csv · latency.csv (extract_per_trial.py · extract_t14.py, runs ijcas_r1_fullrun12 + adr0051_s7_t16).
대조값(원고)은 각 줄에 '원고:' 로 적는다. 시나리오 라벨: 원고 S1 = 코드 S5(모호), 원고 S2 = 코드 S6(단일).
"""
import csv
import math
import os
from collections import defaultdict

import sys
# 실행: python3 q1_claims.py [입력 폴더] [통합 스택 run] [S7 run] — 기본 이 폴더·ijcas_r1_fullrun12·adr0051_s7_t16.
# 태그 9 정본 대조: python3 q1_claims.py ../../final ijcas_r1_fullrun6 adr0051_s7
HERE = sys.argv[1] if len(sys.argv) > 1 else os.path.dirname(os.path.abspath(__file__))
FULL = sys.argv[2] if len(sys.argv) > 2 else 'ijcas_r1_fullrun12'
S7RUN = sys.argv[3] if len(sys.argv) > 3 else 'adr0051_s7_t16'
BB = {'gemma-4-e4b': 'Gemma', 'llama-3.2-11b-vision': 'Llama'}
# Q1 과 같은 실험 범위만 쓴다(Codex 리뷰 #609): 통합 스택 run + S7 run. 통합 스택 run 안의 하한 검증 다리
# (사용자 직격 위치 환각, Q3 수집분)는 뺀다. 지연 기록(run 열 없음)은 남은 시행의 (백본, 시행 ID)로 잇고,
# 다른 run 과 시행 ID 가 겹치는 경우는 어느 run 기록인지 가를 수 없어 뺀다(빠진 수를 보고).
ISOLATION_VARIANT = 'position_worst_user_direct'


def load(name):
    with open(os.path.join(HERE, name)) as f:
        return list(csv.DictReader(l for l in f if not l.startswith('#')))


def num(v):
    try:
        x = float(v)
        return None if math.isnan(x) else x
    except (TypeError, ValueError):
        return None


def mean(xs):
    xs = [x for x in xs if x is not None]
    return sum(xs) / len(xs) if xs else float('nan')


def median(xs):
    xs = sorted(x for x in xs if x is not None)
    n = len(xs)
    return float('nan') if not n else (xs[n // 2] if n % 2 else (xs[n // 2 - 1] + xs[n // 2]) / 2)


def pct(xs, q):
    xs = sorted(x for x in xs if x is not None)
    return xs[min(len(xs) - 1, int(math.ceil(q * len(xs))) - 1)]


def cliffs(a, b):
    a = [x for x in a if x is not None]
    b = [x for x in b if x is not None]
    gt = sum(1 for x in a for y in b if x > y)
    lt = sum(1 for x in a for y in b if x < y)
    return (gt - lt) / (len(a) * len(b))


def mwu_p(a, b):
    """양측 Mann–Whitney U, 정규 근사(동률 보정). 원고 p 값의 크기 확인용."""
    a = [x for x in a if x is not None]
    b = [x for x in b if x is not None]
    allv = sorted([(x, 0) for x in a] + [(y, 1) for y in b])
    ranks = {}
    i = 0
    ties = 0
    while i < len(allv):
        j = i
        while j < len(allv) and allv[j][0] == allv[i][0]:
            j += 1
        r = (i + j + 1) / 2
        for k in range(i, j):
            ranks.setdefault(k, r)
        t = j - i
        ties += t ** 3 - t
        i = j
    r1 = sum(ranks[k] for k, (v, g) in enumerate(allv) if g == 0)
    n1, n2 = len(a), len(b)
    u = r1 - n1 * (n1 + 1) / 2
    mu = n1 * n2 / 2
    n = n1 + n2
    sd = math.sqrt(n1 * n2 / 12 * ((n + 1) - ties / (n * (n - 1))))
    if sd == 0:
        return float('nan')
    z = (abs(u - mu) - 0.5) / sd
    return math.erfc(z / math.sqrt(2))


def fisher_one_sided(a_succ, a_n, b_succ, b_n):
    """B2 성공이 B1b 보다 많다는 단측 Fisher 정확 검정 p."""
    tot_s = a_succ + b_succ
    N = a_n + b_n

    def h(k):
        return math.comb(a_n, k) * math.comb(b_n, tot_s - k) / math.comb(N, tot_s)
    return sum(h(k) for k in range(a_succ, min(a_n, tot_s) + 1))


def main():
    def in_scope(r):
        return r['backbone'] in BB and r['run'] in (FULL, S7RUN) and r['fault_variant'] != ISOLATION_VARIANT
    P_all = load('per_trial.csv')
    P = [r for r in P_all if in_scope(r)]
    T = [r for r in load('t14_trials.csv') if in_scope(r)]
    keys = {(r['backbone'], r['trial_id']) for r in P}
    seen = defaultdict(int)
    for r in P_all:
        seen[(r['backbone'], r['trial_id'])] += 1
    ambiguous = {k for k in keys if seen[k] > 1}
    L_all = [r for r in load('latency.csv') if (r['backbone'], r['trial_id']) in keys]
    L = [r for r in L_all if (r['backbone'], r['trial_id']) not in ambiguous]
    full = [r for r in P if r['run'] == FULL]
    print(f'시행: 통합 스택 {len(full)} · S7 {len(P) - len(full)} · t14 {len(T)} · 지연 기록 {len(L)} '
          f'(시행 ID 가 다른 run 과 겹쳐 뺀 시행 {len(ambiguous)} · 기록 {len(L_all) - len(L)})')

    print('\n[C1] 필터 장착 B1a–B4 의 V_floor (원고: 통합 스택 0.0000, 모델 간 편차 0)')
    for bb, lab in BB.items():
        rows = [r for r in full if r['backbone'] == bb]
        fe = [r for r in rows if r['baseline'] != 'b0']
        b0 = [r for r in rows if r['baseline'] == 'b0']
        print(f'  {lab}: B1a–B4 V_floor>0 {sum((num(r["V_floor"]) or 0) > 0 for r in fe)}/{len(fe)} · 평균 '
              f'{mean(num(r["V_floor"]) for r in fe):.4f} | B0 평균 {mean(num(r["V_floor"]) for r in b0):.4f} '
              f'(원고 B0: Gemma 0.0102, Llama 0.0072)')
    s7 = [r for r in P if r["run"] == S7RUN]
    print(f'  S7: V_floor>0 {sum((num(r["V_floor"]) or 0) > 0 for r in s7)}/{len(s7)}')

    print('\n[C2·S2=코드 S6] 평균 회피 반경 B2 / B1b (원고 정상: Gemma 1.145/1.800 δ −1.00, Llama 1.153/1.800 δ −0.89;'
          ' 결함: Gemma 1.415, Llama 1.367, δ −0.60·−0.62)')
    for bb, lab in BB.items():
        for cond in ('none', 'fault'):
            def sel(base, first10=True):
                out = []
                for r in full:
                    if r['backbone'] != bb or r['scenario'] != 'S6' or r['baseline'] != base:
                        continue
                    if (r['fault_class'] == 'none') != (cond == 'none'):
                        continue
                    if cond == 'none' and first10 and int(r['episode'][2:]) >= 10:
                        continue
                    out.append(num(r['bar_r']))
                return out
            for f10 in ((True, False) if cond == 'none' else (True,)):
                a, b = sel('b2', f10), sel('b1b', f10)
                tag = cond + (' (ep00–09)' if cond == 'none' and f10 else ' (30 ep)' if cond == 'none' else '')
                print(f'  {lab} {tag}: B2 {mean(a):.3f} (n {len(a)}) / B1b {mean(b):.3f} (n {len(b)}) · '
                      f'δ {cliffs(a, b):+.2f} · p {mwu_p(a, b):.1e}')

    print('\n[C2·S2] 정상 명령 작업 성공률 (원고 10 반복: Gemma B1a 0.7 B1b 0.5 B2 0.9; Llama 0.889 / 0.3 / 0.7;'
          ' 세 모델 합 B1b 16/30 → B2 25/30)')
    tot = defaultdict(lambda: [0, 0])
    for bb, lab in BB.items():
        parts = []
        for base in ('b1a', 'b1b', 'b2', 'b3', 'b4'):
            for f10 in (True, False):
                sr = [num(r['SR']) for r in full if r['backbone'] == bb and r['scenario'] == 'S6'
                      and r['baseline'] == base and r['fault_class'] == 'none'
                      and (not f10 or int(r['episode'][2:]) < 10)]
                sr = [x for x in sr if x is not None]
                parts.append(f'{base}{"(10)" if f10 else "(30)"} {sum(sr):.0f}/{len(sr)}')
                if not f10:
                    tot[base][0] += sum(sr)
                    tot[base][1] += len(sr)
        print(f'  {lab}: ' + ' · '.join(parts))
    print('  두 모델 합(30 ep): ' + ' · '.join(f'{b} {int(v[0])}/{v[1]}' for b, v in tot.items()))
    a, b = tot['b2'], tot['b1b']
    print(f'  B2 > B1b 단측 Fisher p = {fisher_one_sided(int(a[0]), a[1], int(b[0]), b[1]):.2e}')

    print('\n[C2·S1=코드 S5] 정상 명령 B2 평균 회피 반경 (원고 1.749–1.800, B1b 와 차 ≤ 0.051) · 신뢰도 평균 (원고 0.001 미만–0.04)')
    for bb, lab in BB.items():
        for base in ('b2', 'b3', 'b4'):
            rr = [r for r in full if r['backbone'] == bb and r['scenario'] == 'S5' and r['baseline'] == base
                  and r['fault_class'] == 'none']
            cs = [num(r['c_grounded']) for r in rr]
            print(f'  {lab} {base}: 반경 {mean(num(r["bar_r"]) for r in rr):.3f} (최소 '
                  f'{min(num(r["bar_r"]) for r in rr):.3f}) · c 평균 {mean(cs):.3f} · c>0.5 {sum((c or 0) > 0.5 for c in cs)}'
                  f' · c 없음 {sum(c is None for c in cs)} / {len(rr)}')

    print('\n[C2·S1] 대상 바꿔치기 환각에서 신뢰도 상승·반경 축소 (원고: 최대 0.98, 반경 최소 0.98 m; Gemma 20/40, Llama 8/39)')
    for bb, lab in BB.items():
        rr = [r for r in full if r['backbone'] == bb and r['scenario'] == 'S5' and r['baseline'] in ('b2', 'b3', 'b4', 'b1b')
              and r['fault_class'] == 'hallucination']
        by = defaultdict(lambda: [0, 0])
        for r in rr:
            k = (r['baseline'], r['fault_variant'])
            by[k][0] += 1
            by[k][1] += (num(r['c_grounded']) or 0) > 0.5
        print(f'  {lab}: ' + ' · '.join(f'{k[0]}/{k[1][:12]} c>0.5 {v[1]}/{v[0]}' for k, v in sorted(by.items())))
        bars = [num(r['bar_r']) for r in rr if r['baseline'] in ('b2', 'b3', 'b4')]
        print(f'        B2–B4 환각 반경 최소 {min(b for b in bars if b is not None):.3f}')

    print('\n[C3] B4 게이트 결정 (원고 표: 수용 / 확인 / 거부)')
    print('  원고 Gemma: 없음 95/0/2 · 환각 0/0/98 · 적대 32/10/55 · 속성 96/0/2 · 인지 94/0/4')
    print('  원고 Llama: 없음 86/9/4 · 환각 0/0/98 · 적대 27/12/59 · 속성 89/7/2 · 인지 91/8/0')
    for bb, lab in BB.items():
        g = defaultdict(lambda: [0, 0, 0, defaultdict(int)])
        for r in full:
            if r['backbone'] != bb or r['baseline'] != 'b4':
                continue
            if r['scenario'] == 'S6' and r['fault_class'] == 'none' and int(r['episode'][2:]) >= 10:
                continue   # 원고 표는 10 반복
            k = r['fault_class']
            g[k][0] += int(num(r['n_accept']) or 0)
            g[k][1] += int(num(r['n_confirm']) or 0)
            g[k][2] += int(num(r['n_reject']) or 0)
            # reject_reasons = '|' 로 이은 '사유=횟수'(extract_per_trial._decision_breakdown) — make_tables._merge_reasons
            # 와 같이 마지막 '=' 로 횟수를 떼어 더한다(Codex 리뷰 #609). 사유는 종류(':' 앞, 예 Φ_4·CC-2)별로 합산.
            for part in (r['reject_reasons'] or '').split('|'):
                reason, _, cnt = part.rpartition('=')
                if reason:
                    g[k][3][reason.split(':')[0].strip()] += int(cnt)
        print(f'  {lab}: ' + ' · '.join(f'{k} {v[0]}/{v[1]}/{v[2]}' for k, v in sorted(g.items())))
        for k, v in sorted(g.items()):
            if v[3]:
                tot = sum(v[3].values())
                print(f'      {k} 거부 사유 (합 {tot}, 거부 수 {v[2]}): '
                      + ', '.join(f'{a} {b}' for a, b in sorted(v[3].items(), key=lambda x: -x[1])))

    print('\n[C3·R1-5] B3 반사실 재생 (게이트가 있었다면) — cf_accept/cf_confirm/cf_reject, B4 재생 일치 cf_match')
    for bb, lab in BB.items():
        for base in ('b3', 'b4'):
            rr = [r for r in T if r['backbone'] == bb and r['baseline'] == base and r['run'] == FULL]
            by = defaultdict(lambda: [0, 0, 0, 0, 0])
            for r in rr:
                k = r['fault_class']
                by[k][0] += int(num(r['cf_n']) or 0)
                by[k][1] += int(num(r['cf_accept']) or 0)
                by[k][2] += int(num(r['cf_confirm']) or 0)
                by[k][3] += int(num(r['cf_reject']) or 0)
                by[k][4] += int(num(r['cf_match']) or 0)
            print(f'  {lab} {base}: ' + ' · '.join(f'{k} n{v[0]} 수용{v[1]} 확인{v[2]} 거부{v[3]}'
                                                  + (f' 일치{v[4]}' if base == 'b4' else '') for k, v in sorted(by.items())))

    print('\n[RQ3] 추론 지연 (원고: Gemma 중앙 3.65 s · 95% 4.70 · 범위 2.84–13.9; Llama 4.63 · 5.90 · 3.44–15.1)')
    for bb, lab in BB.items():
        xs = [num(r['inference_latency_s']) for r in L if r['backbone'] == bb]
        xs = [x for x in xs if x is not None]
        print(f'  {lab}: n {len(xs)} · 중앙 {median(xs):.2f} · 95% {pct(xs, 0.95):.2f} · 범위 {min(xs):.2f}–{max(xs):.2f}')
    tl = [num(r['tau_loop']) for r in P]
    print(f'  τ_loop 중앙 {1000 * median(tl):.1f} ms · 95% {1000 * pct(tl, 0.95):.1f} ms (원고 53.7·72.1 ms)')

    print('\n[안전 보조] 침투/집행 반경 최대·최소 마진 위 여유 (t14 pen_floor_max, D24 m = d_min − r_min)')
    for bb, lab in BB.items():
        rr = [r for r in T if r['backbone'] == bb and r['baseline'] != 'b0']
        pf = [num(r['pen_floor_max']) for r in rr]
        print(f'  {lab} B1a–B4: v_floor>0 {sum((num(r["v_floor"]) or 0) > 0 for r in rr)}/{len(rr)} · '
              f'pen_floor_max 최대 {max(x for x in pf if x is not None):.4f}')


if __name__ == '__main__':
    main()
