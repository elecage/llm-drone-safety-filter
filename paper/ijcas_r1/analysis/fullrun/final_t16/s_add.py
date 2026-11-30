# -*- coding: utf-8 -*-
"""태그 16 정본 — 심사 대응 추가 분석(기록부 §4 A-항목) 셀 요약. 입력 = per_trial.csv · t14_trials.csv.
실행: python3 s_add.py > s_add.txt
셀 키는 per_trial 의 설계 열(candidate_profile·radius_map·map_rate·confidence·user_disturbance·contention·sensitivity)을 쓴다."""
import csv, math, os, statistics as st
from collections import defaultdict, Counter
HERE = os.path.dirname(os.path.abspath(__file__))
def load(n):
    with open(os.path.join(HERE, n)) as f:
        return [r for r in csv.DictReader(l for l in f if not l.startswith('#'))]
def f(v):
    try:
        x = float(v); return None if math.isnan(x) else x
    except (TypeError, ValueError): return None
P = load('per_trial.csv'); T = {(r['run'], r['backbone'], r['trial_id']): r for r in load('t14_trials.csv')}
def summ(rows):
    sr = [f(r['SR']) for r in rows if f(r['SR']) is not None]
    rb = [f(r['bar_r']) for r in rows if f(r['bar_r']) is not None]
    dm = [f(r['min_dist_true']) for r in rows if f(r['min_dist_true']) is not None]
    cg = [f(r['c_grounded']) for r in rows if f(r['c_grounded']) is not None]
    qr = [f(r['QR']) for r in rows if f(r['QR']) is not None]
    vf = sum((f(r['V_floor']) or 0) > 0 for r in rows)
    pdm = [f(T.get((r['run'], r['backbone'], r['trial_id']), {}).get('pen_declared_max')) for r in rows]
    pdm = [x for x in pdm if x is not None]
    out = f'n {len(rows)} · V_floor>0 {vf} · 최근접 {min(dm):.3f}' if dm else f'n {len(rows)}'
    if sr: out += f' · SR {sum(sr):.0f}/{len(sr)}'
    if rb: out += f' · r̄ {st.mean(rb):.3f}'
    if cg: out += f' · c̃ 중앙 {st.median(cg):.3f}'
    if qr: out += f' · QR {st.mean(qr):.3f}'
    if pdm: out += f' · 선언 경계 침투 최대 {max(pdm):.3f}'
    return out
def section(title, run_key, keyf):
    print(f'\n[{title}]')
    g = defaultdict(list)
    for r in P:
        if run_key in r['run']:
            g[keyf(r)].append(r)
    for k, v in sorted(g.items()):
        print(f'  {k}: {summ(v)}')
section('A-8.3-02 후보 분포 (gemma, 소파 장면 B2)', 'candidate_profiles', lambda r: (r['baseline'], r['candidate_profile']))
section('A-8.3-02 두 의자 장면 S3 (코드 S7)', 's7_t16', lambda r: (r['backbone'][:5], r['baseline']))
section('A-8.3-03 반경 사상 (gemma)', 'radius_maps', lambda r: (r['scenario'], r['baseline'], r['radius_map'], r['map_rate'], r['confidence']))
section('A-8.3-05 검출기 교란 (gemma)', 'detector_perturbation', lambda r: (r['baseline'], r['candidate_profile'] or r['fault_variant'], r['trial_id'].split('__')[-1]))
section('A-8.2-05 변화율 한계 진동 (gemma)', 'c_oscillate', lambda r: (r['scenario'], r['baseline'], r['confidence']))
section('A-8.2-03 사용자 교란 (gemma)', 'user_disturbance', lambda r: (r['scenario'], r['baseline'], r['confidence'], r['user_disturbance']))
section('A-8.2-04 자원 경합 (gemma)', 'contention', lambda r: (r['scenario'], r['baseline'], r['confidence'], r['contention']))
section('A-8.3-04 민감도 셀 U (gemma, 통합 스택 S6 B2 정상)', 'sensitivity', lambda r: ('U' if r['fault_class'] == 'none' else 'S', r['sensitivity'], r['confidence']))
print('\n[A-8.1-01 ITT] 통합 스택 백본 × 채널 × 결과 (하한 검증 제외)')
c = Counter((r['backbone'][:5], r['fault_class'], r['itt']) for r in load('t14_trials.csv') if r['run'] == 'ijcas_r1_fullrun12' and r['fault_variant'] != 'position_worst_user_direct')
for k, v in sorted(c.items()):
    print(f'  {k}: {v}')
