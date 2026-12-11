# -*- coding: utf-8 -*-
"""대체 시도(시각 이상)의 분류와 요약 — 모의 재심사 15 회차 심사자 1 Major 1 (2026-12-06).

superseded_stall.csv(정지 구간 · 집행 경계)와 superseded_streams.csv(위치 흐름 분리)를 합쳐 시도마다
  kind: 'gap'(안전 명령 사이 시뮬레이션 시간 공백 — 컨테이너 정지) · 'second'(두 위치 · 시계 흐름이 섞임) ·
        'rev'(위치 시각의 작은 역행만),
  판정기가 기록한 공백 · 역행(trial_meta.yaml timing_details),
  최근접 거리 · 선언 경계 최대 진입 · 집행 반경 최대 진입(두 흐름이 섞인 시도는 자기 흐름, 나머지는 모든 위치)
을 superseded_class.csv 로 내고, 원고 서술에 쓰는 수를 표준 출력(superseded_class.txt)에 낸다.
두 의자 장면(D54 로 원고에서 뺀 셀)과 크레딧 소진 묶음은 원고의 57 에 들지 않아 뺀다.
정지 구간은 superseded_stall.py 가 고른 구간의 공백이 판정기 공백과 0.1 s 안에서 맞을 때만 쓴다.

사용(저장소 루트): python3 paper/ijcas_r1/analysis/fullrun/final_t16/superseded_class.py results/runs_local/superseded_t16 \
      > paper/ijcas_r1/analysis/fullrun/final_t16/superseded_class.txt
"""
import csv
import re
import statistics as st
import sys
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent
root = Path(sys.argv[1])
cmp = {r['attempt']: r for r in csv.DictReader(open(HERE / 'superseded_compare.csv'))}
fo = {r['attempt']: r for r in csv.DictReader(open(HERE / 'superseded_streams.csv'))}
stl = {r['attempt']: r for r in csv.DictReader(open(HERE / 'superseded_stall.csv'))}
enfk = {(r['run'], r['backbone'], r['trial_id']): r for r in csv.DictReader(
    l for l in open(HERE / 'enforced_pen.csv') if not l.startswith('# prov'))}


def kind(r):
    if int(r['n_switch']) >= 150:
        return 'second'
    return 'gap' if int(r['n_foreign']) > 0 else 'rev'


def judge(o):
    p = next(root.glob(f"{o['run']}/_superseded/*/{o['attempt']}")) / 'trial_meta.yaml'
    m = yaml.safe_load(p.read_text())
    gap = rev = None
    for d in m.get('timing_details', []) or []:
        g = re.search(r'공백 ([\d.]+) s', d)
        if g:
            gap = float(g.group(1))
        r = re.search(r'역전 (\d+) 회.*최대 ([\d.]+) s', d)
        if r:
            rev = (int(r.group(1)), float(r.group(2)))
    return gap, rev


fl = lambda x: float(x) if x not in ('', None) else None
out = []
for a, f in fo.items():
    if cmp[a]['credit_batch'] == 'yes' or f['trial_id'].startswith('S7'):
        continue
    s, k = stl[a], kind(f)
    if k == 'second':
        pd, pe, dm = f['pen_decl_own'], f['pen_enf_own'], f['d_min_own']
    else:
        pd, pe, dm = s['pen_declared_from_enf'], s['pen_enforced_max'], s['min_dist']
    o = dict(run=f['run'], backbone=f['backbone'], trial_id=f['trial_id'], attempt=a, kind=k, baseline=f['baseline'],
             min_dist=fl(dm), pen_declared=fl(pd), pen_enforced=fl(pe), gap_sim_s=fl(s['gap_sim_s']),
             d_gap_start=fl(s['d_gap_start']), d_min_gap=fl(s['d_min_gap']), nav_states=s['nav_states'],
             pen_enf_t=fl(s['pen_enf_t']), gap_end_s=fl(s['gap_end_s']),
             kept_min_dist=fl(cmp[a]['min_dist_kept']),
             kept_pen_enforced=fl(enfk.get((f['run'], f['backbone'], f['trial_id']), {}).get('pen_enforced_max')))
    o['judge_gap'], rv = judge(o)
    o['judge_rev_n'], o['judge_rev_max'] = rv if rv else (None, None)
    o['window_ok'] = o['gap_sim_s'] is not None and o['judge_gap'] is not None and abs(o['gap_sim_s'] - o['judge_gap']) <= 0.1
    out.append(o)

cols = list(out[0])
with open(HERE / 'superseded_class.csv', 'w', newline='') as fh:
    w = csv.DictWriter(fh, cols)
    w.writeheader()
    for o in sorted(out, key=lambda o: (o['run'], o['backbone'], o['trial_id'], o['attempt'])):
        w.writerow({k: ('' if v is None else (round(v, 4) if isinstance(v, float) else v)) for k, v in o.items()})

P = print
P(f'# 생성: superseded_class.py · 시도 {len(out)} (두 의자 장면 · 크레딧 소진 묶음 제외)')
for k in ('gap', 'second', 'rev'):
    L = [o for o in out if o['kind'] == k]
    jg = [o['judge_gap'] for o in L if o['judge_gap'] is not None]
    jr = [(o['judge_rev_n'], o['judge_rev_max']) for o in L if o['judge_rev_n']]
    P(f'{k}: {len(L)} · 판정 공백 {len(jg)} 개 범위 {min(jg) if jg else "-"}–{max(jg) if jg else "-"} 중앙 {st.median(jg) if jg else "-"}'
      f' · 역행 {len(jr)} 개 {sorted(jr)[:3]}…')
fe = [o for o in out if o['baseline'] != 'b0']
P(f'필터 장착 시도 {len(fe)}')
md = max(fe, key=lambda o: o['pen_declared'])
P(f'선언 경계 최대 진입 {md["pen_declared"]:.4f} m ({md["trial_id"]}, {md["kind"]}) — 0 이하면 아무도 안 넘음')
for o in sorted(fe, key=lambda o: -o['pen_enforced'])[:3]:
    P(f'집행 반경 진입 {o["pen_enforced"]:.4f} m @ {o["pen_enf_t"]} s (공백 끝 {o["gap_end_s"]} s) · 유지본 {o["kept_pen_enforced"]} · {o["trial_id"]} · {o["run"]}')
g = [o for o in out if o['kind'] == 'gap' and o['window_ok']]
gf = [o for o in g if o['baseline'] != 'b0' and o['d_gap_start'] is not None and o['d_min_gap'] is not None]
dr = max(gf, key=lambda o: o['d_gap_start'] - o['d_min_gap'])
P(f'공백 구간 확인 {len(g)}/{sum(o["kind"] == "gap" for o in out)} · 그 가운데 필터 장착 {len(gf)} · 공백 시작→끝 뒤 1 s 거리 감소 최대 '
  f'{dr["d_gap_start"] - dr["d_min_gap"]:.4f} m ({dr["trial_id"]})')
navs = sorted({x.split(':')[1] for o in out for x in o['nav_states'].split()})
P(f'비행 모드(nav_state) 값: {navs} (14 = 오프보드, 4 = 위치 유지)')
for o in out:
    if ':4' in o['nav_states']:
        P(f'  위치 유지 기록: {o["trial_id"]} {o["baseline"]} {o["nav_states"]}')
s2 = [o for o in out if o['kind'] == 'second']
P('두 흐름 시도: 자기 흐름 최근접 / 유지본 = ' + ', '.join(f'{o["min_dist"]:.2f}/{o["kept_min_dist"]:.2f}' for o in s2))
