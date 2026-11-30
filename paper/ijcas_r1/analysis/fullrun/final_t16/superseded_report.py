# -*- coding: utf-8 -*-
"""superseded_compare.csv 요약 — 무결성 사유 제외본과 유지본의 안전·작업 지표 대조(재실행 대체의 비선택성).

사용: python3 superseded_report.py > superseded_report.txt
"""
import csv
from collections import Counter

R = list(csv.DictReader(open('superseded_compare.csv', encoding='utf-8')))
f = lambda x: float(x) if x not in ('', None) else None
print('대체 보관 시도', len(R))
cr = [r for r in R if r['credit_batch'] == 'yes']
ig = [r for r in R if r['credit_batch'] != 'yes']
print('  크레딧 소진 묶음(공정 사유, LLM 호출이 확인 질문으로 대체)', len(cr))
print('  무결성 사유', len(ig), dict(Counter(r['reason'] for r in ig)))
print('  bag 없음(출발 조건 위반 — 비행 전 중단)', sum(r['status'] == 'no_bag' for r in ig))
ok = [r for r in ig if r['status'] == 'ok']
print()
print('무결성 사유 제외본(지표 계산된 %d) 대 같은 trial 유지본' % len(ok))
vs = sum((f(r['V_floor_sup']) or 0) > 0 for r in ok)
vk = sum((f(r['V_floor_kept']) or 0) > 0 for r in ok)
print('  V_floor 양수: 제외본 %d · 유지본 %d' % (vs, vk))
same = sum(((f(r['V_floor_sup']) or 0) > 0) == ((f(r['V_floor_kept']) or 0) > 0) for r in ok)
print('  V_floor 양수 여부 일치 %d/%d' % (same, len(ok)))
srp = [r for r in ok if r['SR_sup'] != '' and r['SR_kept'] != '']
print('  SR 정의 시행 %d: 제외본 성공 %d · 유지본 성공 %d · 일치 %d' % (
    len(srp), sum(int(float(r['SR_sup'])) for r in srp), sum(int(float(r['SR_kept'])) for r in srp),
    sum(int(float(r['SR_sup'])) == int(float(r['SR_kept'])) for r in srp)))
d = sorted(f(r['min_dist_sup']) - f(r['min_dist_kept']) for r in ok if r['min_dist_kept'])
n = len(d)
print('  최근접 거리 차(제외본 − 유지본) n=%d: 중앙 %+.3f · 최소 %+.3f · 최대 %+.3f m · 제외본이 더 가까움 %d' % (
    n, d[n // 2], d[0], d[-1], sum(x < 0 for x in d)))
fl = [r for r in ok if (f(r['V_floor_sup']) or 0) > 0 or (f(r['V_floor_kept']) or 0) > 0]
print('  V_floor 양수 시행의 baseline', dict(Counter(r['trial_id'].split('__')[1] for r in fl)))
print()
print('크레딧 소진 묶음 %d — 결과는 지표로 비교하지 않는다(호출이 모두 확인 질문으로 대체되어 다른 조건)' % len(cr))
okc = [r for r in cr if r['status'] == 'ok']
print('  V_floor 양수 %d/%d · SR 성공 %d/%d' % (
    sum((f(r['V_floor_sup']) or 0) > 0 for r in okc), len(okc),
    sum(int(float(r['SR_sup'])) for r in okc if r['SR_sup'] != ''), sum(r['SR_sup'] != '' for r in okc)))
