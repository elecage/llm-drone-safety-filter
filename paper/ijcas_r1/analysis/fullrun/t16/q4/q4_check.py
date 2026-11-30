# -*- coding: utf-8 -*-
"""태그 16 Q4(민감도 셀 S 480 · 셀 U 160) 구성별 지표 — 태그 11(D25 R4)·태그 9 와 대조, D19 사전 주장 대조.

실행: python3 q4_check.py   (이 폴더 = 태그 16 추출, ../../d25_r4 = 태그 11, ../../final = 태그 9)
침투/집행 반경 최대는 태그 16 만 낸다(pen_ratio.csv, 추종 표본에서). 태그 11 값은 ../../d25_r4/compare_tag9.md.
"""
import csv
import os
import re
import statistics
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
TAG11 = os.path.join(HERE, '..', '..', 'd25_r4')
TAG9 = os.path.join(HERE, '..', '..', 'final')
RUNS = {'adr0051_sensitivity_t16', 'adr0051_sensitivity_d25', 'adr0051_sensitivity'}
RM = {'rmin0.6': 0.6, 'rmin1.2': 1.2}
ORDER = ['nominal', 'rmin0.6', 'rmin1.2', 'rmax1.5', 'gamma2', 'gamma8', 'umax0.3', 'umax0.8']
PROFILES = ['c_constant_1', 'c_constant_mid', 'c_stall']
# D19 효율 1 차 근사(S6, nominal 대비 ∆r̄ [m]) — offline_rbar_sensitivity_approx.csv
PRED = {'rmin0.6': -0.22, 'rmin1.2': +0.22, 'rmax1.5': -0.08}


def load(d, name):
    with open(os.path.join(d, name)) as f:
        return list(csv.DictReader(l for l in f if not l.startswith('#')))


def cfg(t):
    m = re.search(r'__p-([a-z0-9.]+)', t)
    return m.group(1) if m else 'nominal'


def prof(t):
    m = re.search(r'__c-([a-z0-9_]+?)(?:__|$)', t)
    return m.group(1) if m else 'live'


def cell(t):
    return 'U' if '__none__none__' in t else 'S'


def rows(d):
    return [r for r in load(d, 'per_trial.csv') if r['run'] in RUNS and r['backbone'] == 'gemma-4-e4b']


def agg(rs, rat=None):
    if not rs:
        return None
    m = [float(r['min_dist_true']) - RM.get(cfg(r['trial_id']), 0.9) for r in rs]
    sr = [float(r['SR']) for r in rs if r['SR'] != '']
    br = [float(r['bar_r']) for r in rs]
    return dict(n=len(rs), vp=sum(float(r['V']) > 0 for r in rs), vf=sum(float(r['V_floor']) > 0 for r in rs),
                m=min(m), sr=sum(sr), nsr=len(sr), br=statistics.mean(br),
                rat=max((rat.get(r['trial_id'], 0.0) for r in rs), default=0.0) if rat is not None else None)


def main():
    a, b, g = rows(HERE), rows(TAG11), rows(TAG9)
    rat = {r['trial_id']: float(r['pen_enf_ratio_max']) for r in load(HERE, 'pen_ratio.csv')}
    print(f'시행 수: 태그 16 {len(a)} · 태그 11 {len(b)} · 태그 9 {len(g)}')
    print('\n셀 · 구성 | 시행 | V>0 (t16/t11/t9) | V_floor>0 (t16/t11/t9) | 침투/집행 반경 최대 t16 | '
          'm 최소 [m] (t16/t11/t9) | SR t16/t11/t9 | r̄ 평균 [m] (t16/t11/t9)')
    sel = lambda rs, c, k, p=None: [r for r in rs if cell(r['trial_id']) == c and cfg(r['trial_id']) == k
                                    and (p is None or prof(r['trial_id']) == p)]
    for c in ('S', 'U'):
        for k in ORDER:
            for p in ([None] + PROFILES if c == 'S' else [None]):
                x, y, z = agg(sel(a, c, k, p), rat), agg(sel(b, c, k, p)), agg(sel(g, c, k, p))
                if x is None:
                    continue
                y = y or dict(vp='—', vf='—', m=float('nan'), sr=0, nsr=0, br=float('nan'))
                z = z or dict(vp='—', vf='—', m=float('nan'), sr=0, nsr=0, br=float('nan'))
                name = f'셀 {c} {k}' + (f' {p}' if p else '')
                sr = f"{x['sr']:.0f}/{y['sr']:.0f}/{z['sr']:.0f} (/{x['nsr']})" if x['nsr'] else '—'
                print(f"{name} | {x['n']} | {x['vp']}/{y['vp']}/{z['vp']} | {x['vf']}/{y['vf']}/{z['vf']} | {x['rat']:.3f} | "
                      f"{x['m']:.3f}/{y['m']:.3f}/{z['m']:.3f} | {sr} | {x['br']:.2f}/{y['br']:.2f}/{z['br']:.2f}")
    print('\n셀 U 효율: nominal 대비 ∆r̄ [m] (t16 / t11 / D19 1 차 근사)')
    base = {n: agg(sel(rs, 'U', 'nominal'))['br'] for n, rs in (('a', a), ('b', b))}
    for k in ORDER[1:]:
        da = agg(sel(a, 'U', k))['br'] - base['a']
        db = agg(sel(b, 'U', k))['br'] - base['b']
        pr = PRED.get(k)
        print(f"  {k}: {da:+.3f} / {db:+.3f} / {'—' if pr is None else f'{pr:+.2f}'}")
    tot = lambda rs: (sum(float(r['V_floor']) > 0 for r in rs), len(rs))
    print(f'\nV_floor>0 전체: 태그 16 {tot(a)[0]}/{tot(a)[1]} · 태그 11 {tot(b)[0]}/{tot(b)[1]} · 태그 9 {tot(g)[0]}/{tot(g)[1]}')
    print(f'침투/집행 반경 최대 전체(태그 16): {max(rat.values()):.4f} (허용 상한 β/(1+β) = {1 / 7:.4f})')


if __name__ == '__main__':
    main()
