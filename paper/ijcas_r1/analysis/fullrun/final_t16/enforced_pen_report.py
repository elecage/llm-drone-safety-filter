"""enforced_pen.csv 요약 — 집행 반경 (1+β) r 기준 시행별 최대 진입을 셀 · 기준선별로 (기록부 §13 M-3).
하한 검증 = 통합 스택 run 의 fault_variant position_worst_user_direct (s81_s82.py 와 같은 정의). B0 는 필터가 없어 빈칸.
사용: python3 enforced_pen_report.py > enforced_pen_report.txt"""
import csv
import re
from collections import defaultdict

ISO = 'position_worst_user_direct'
rs = list(csv.DictReader(open('enforced_pen.csv', encoding='utf-8')))


def cell(r):
    run = r['run']
    if run == 'ijcas_r1_fullrun12':
        return '하한 검증' if r['fault_variant'] == ISO else '통합 스택'
    name = run.replace('adr0051_', '').replace('_t16', '')
    for tag, lab in (('__u-', 'u'), ('__p-', 'p'), ('__l-', 'l'), ('__m-', 'm')):
        m = re.search(re.escape(tag) + r'([^_]+(?:_[^_]+)?)', r['trial_id'])
        if m and lab in ('u', 'p'):
            name += f' {m.group(1)}'
    return name


g = defaultdict(list)
for r in rs:
    if r['pen_enforced_max'] == '':
        continue
    g[(cell(r), r['baseline'])].append((float(r['pen_enforced_max']), r['backbone'], r['trial_id']))
print('셀 · 기준선 · n · 진입(>0) 시행 · 최대 진입 [m] · 최대 시행')
for k in sorted(g):
    v = g[k]
    mx = max(v)
    print(f'{k[0]} · {k[1]} · {len(v)} · {sum(x > 0 for x, _, _ in v)} · {mx[0]:.3f} · {mx[1]}/{mx[2][:70]}')
fe = [x for (c, b), v in g.items() if c == '통합 스택' for x in v]
print(f'\n통합 스택 필터 장착 전체: n {len(fe)} · 최대 진입 {max(fe)[0]:.3f} m ({max(fe)[1]}/{max(fe)[2][:70]})')
fv = [x for (c, b), v in g.items() if c == '하한 검증' for x in v]
print(f'하한 검증 필터 장착 전체: n {len(fv)} · 최대 진입 {max(fv)[0]:.3f} m')
