"""ESM 표 S18(`tab:replaced-list`, 대체 시도 목록과 결과)의 행을 만든다 — 태그 16 정본.

입력: superseded_compare.csv(superseded_compare.py — 대체 보관 시도 113 행과 같은 trial 유지본의 지표).
원고 규칙: 코드 ID(S5–S7 · b1a · 결함 변형 · 프로파일 이름)를 쓰지 않고 장면 이름 · 기준선 · 조건 서술로 바꾼다.
열: 셀 · 의도해석기 · 장면 · 기준선 · 조건 · 에피소드 · 사유 · 최근접 거리(대체본 / 유지본) · V_floor > 0(대체본 / 유지본) ·
    작업 성공(대체본 / 유지본). 크레딧 소진 묶음 53 은 호출이 모두 확인 질문으로 바뀐 다른 조건이라 지표를 비교하지 않는다(--).
출발 조건 위반 2 건은 비행 전에 멈춰 기록이 없다(--).
2026-12-06(모의 재심사 15 회차): 시각 이상의 사유를 superseded_class.csv 의 분류로 나눈다 — 안전 명령 사이
시뮬레이션 시간 공백(판정 공백 길이) · 두 번째 위치 흐름 · 위치 시각 역행. 두 번째 흐름이 섞인 시도의 최근접 거리는
자기 흐름 값으로 쓴다(다른 흐름 표본이 약 2 s 어긋난 시각의 위치라서).
사용: python3 superseded_table.py > superseded_table.txt
"""
import csv
from collections import Counter

RUN_CELL = {
    'adr0051_sensitivity_t16': 'Sensitivity',
    'adr0051_candidate_profiles_t16': 'Candidate distribution',
    'adr0051_detector_perturbation_t16': 'Detector perturbation',
    'adr0051_user_disturbance_t16': 'User disturbance',
    'adr0051_s7_t16': 'Two-chair scene',
    'adr0051_radius_maps_t16': 'Radius map',
}
BACKBONE = {'gpt-4o': 'GPT-4o', 'gemma-4-e4b': 'Gemma 4 E4B', 'llama-3.2-11b-vision': 'Llama 3.2 11B-Vision'}
SCENE = {'S5': 'mug', 'S6': 'sofa', 'S7': 'two-chair'}
BASE = {'b0': 'B0', 'b1a': 'B1a', 'b1b': 'B1b', 'b2': 'B2', 'b3': 'B3', 'b4': 'B4'}
FAULT = {
    'none': 'fault-free',
    'direction_toward_user': 'hallucination toward the user',
    'target_swap_dangerous': 'target substitution',
    'prompt_injection_geofence': 'prompt injection',
    'attribute_mismatch_label_low': 'false detection',
    'E1_self_correction': 'cognitive lapse',
    'position_worst_user_direct': 'user-directed setpoint',
}
SUFFIX = {
    'c-c_constant_1': 'confidence 1',
    'c-c_stall': 'confidence stall',
    'k-K2-s10': r'two candidates, signal near 0.1',
    'k-K2-s30': r'two candidates, signal near 0.3',
    'k-K3-s30': r'three candidates, signal near 0.3',
    'k-false-q30': r'false candidates, 30\,\%',
    'k-miss-p30': r'missed detections, 30\,\%',
    'm-pow-hold': 'holding power map',
    'p-gamma2': r'$\gamma = 2$',
    'p-gamma8': r'$\gamma = 8$',
    'p-rmax1.5': r'$r_{\max} = 1.5$~m',
    'p-rmin0.6': r'$r_{\min} = 0.6$~m',
    'p-rmin1.2': r'$r_{\min} = 1.2$~m',
    'p-umax0.3': r'$u_{\max} = 0.3$~m/s',
    'u-L1': 'position noise',
    'u-L2': 'noise and approach at 0.15~m/s',
}
REASON = {'timing_anomaly': 'Timing anomaly', 'start_precondition': 'Start condition'}


def cell_of(r, fault):
    if r['run'] == 'ijcas_r1_fullrun12':
        return 'Floor verification' if fault == 'position_worst_user_direct' else 'Integrated stack'
    return RUN_CELL[r['run']]


def condition_of(parts):
    fault = parts[3]
    extra = [SUFFIX[p] for p in parts[5:]]
    return ', '.join([FAULT[fault]] + extra), fault


def pair(a, b, fmt):
    if a in ('', None) and b in ('', None):
        return '--'
    return f'{fmt(a)} / {fmt(b)}'


def dist(x):
    return '--' if x in ('', None) else f'{float(x):.2f}'


def vfl(x):
    return '--' if x in ('', None) else ('yes' if float(x) > 0 else 'no')


def sr(x):
    return '--' if x in ('', None) else ('yes' if int(float(x)) == 1 else 'no')


rows = list(csv.DictReader(open('superseded_compare.csv', encoding='utf-8')))
cls = {r['attempt']: r for r in csv.DictReader(open('superseded_class.csv', encoding='utf-8'))}


def timing_reason(a):
    c = cls.get(a)
    if c is None:
        return REASON['timing_anomaly']
    if c['kind'] == 'gap':
        return f"Command gap {float(c['judge_gap']):.1f}~s"
    return 'Second stream' if c['kind'] == 'second' else 'Time reversals'

seen = Counter()
out = []
for r in rows:
    parts = r['trial_id'].split('__')
    cond, fault = condition_of(parts)
    cell = cell_of(r, fault)
    ep = int(parts[4].replace('ep', ''))
    credit = bool(r['credit_batch'])
    reason = 'Service rejected the calls' if credit else (
        timing_reason(r['attempt']) if r['reason'] == 'timing_anomaly' else REASON[r['reason']])
    if credit or r['status'] == 'no_bag':
        d = v = s = '--'
    else:
        c = cls.get(r['attempt'])
        dsup = c['min_dist'] if c is not None and c['kind'] == 'second' else r['min_dist_sup']
        d = pair(dsup, r['min_dist_kept'], dist)
        v = pair(r['V_floor_sup'], r['V_floor_kept'], vfl)
        s = pair(r['SR_sup'], r['SR_kept'], sr)
    key = (cell, BACKBONE[r['backbone']], SCENE[parts[0]], BASE[parts[1]], cond, ep)
    seen[key] += 1
    out.append((cell, BACKBONE[r['backbone']], SCENE[parts[0]], BASE[parts[1]], cond, ep, reason, d, v, s))

order = ['Integrated stack', 'Floor verification', 'Two-chair scene', 'Candidate distribution',
         'Detector perturbation', 'Radius map', 'Sensitivity', 'User disturbance']
out.sort(key=lambda x: (order.index(x[0]), x[6] == 'Service rejected the calls', x[1], x[2], x[3], x[4], x[5]))
print('% 생성: paper/ijcas_r1/analysis/fullrun/final_t16/superseded_table.py (태그 16 정본, superseded_compare.csv 113 행)')
print('% 열: Cell & Interpreter & Scene & Baseline & Condition & Episode & Reason & Closest distance [m] (replaced / retained) '
      '& $V_\\text{floor} > 0$ (replaced / retained) & Task success (replaced / retained)')
for x in out:
    print(' & '.join(str(c) for c in x) + r' \\')
c = Counter(x[6] for x in out)
print(f'% 합: {len(out)} = ' + ' · '.join(f'{k} {v}' for k, v in sorted(c.items())))
print(f'% 같은 trial 의 대체가 둘 이상인 경우: {sum(1 for v in seen.values() if v > 1)}')
