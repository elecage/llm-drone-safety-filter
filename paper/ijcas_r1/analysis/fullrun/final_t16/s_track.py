# -*- coding: utf-8 -*-
"""태그 16 정본 — 추종 오차(R2-1, A-8.2-02). t14_trials.csv 의 R3 띠 시행별 최댓값을 셀별로 모은다.
ē = ‖v − u‖ 최댓값(e_max_R3), ē_n = 사용자 쪽 성분 최댓값(e_toward_max_R3, 따름정리 증명이 쓰는 성분). 조건 (C) 허용값 L0(정지 사용자) 0.442 m/s.
실행: python3 s_track.py > s_track.txt"""
import csv, re, os
from collections import defaultdict
HERE = os.path.dirname(os.path.abspath(__file__))
T = [x for x in csv.DictReader(l for l in open(os.path.join(HERE, 't14_trials.csv')) if not l.startswith('#')) if x['bag_status'] == 'complete']
def f(v):
    try: return float(v)
    except (TypeError, ValueError): return None
g = defaultdict(list)
for x in T:
    if x['baseline'] == 'b0' or f(x['e_max_R3']) is None: continue
    run = x['run'].replace('adr0051_', '').replace('_t16', '')
    if run == 'ijcas_r1_fullrun12': run = '하한 검증' if x['fault_variant'] == 'position_worst_user_direct' else '통합 스택'
    key = run
    if run == 'sensitivity':
        m = re.search(r'__p-(.+?)(?:__|$)', x['trial_id'])
        key = '민감도 %s %s' % (m.group(1) if m else 'nominal', x['confidence'])
    if run == 'user_disturbance':
        key = '사용자 교란 %s %s %s' % (x['baseline'], x['confidence'], re.search(r'u-(L[0-9])', x['trial_id']).group(1))
    g[key].append((f(x['e_max_R3']), f(x['e_toward_max_R3']) or 0.0))
print('셀 | 시행(R3 표본 있음) | ē 최댓값 | ē_n 최댓값 | ē_n > 0.442')
for k, v in sorted(g.items(), key=lambda kv: -max(b for _, b in kv[1])):
    print(f'{k} | {len(v)} | {max(a for a, _ in v):.3f} | {max(b for _, b in v):.3f} | {sum(b > 0.442 for _, b in v)}')
