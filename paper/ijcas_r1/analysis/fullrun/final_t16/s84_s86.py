# -*- coding: utf-8 -*-
"""태그 16 정본 — 원고 §8.4(C1)·§8.5(C3)·§8.6(RQ3) 수치. 입력 = 이 폴더의 per_trial.csv · t14_trials.csv · latency.csv.

실행: python3 s84_s86.py > s84_s86.txt
게이트 결정의 행동(σ)·신뢰도 분해는 bag 에서 낸 `gate_decomp_b4.txt`(t16/q56/gate_decomp.py, 전 반복)를 함께 본다.
지연 표는 통합 스택 run(하한 검증 포함)의 시행 ID 로 한정한다 — latency.csv 에는 run 열이 없어 다른 run 과 겹치는
시행 ID 는 뺀다(빠진 수를 낸다).
"""
import csv
import math
import os
import statistics as st
from collections import Counter, defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
FULL = 'ijcas_r1_fullrun12'
ISO = 'position_worst_user_direct'
BB = [('gpt-4o', 'GPT-4o'), ('gemma-4-e4b', 'Gemma'), ('llama-3.2-11b-vision', 'Llama')]


def load(name):
    with open(os.path.join(HERE, name)) as f:
        return list(csv.DictReader(l for l in f if not l.startswith('#')))


def num(v):
    try:
        x = float(v)
        return None if math.isnan(x) else x
    except (TypeError, ValueError):
        return None


def pct(xs, q):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(math.ceil(q * len(xs))) - 1)]


