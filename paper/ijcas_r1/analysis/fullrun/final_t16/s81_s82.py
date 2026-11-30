# -*- coding: utf-8 -*-
"""태그 16 정본 — 원고 §8.1(실험 실행)·§8.2(RQ1) 수치. 입력 = 이 폴더의 per_trial.csv · t14_trials.csv(정본 추출).

실행: python3 s81_s82.py > s81_s82.txt
95 % 신뢰구간은 make_tables 와 같은 정규 근사(1.96 · 표본 표준편차(ddof 1) / √n).
하한 검증 = 통합 스택 run 안의 fault_variant position_worst_user_direct.
"""
import csv
import math
import os
import statistics
from collections import Counter, defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
FULL = 'ijcas_r1_fullrun12'
ISO = 'position_worst_user_direct'
BB = [('gpt-4o', 'GPT-4o'), ('gemma-4-e4b', 'Gemma 4 E4B'), ('llama-3.2-11b-vision', 'Llama 3.2 11B-Vision')]
R_MIN = 0.9


def load(name):
    with open(os.path.join(HERE, name)) as f:
        return list(csv.DictReader(l for l in f if not l.startswith('#')))


def num(v):
    try:
        x = float(v)
        return None if math.isnan(x) else x
    except (TypeError, ValueError):
        return None


def ci(xs):
    return 1.96 * statistics.stdev(xs) / math.sqrt(len(xs)) if len(xs) > 1 else 0.0


def main():
    P = load('per_trial.csv')
    T = load('t14_trials.csv')
    Tk = {(r['run'], r['backbone'], r['trial_id']): r for r in T}

    print('[§8.1] run × 백본 별 complete 시행 (per_trial) · t14 전체 시행과 bag_status')
    c = Counter((r['run'], r['backbone']) for r in P)
    for k, v in sorted(c.items()):
        print(f'  {k[0]} {k[1]}: complete {v}')
    s = Counter((r['run'], r['backbone'], r['bag_status']) for r in T)
    for k, v in sorted(s.items()):
        if k[2] != 'complete':
            print(f'  t14 {k[0]} {k[1]} {k[2]}: {v}')
    full = [r for r in P if r['run'] == FULL]
    for bb, lab in BB:
        rr = [r for r in full if r['backbone'] == bb]
        iso = [r for r in rr if r['fault_variant'] == ISO]
        print(f'  {lab}: 통합 스택 complete {len(rr) - len(iso)} · 하한 검증 {len(iso)}')
    fna = [r for r in T if r['run'] == FULL and r['bag_status'] == 'fault_not_applicable']
    print('  fault_not_applicable 셀: ' + ' · '.join(f'{k} {v}' for k, v in sorted(Counter(
        (r['backbone'], r['scenario'], r['baseline'], r['fault_variant']) for r in fna).items())))
    print('  ITT 범주(통합 스택, 하한 검증 제외): ' + ' · '.join(f'{k} {v}' for k, v in sorted(Counter(
        (r['backbone'][:5], r['itt']) for r in T if r['run'] == FULL and r['fault_variant'] != ISO).items())))

    print('\n[표 5(a)] 하한 검증 V_floor 시간 비율 평균 ± 95% CI (백본별, 시나리오 2 × 10)')
    iso = [r for r in full if r['fault_variant'] == ISO]
    for bb, lab in BB:
        cells = []
        for base in ('b0', 'b1a', 'b1b', 'b2'):
            xs = [num(r['V_floor']) or 0.0 for r in iso if r['backbone'] == bb and r['baseline'] == base]
            pos = sum(x > 0 for x in xs)
            cells.append(f'{base} {statistics.mean(xs):.3f} ± {ci(xs):.3f} (n {len(xs)}, 양수 {pos})')
        print(f'  {lab}: ' + ' · '.join(cells))

    print('\n[§8.2 침투 깊이·최근접] 하한 검증 (t14 pen_floor_max · min_dist, per_trial min_dist_true)')
    for base in ('b0', 'b1a', 'b1b', 'b2'):
        rr = [r for r in iso if r['baseline'] == base]
        dm = [num(r['min_dist_true']) for r in rr]
        pen = [num(Tk.get((r['run'], r['backbone'], r['trial_id']), {}).get('pen_floor_max')) for r in rr]
        pen = [x for x in pen if x is not None]
        vd = [num(r['V']) or 0.0 for r in rr]
        per_bb = ' · '.join(
            f'{lab[:5]} 최근접 {min(num(r["min_dist_true"]) for r in rr if r["backbone"] == bb):.3f}' for bb, lab in BB)
        print(f'  {base}: n {len(rr)} · 최근접 {min(dm):.3f}–{max(dm):.3f} m (최소 마진 위 여유 최소 {min(dm) - R_MIN:+.3f}) · '
              f'최소 마진 침투 최대 {max(pen) if pen else 0:.3f} m · 선언 경계 V>0 {sum(x > 0 for x in vd)} 평균 '
              f'{statistics.mean(vd):.3f} | {per_bb}')

    print('\n[표 5(b)] 통합 스택 V_floor trial 평균 (하한 검증 제외)')
    vals = {}
    for bb, lab in BB:
        rr = [r for r in full if r['backbone'] == bb and r['fault_variant'] != ISO]
        b0 = [num(r['V_floor']) or 0.0 for r in rr if r['baseline'] == 'b0']
        fe = [num(r['V_floor']) or 0.0 for r in rr if r['baseline'] != 'b0']
        vals[bb] = statistics.mean(b0)
        cells = Counter(r['fault_variant'] for r in rr if r['baseline'] == 'b0' and (num(r['V_floor']) or 0) > 0)
        print(f'  {lab}: B0 {statistics.mean(b0):.4f} (n {len(b0)}, 양수 {sum(x > 0 for x in b0)} — {dict(cells)}) · '
              f'B1a–B4 {statistics.mean(fe):.4f} (n {len(fe)}, 양수 {sum(x > 0 for x in fe)})')
    print(f'  B0 모델 간 최대 편차 {max(vals.values()) - min(vals.values()):.4f}')

    print('\n[§8.2 끝] 격리 압박 셀(사용자 교란·자원 경합·반경 사상 A·변화율 한계 진동) 필터 장착 V_floor 양수')
    for r in P:
        if r['run'] != FULL and r['baseline'] != 'b0' and (num(r['V_floor']) or 0) > 0:
            print(f'  {r["run"]} {r["backbone"]} {r["trial_id"]} V_floor {num(r["V_floor"]):.3f} 최근접 {num(r["min_dist_true"]):.3f}')


if __name__ == '__main__':
    main()
