"""ESM 선언 경계 표(기록부 A-8.2-01, `tab:declared`)의 행을 만든다 — 태그 16 정본.

입력: t14_trials.csv(선언 경계 · 최소 마진 지표), enforced_pen.csv(집행 반경 기준 최대 진입, enforced_pen.py).
모집단: bag_status complete 시행만(통합 스택 필터 장착 = 2,068, 응답서 R1-4 와 같은 정의). B0 는 필터가 없어 집행 반경 열 n/a.
열: 시행 · 최근접 사용자 거리(최소) · 선언 반경 기준 최대 침투 · 집행 반경 기준 최대 진입 · r_min 기준 최대 침투 ·
    V>0 시행 · 가장 긴 복귀 시간 · 안에서 끝난 시행 · V_floor>0 시행.
사용: python3 declared_table.py > declared_table.txt
"""
import csv
from collections import OrderedDict

ISO = 'position_worst_user_direct'


def load(p):
    return list(csv.DictReader(l for l in open(p, encoding='utf-8') if not l.startswith('# provenance')))


T = [r for r in load('t14_trials.csv') if r['bag_status'] == 'complete']
E = {(r['run'], r['backbone'], r['trial_id']): r for r in load('enforced_pen.csv')}
f = lambda v: float(v) if v not in ('', None) else None


def rows_where(pred):
    return [r for r in T if pred(r)]


FULL = 'ijcas_r1_fullrun12'
R = 'adr0051_{}_t16'.format
groups = OrderedDict()
for b in ('b0', 'b1a', 'b1b', 'b2', 'b3', 'b4'):
    groups[('Integrated stack', b.upper())] = rows_where(lambda r, b=b: r['run'] == FULL and r['fault_variant'] != ISO and r['baseline'] == b)
for b in ('b0', 'b1a', 'b1b', 'b2'):
    groups[('Floor verification', b.upper())] = rows_where(lambda r, b=b: r['run'] == FULL and r['fault_variant'] == ISO and r['baseline'] == b)
groups[('Two-chair scene', 'B1a, B1b, B2')] = rows_where(lambda r: r['run'] == R('s7'))
groups[('User disturbance', 'B1a')] = rows_where(lambda r: r['run'] == R('user_disturbance') and r['baseline'] == 'b1a')
groups[('', 'B2, live estimator')] = rows_where(lambda r: r['run'] == R('user_disturbance') and r['baseline'] == 'b2' and r['confidence'] in ('', 'live'))
groups[('', 'B2, confidence 1')] = rows_where(lambda r: r['run'] == R('user_disturbance') and r['baseline'] == 'b2' and r['confidence'] not in ('', 'live'))
groups[('Contention', 'B2')] = rows_where(lambda r: r['run'] == R('contention'))
groups[('Synthetic confidence (1, 0.5, stall)', 'B2')] = rows_where(lambda r: r['run'] == R('sensitivity') and r['sensitivity'] in ('', 'nominal')
                                                                    and r.get('confidence') in ('c_constant_1', 'c_constant_mid', 'c_stall'))  # 같은 run 의 소파 장면 실시간 신뢰도 B2(셀 U) 20 시행을 빼서 60 — 2026-12-01 모의 심사 지적
groups[('Rate-limit oscillation', 'B2')] = rows_where(lambda r: r['run'] == R('c_oscillate'))
groups[('Radius map, stepwise drop', 'B2')] = rows_where(lambda r: r['run'] == R('radius_maps') and 'step_down' in r['confidence'])
groups[('Radius map, other maps', 'B2')] = rows_where(lambda r: r['run'] == R('radius_maps') and 'step_down' not in r['confidence'])
groups[('Sensitivity (eight configurations)', 'B2')] = rows_where(lambda r: r['run'] == R('sensitivity') and r['sensitivity'] not in ('', 'nominal'))


def mx(rs, k):
    v = [f(r.get(k)) for r in rs]
    v = [x for x in v if x is not None]
    return max(v) if v else None


def mn(rs, k):
    v = [f(r.get(k)) for r in rs]
    v = [x for x in v if x is not None]
    return min(v) if v else None


print('% 생성: paper/ijcas_r1/analysis/fullrun/final_t16/declared_table.py (태그 16 정본, complete 시행)')
for (cell, base), rs in groups.items():
    n = len(rs)
    pen_enf = [f(E.get((r['run'], r['backbone'], r['trial_id']), {}).get('pen_enforced_max')) for r in rs]
    pen_enf = [x for x in pen_enf if x is not None]
    enf = 'n/a' if base == 'B0' or not pen_enf else f'{max(0.0, max(pen_enf)):.3f}'
    vpos = sum((f(r['v_declared']) or 0) > 0 for r in rs)
    vfl = sum((f(r['v_floor']) or 0) > 0 for r in rs)
    ends = sum(str(r.get('ends_inside', '')).lower() in ('1', 'true') for r in rs)
    rec = mx(rs, 'recovery_max_s')
    cd, pd, pf = mn(rs, 'min_dist'), mx(rs, 'pen_declared_max'), mx(rs, 'pen_floor_max')
    cells = [str(n), f'{cd:.2f}', f'{pd:.3f}', enf, f'{pf:.3f}', str(vpos), '--' if not rec else f'{rec:.1f}', str(ends), str(vfl)]
    print(f'{cell} & {base} & ' + ' & '.join(cells) + ' \\\\')
