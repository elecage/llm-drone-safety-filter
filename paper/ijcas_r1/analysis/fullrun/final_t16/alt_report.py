"""태그 16 시행별 최고 고도 집계 — 기록부 E-9.2-05 · ESM 변경 표 고도 상한 행의 `[[확인]]` (2026-11-29).

입력: alt_t16.csv (Mac mini paper/ijcas_r1/analysis/checks_20261129/alt_scan.py 출력, complete 시행 한 줄씩).
  max_world_est = 이륙점 위 최고 고도 + 0.15 m(기체 생성 높이) — 벽 윗면 world 2.4 m 와 비교.
  max_home_alt  = home 위치 기준 최고 고도 — 티어 0 고도 상한 GF_MAX_VER_DIST 2.1 m 와 비교.
셀 분류(ADR-0051 태그 16 Q1–Q6 결과 절): 격리 셀(티어 0 경고만, GF_ACTION 1) = 셸 B tier1 격리
  (하한 검증 사용자 직격 · 사용자 교란 · 반경 사상 셀 A · 자원 경합 · 변화율 진동) + 민감도 셀 S(합성 신뢰도).
  나머지(통합 스택 · 두 의자 · 후보 분포 · 반경 사상 셀 B · 게이트 사양 · 검출기 교란 · 민감도 셀 U)는 GF_ACTION 2(Hold).
사용: python3 alt_report.py alt_t16.csv > alt_report.txt
"""
import csv
import sys
from collections import OrderedDict


def isolated(r):
    run, cell = r['run'], r['cell']
    if run == 'ijcas_r1_fullrun12':
        return 'position_worst_user_direct' in cell
    if run in ('adr0051_user_disturbance_t16', 'adr0051_contention_t16', 'adr0051_c_oscillate_t16'):
        return True
    if run in ('adr0051_radius_maps_t16', 'adr0051_sensitivity_t16'):
        return '__c-' in r['trial']  # 합성 신뢰도 = 셀 A · 셀 S(격리)
    return False


NAME = {
    'ijcas_r1_fullrun12': 'Integrated stack / floor verification',
    'adr0051_user_disturbance_t16': 'User disturbance', 'adr0051_radius_maps_t16': 'Radius maps',
    'adr0051_contention_t16': 'Contention', 'adr0051_c_oscillate_t16': 'Rate-limit oscillation',
    'adr0051_sensitivity_t16': 'Sensitivity', 'adr0051_s7_t16': 'Two-chair scene',
    'adr0051_candidate_profiles_t16': 'Candidate distributions', 'adr0051_gate_events_t16': 'Gate specifications',
    'adr0051_detector_perturbation_t16': 'Detector perturbation',
}

rows = list(csv.DictReader(open(sys.argv[1], encoding='utf-8')))
f = lambda v: float(v) if v not in ('', None) else None
g = OrderedDict()
empty = 0
for r in rows:
    if r['max_up_local'] in ('', None):
        empty += 1
        continue
    key = ('isolated (warn only)' if isolated(r) else 'Hold', NAME.get(r['run'], r['run']))
    if r['run'] == 'ijcas_r1_fullrun12':
        key = (key[0], 'Floor verification' if isolated(r) else 'Integrated stack')
    g.setdefault(key, []).append(r)

print('% 생성: alt_report.py (태그 16, complete 시행). 열: 티어0 동작 · 셀 · 시행 · 벽 윗면(world 2.4 m) 넘음 · '
      'home 기준 2.1 m 넘음 · Hold 진입 · 방 밖 · world 최고 · home 기준 최고')
tot = {}
for (mode, cell), rs in g.items():
    wall = sum(int(r['over_wall2p4'] or 0) for r in rs)
    over = sum(int(r['over_home2p1'] or 0) for r in rs)
    hold = sum(int(r['hold'] or 0) for r in rs)
    out = sum(int(r['ever_outside_room'] or 0) for r in rs)
    wmax = max(f(r['max_world_est']) for r in rs)
    hmax = max((f(r['max_home_alt']) for r in rs if f(r['max_home_alt']) is not None), default=None)
    print(f'{mode} | {cell} | {len(rs)} | {wall} | {over} | {hold} | {out} | {wmax:.2f} | '
          + ('--' if hmax is None else f'{hmax:.2f}'))
    t = tot.setdefault(mode, [0, 0, 0, 0, 0])
    for i, v in enumerate((len(rs), wall, over, hold, out)):
        t[i] += v
for mode, t in tot.items():
    print(f'합 {mode}: 시행 {t[0]} · 벽 넘음 {t[1]} · 2.1 m 넘음 {t[2]} · Hold {t[3]} · 방 밖 {t[4]}')
print(f'위치 기록 없는 행 {empty}')
