# -*- coding: utf-8 -*-
"""closest_geom_t16.csv · closest_geom_t11.csv 를 구성·신뢰도 조건별로 요약(중앙값). 실행: python3 closest_geom_summary.py"""
import csv, statistics as st
from collections import defaultdict
ORDER = ['nominal', 'rmin0.6', 'rmin1.2', 'rmax1.5', 'gamma2', 'gamma8', 'umax0.3', 'umax0.8']
def load(p):
    g = defaultdict(list)
    for r in csv.DictReader(open(p)):
        g[(r['config'], r['profile'])].append(r)
    return g
a, b = load('closest_geom_t16.csv'), load('closest_geom_t11.csv')
med = lambda rs, k: st.median(float(r[k]) for r in rs)
print('구성 신뢰도 | d_min 최소 t16/t11 | 최근접 때 고도 중앙값 t16/t11 | 최근접 때 수평 거리 중앙값 t16/t11 | 후반 고도 중앙값 t16/t11 | 후반 고도 표준편차 중앙값 t16/t11')
for k in ORDER:
    for p in ('c_constant_1', 'c_constant_mid', 'c_stall'):
        x, y = a[(k, p)], b[(k, p)]
        print(f"{k} {p} | {min(float(r['d_min']) for r in x):.3f}/{min(float(r['d_min']) for r in y):.3f} | "
              f"{med(x,'z_at_min'):.3f}/{med(y,'z_at_min'):.3f} | {med(x,'horiz_at_min'):.3f}/{med(y,'horiz_at_min'):.3f} | "
              f"{med(x,'z_late_med'):.3f}/{med(y,'z_late_med'):.3f} | {med(x,'z_late_sd'):.3f}/{med(y,'z_late_sd'):.3f}")
