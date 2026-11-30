# -*- coding: utf-8 -*-
"""시행별 집행 경계 침투 / 집행 반경 최대 (추종 표본 t14_tracking.csv.gz 에서). ../../d25_r4/table4.py 의 ratio() 와 같은 식.

집행 반경 = (1 + β)·r(c), β = 1/6. 표본마다 h_enf(집행 경계 여유)가 음수면 −h_enf / (거리 − h_enf) = 침투 / 집행 반경.
거리 = g + (7/6)·r_min(구성), g = 최소 마진 집행 경계 여유. 실행: python3 pen_ratio.py <t14_tracking.csv.gz> > pen_ratio.csv
"""
import csv
import gzip
import re
import sys
from collections import defaultdict

RM = {'rmin0.6': 0.6, 'rmin1.2': 1.2}


def cfg(t):
    m = re.search(r'__p-([a-z0-9.]+)', t)
    return m.group(1) if m else 'nominal'


out = defaultdict(float)
n = defaultdict(int)
with gzip.open(sys.argv[1], 'rt') as f:
    for s in csv.DictReader(l for l in f if not l.startswith('#')):
        k = (s['run'], s['trial_id'])
        n[k] += 1
        rm = RM.get(cfg(s['trial_id']), 0.9)
        h, g = float(s['h_enf']), float(s['g'])
        d = g + (7 / 6) * rm
        if h < 0:
            out[k] = max(out[k], -h / (d - h))
w = csv.writer(sys.stdout)
w.writerow(['run', 'trial_id', 'n_samples', 'pen_enf_ratio_max'])
for k in sorted(n):
    w.writerow([k[0], k[1], n[k], f'{out[k]:.4f}'])