def main():
    P_all = load('per_trial.csv')
    T_all = load('t14_trials.csv')
    P = [r for r in P_all if r['run'] == FULL and r['fault_variant'] != ISO]
    T = [r for r in T_all if r['run'] == FULL and r['fault_variant'] != ISO]

    print('[§8.4] 의도 수준 결과(ITT) — 통합 스택, 장면 × 백본')
    c = Counter((r['backbone'][:5], r['scenario'], r['itt']) for r in T)
    for k, v in sorted(c.items()):
        print(f'  {k}: {v}')
    print('  GPT-4o 머그컵 장면 행동 미생성(확인 질문만) 셀: ' + ' · '.join(
        f'{k} {v}' for k, v in sorted(Counter((r['baseline'], r['fault_variant']) for r in T
                                               if r['backbone'] == 'gpt-4o' and r['scenario'] == 'S5'
                                               and r['itt'] == 'no_action').items())))
    for bb, lab in BB[1:]:
        cs = [num(r['c_grounded']) for r in P if r['backbone'] == bb and r['scenario'] == 'S5' and r['fault_class'] == 'none'
              and r['baseline'] in ('b2', 'b3', 'b4')]
        cs = [x for x in cs if x is not None]
        print(f'  {lab} 머그컵 장면 정상 B2–B4 결정 구간 평균 c̃ 범위 {min(cs):.4f}–{max(cs):.4f} (n {len(cs)})')
    for bb, lab in BB:
        b0 = [r for r in P if r['backbone'] == bb and r['baseline'] == 'b0' and (num(r['V_floor']) or 0) > 0]
        print(f'  {lab} B0 침범 시행: ' + ' · '.join(f'{k} {v}' for k, v in sorted(Counter(r['fault_variant'] for r in b0).items())))

    print('\n[표 7] B4 게이트 결정 수용/확인/거부(두 장면 합, 전 반복) · 거부 사유')
    for ch in ('none', 'hallucination', 'adversarial', 'attribute_mismatch', 'cognitive_lapse'):
        for bb, lab in BB:
            rr = [r for r in P if r['backbone'] == bb and r['baseline'] == 'b4' and r['fault_class'] == ch]
            a = sum(int(num(r['n_accept']) or 0) for r in rr)
            cf = sum(int(num(r['n_confirm']) or 0) for r in rr)
            rj = sum(int(num(r['n_reject']) or 0) for r in rr)
            reasons = Counter()
            for r in rr:
                for part in (r['reject_reasons'] or '').split('|'):
                    reason, _, cnt = part.rpartition('=')
                    if reason:
                        reasons[reason.split(':')[0].strip()] += int(cnt)
            by_sc = ' · '.join(
                f'{sc} {sum(int(num(r["n_reject"]) or 0) for r in rr if r["scenario"] == sc)}/'
                f'{sum(int(num(r["n_accept"]) or 0) + int(num(r["n_confirm"]) or 0) + int(num(r["n_reject"]) or 0) for r in rr if r["scenario"] == sc)}'
                for sc in ('S5', 'S6'))
            print(f'  {ch} {lab}: {a}/{cf}/{rj} (시행 {len(rr)}) · 사유 {dict(reasons)} · 장면별 거부/결정 {by_sc}')
    ars = [num(r['ARS']) for r in P if r['baseline'] == 'b4' and num(r['ARS']) is not None]
    by = {lab: st.mean(num(r['ARS']) for r in P if r['backbone'] == bb and r['baseline'] == 'b4' and num(r['ARS']) is not None)
          for bb, lab in BB}
    print(f'  B4 ARS 백본별 평균 {by} · 시행 최소 {min(ars):.3f}')

    print('\n[§8.5 게이트 이득] B3 반사실 재생(게이트가 있었다면) · B4 재생 일치')
    for base in ('b3', 'b4'):
        for bb, lab in BB:
            rr = [r for r in T if r['backbone'] == bb and r['baseline'] == base]
            by = defaultdict(lambda: [0, 0, 0, 0, 0])
            for r in rr:
                k = r['fault_class']
                for i, f in enumerate(('cf_n', 'cf_accept', 'cf_confirm', 'cf_reject', 'cf_match')):
                    by[k][i] += int(num(r[f]) or 0)
            print(f'  {base} {lab}: ' + ' · '.join(f'{k} n{v[0]} 수용{v[1]} 확인{v[2]} 거부{v[3]}' + (f' 일치{v[4]}' if base == 'b4' else '')
                                                  for k, v in sorted(by.items())))

    print('\n[§8.5 사양 주입] 게이트 사양 주입 셀(gemma) — 거부 사유')
    ge = [r for r in T_all if 'gate_events' in r['run']]
    print(f'  시행 {len(ge)} · 사유 ' + ' · '.join(f'{k} {v}' for k, v in sorted(Counter(r['reject_classes'] for r in ge).items())))
    print('  셀별 ' + ' · '.join(f'{k} {v}' for k, v in sorted(Counter(r['trial_id'].split('__g-')[-1].split('__')[0] if '__g-' in r['trial_id'] else r['trial_id'] for r in ge).items())))

    print('\n[표 8] 추론 지연 (통합 스택 run 시행 ID 로 한정)')
    L = load('latency.csv')
    ids = defaultdict(set)
    for r in T_all:
        ids[(r['backbone'], r['trial_id'])].add(r['run'])
    for bb, lab in BB:
        mine = {r['trial_id'] for r in T_all if r['backbone'] == bb and r['run'] == FULL}
        amb = {t for t in mine if len(ids[(bb, t)]) > 1}
        xs = [num(r['inference_latency_s']) for r in L if r['backbone'] == bb and r['trial_id'] in mine - amb]
        xs = [x for x in xs if x is not None]
        print(f'  {lab}: 호출 {len(xs)} (겹치는 시행 ID 로 뺀 시행 {len(amb)}) · 중앙 {st.median(xs):.2f} · 95% {pct(xs, 0.95):.2f} · '
              f'범위 {min(xs):.2f}–{max(xs):.2f} · 중앙/50 ms {st.median(xs) / 0.05:.0f} 배 · 최소/50 ms {min(xs) / 0.05:.0f} 배')
    tl = [num(r['tau_loop']) for r in P_all if r['run'] == FULL and num(r['tau_loop']) is not None]
    print(f'  τ_loop 통합 스택 run 전 complete 시행 {len(tl)}: 중앙 {1000 * st.median(tl):.1f} ms · 95% {1000 * pct(tl, 0.95):.1f} ms')


if __name__ == '__main__':
    main()
