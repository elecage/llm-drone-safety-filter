# -*- coding: utf-8 -*-
"""태그 16 Q2(후보 분포·반경 사상 셀 B·게이트 사양 주입·검출기 교란) 셀별 지표 — 태그 11(D25 R2, `../../d25_r2`)과 대조.

셀 = (실험, 후보 분포, 반경 사상, 변화율, 게이트 사건, baseline). 실행: python3 q2_check.py
"""
import csv
import math
import os
import re
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
PREV = os.path.join(HERE, '..', '..', 'd25_r2')


def load(d, name):
    with open(os.path.join(d, name)) as f:
        return list(csv.DictReader(l for l in f if not l.startswith('#')))


def num(v):
    try:
        x = float(v)
        return None if math.isnan(x) else x
    except (TypeError, ValueError):
        return None


def family(run):
    return re.sub(r'_(t16|d25)$', '', run)


def cell(r):
    return (family(r['run']).replace('adr0051_', ''), r['candidate_profile'], r['radius_map'], r['map_rate'],
            r['gate_event'], r['baseline'])


def summarize(d):
    P = load(d, 'per_trial.csv')
    T = {(r['run'], r['backbone'], r['trial_id']): r for r in load(d, 't14_trials.csv')}
    out = defaultdict(lambda: defaultdict(list))
    for r in P:
        c = out[cell(r)]
        t = T.get((r['run'], r['backbone'], r['trial_id']), {})
        c['n'].append(1)
        c['vf'].append((num(r['V_floor']) or 0) > 0)
        c['v'].append((num(r['V']) or 0) > 0)
        c['sr'].append(num(r['SR']))
        c['bar_r'].append(num(r['bar_r']))
        c['rej'].append(int(num(r['n_reject']) or 0))
        c['conf'].append(int(num(r['n_confirm']) or 0))
        c['pen'].append(num(t.get('pen_floor_max')))
        c['pend'].append(num(t.get('pen_declared_max')))
    return out


def fmt(c):
    if not c:
        return '—'
    sr = [x for x in c['sr'] if x is not None]
    br = [x for x in c['bar_r'] if x is not None]
    pen = [x for x in c['pen'] if x is not None]
    pend = [x for x in c['pend'] if x is not None]
    return (f"n{len(c['n'])} Vf{sum(c['vf'])} V{sum(c['v'])} SR{sum(sr):.0f}/{len(sr)} "
            f"r̄{sum(br) / len(br):.3f} 확인{sum(c['conf'])} 거부{sum(c['rej'])} "
            f"침투(최소){max(pen) if pen else float('nan'):.3f} 침투(선언){max(pend) if pend else float('nan'):.3f}")


def main():
    a, b = summarize(HERE), summarize(PREV)
    print('셀(실험, 후보, 사상, 변화율, 게이트, baseline) | 태그 16 | 태그 11(D25 R2)')
    for k in sorted(set(a) | set(b)):
        print(f"{','.join(k)}\n    t16 {fmt(a.get(k))}\n    t11 {fmt(b.get(k))}")
    tot = lambda s: (sum(sum(c['vf']) for c in s.values()), sum(len(c['n']) for c in s.values()))
    print(f'\n합계 V_floor>0: 태그 16 {tot(a)[0]}/{tot(a)[1]} · 태그 11 {tot(b)[0]}/{tot(b)[1]}')


if __name__ == '__main__':
    main()
