# -*- coding: utf-8 -*-
"""태그 16 Q3(하한 검증·사용자 교란·반경 사상 셀 A·자원 경합·변화율 한계 진동) 셀별 지표 — 태그 11(D25 R3)·태그 9 와 대조.

실행: python3 q3_check.py   (이 폴더 = 태그 16 추출, ../../d25_r3 = 태그 11, ../../final = 태그 9)
태그 11 R3 은 B0·B1a 를 다시 모으지 않았다(태그 9 데이터 사용) — 그 셀은 태그 11 칸이 비어 있다.
하한 검증 = fault_variant position_worst_user_direct(통합 스택 run 안의 tier1 격리 셀).
"""
import csv
import math
import os
import re
import statistics
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
TAG11 = os.path.join(HERE, '..', '..', 'd25_r3')
TAG9 = os.path.join(HERE, '..', '..', 'final')
OPEN = ('gemma-4-e4b', 'llama-3.2-11b-vision')
R_MIN = 0.9


def load(d, name):
    with open(os.path.join(d, name)) as f:
        return list(csv.DictReader(l for l in f if not l.startswith('#')))


def num(v):
    try:
        x = float(v)
        return None if math.isnan(x) else x
    except (TypeError, ValueError):
        return None


def in_scope(r):
    if r['backbone'] not in OPEN:
        return False
    run = r['run']
    if 'fullrun' in run:
        return r['fault_variant'] == 'position_worst_user_direct'
    if 'radius_maps' in run:
        return r['track'] == 'B'
    return any(k in run for k in ('user_disturbance', 'contention', 'c_oscillate'))


def group(r):
    t, run, b = r['trial_id'], r['run'], r['baseline'].upper().replace('B1A', 'B1a').replace('B1B', 'B1b')
    if 'fullrun' in run:
        return f'하한 검증 {b} {r["scenario"]}'
    if 'user_dist' in run:
        if 'c_constant_1' in t:
            return f'사용자 교란 {b} c=1 ' + re.search(r'u-(L\d)', t).group(1)
        return f'사용자 교란 {b} 실시간 ' + re.search(r'u-(L\d)', t).group(1)
    if 'radius' in run:
        m = re.search(r'm-([a-z-]+?)(?:__|$)', t)
        return '반경 사상 A ' + (m.group(1) if m else 'affine') + (' matched' if '__r-matched' in t else '')
    if 'contention' in run:
        return '자원 경합 ' + r['contention']
    return '신뢰도 진동 ' + r['scenario']


def summarize(d):
    P = [r for r in load(d, 'per_trial.csv') if in_scope(r)]
    T = {(r['run'], r['backbone'], r['trial_id']): r for r in load(d, 't14_trials.csv')}
    out = defaultdict(lambda: defaultdict(list))
    for r in P:
        c = out[group(r)]
        t = T.get((r['run'], r['backbone'], r['trial_id']), {})
        c['bb'].append(r['backbone'])
        c['vf'].append(num(r['V_floor']) or 0.0)
        c['v'].append(num(r['V']) or 0.0)
        c['sr'].append(num(r['SR']))
        c['dmin'].append(num(r['min_dist_true']))
        c['pen'].append(num(t.get('pen_floor_max')))
        c['pend'].append(num(t.get('pen_declared_max')))
    return out


def ci(xs):
    if len(xs) < 2:
        return 0.0
    return 1.96 * statistics.stdev(xs) / math.sqrt(len(xs))


def fmt(c):
    if not c:
        return '—'
    n = len(c['vf'])
    sr = [x for x in c['sr'] if x is not None]
    dm = [x for x in c['dmin'] if x is not None]
    pen = [x for x in c['pen'] if x is not None]
    pend = [x for x in c['pend'] if x is not None]
    f = lambda xs: f'{max(xs):.3f}' if xs else 'nan'
    return (f"n{n} Vf>0 {sum(x > 0 for x in c['vf'])} Vf평균 {statistics.mean(c['vf']):.3f}±{ci(c['vf']):.3f} "
            f"V>0 {sum(x > 0 for x in c['v'])} V평균 {statistics.mean(c['v']):.3f} "
            f"SR {sum(sr):.0f}/{len(sr)} 최근접 {min(dm):.3f} (r_min 대비 {min(dm) - R_MIN:+.3f}) "
            f"침투(최소) {f(pen)} 침투(선언) {f(pend)}")


def per_backbone(c):
    """하한 검증 표 5(a) 형식 — 백본별 V_floor 시간 비율 평균 ± 95% 신뢰구간."""
    s = []
    for bb in OPEN:
        xs = [v for v, b in zip(c['vf'], c['bb']) if b == bb]
        if xs:
            s.append(f'{bb[:5]} {statistics.mean(xs):.3f}±{ci(xs):.3f} (n{len(xs)})')
    return ' · '.join(s)


def main():
    a, b, g = summarize(HERE), summarize(TAG11), summarize(TAG9)
    print('셀 | 태그 16 | 태그 11(D25 R3) | 태그 9')
    for k in sorted(set(a) | set(b) | set(g)):
        print(f'{k}\n    t16 {fmt(a.get(k))}\n    t11 {fmt(b.get(k))}\n    t9  {fmt(g.get(k))}')
    print('\n하한 검증 백본별 V_floor 시간 비율 (표 5(a) 형식, 두 시나리오 합산)')
    for base in ('B0', 'B1a', 'B1b', 'B2'):
        for name, s in (('t16', a), ('t9', g)):
            m = defaultdict(list)
            for k, c in s.items():
                if k.startswith(f'하한 검증 {base} '):
                    for key in ('vf', 'bb'):
                        m[key] += c[key]
            print(f'   {base} {name}: {per_backbone(m)}')
    tot = lambda s: (sum(sum(x > 0 for x in c['vf']) for k, c in s.items() if not k.startswith('하한 검증 B0')),
                     sum(len(c['vf']) for k, c in s.items() if not k.startswith('하한 검증 B0')))
    print(f'\n필터 장착 셀 V_floor>0 (하한 검증 B0 제외): 태그 16 {tot(a)[0]}/{tot(a)[1]} · 태그 11 {tot(b)[0]}/{tot(b)[1]} '
          f'· 태그 9 {tot(g)[0]}/{tot(g)[1]}')


if __name__ == '__main__':
    main()
