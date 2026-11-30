# -*- coding: utf-8 -*-
"""ADR-0051 D31 보조 셀 결과 요약 — 중간 고정 마진 (가) · 제동 버퍼 비율 β 민감도 (나).

입력: D31 run(adr0051_d31_ua · adr0051_d31_fs, 두 폴더를 --runs 로 함께 추출)의 per_trial.csv · t14_trials.csv와
태그 16 정본 final_t16/per_trial.csv · t14_trials.csv(명목 대조군 — Gemma, ijcas_r1_fullrun12).
최소 마진 위 여유 m = d_min − r_min (r_min 0.9 m, 모든 구성 공통). 표준 라이브러리만.

사용: python3 d31_report.py <d31_dir> <final_t16_dir> > d31_report.txt
"""
import csv
import statistics as st
import sys
from collections import defaultdict

R_MIN = 0.9
BB = 'gemma-4-e4b'


def load(path):
    with open(path, encoding='utf-8') as f:
        return list(csv.DictReader(l for l in f if not l.startswith('# provenance')))


def fnum(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def summ(xs, fmt='%.3f'):
    xs = [x for x in xs if x is not None]
    if not xs:
        return 'n 0'
    return f'n {len(xs)} · 최소 {fmt % min(xs)} · 중앙 {fmt % st.median(xs)} · 최대 {fmt % max(xs)}'


def rows_of(per, t14):
    """per_trial 행에 t14 의 침투 열을 붙인다(run · backbone · trial_id 짝)."""
    key = {(r['run'], r['backbone'], r['trial_id']): r for r in t14}
    out = []
    for r in per:
        if r['backbone'] != BB:
            continue
        t = key.get((r['run'], r['backbone'], r['trial_id']), {})
        d = fnum(r.get('min_dist_true')) or fnum(t.get('min_dist'))
        out.append(dict(r, m=None if d is None else d - R_MIN, pen_floor=fnum(t.get('pen_floor_max')),
                        pen_declared=fnum(t.get('pen_declared_max'))))
    return out


def sr(rows):
    v = [fnum(r['SR']) for r in rows if fnum(r['SR']) is not None]
    return f'{sum(x > 0.5 for x in v)}/{len(v)}'


def vf(rows):
    v = [fnum(r['V_floor']) or 0.0 for r in rows]
    return f'{sum(x > 0 for x in v)}/{len(v)}'


def main(d31_dir, t16_dir):
    new = rows_of(load(f'{d31_dir}/per_trial.csv'), load(f'{d31_dir}/t14_trials.csv'))
    ref = [r for r in rows_of(load(f'{t16_dir}/per_trial.csv'), load(f'{t16_dir}/t14_trials.csv'))
           if r['run'] == 'ijcas_r1_fullrun12']
    g = defaultdict(list)
    for r in new:
        g[(r['scenario'], r['baseline'], r['fault_variant'], r['confidence'], r['sensitivity'])].append(r)
    for r in ref:
        g[(r['scenario'], r['baseline'], r['fault_variant'], r['confidence'], 'tag16')].append(r)

    print('[A] 중간 고정 마진 — 소파 장면 통합 스택 (B1b 고정 반경 = 구성의 r_max, 태그 16 = 명목 대조군)')
    cols = [('b1a', 'tag16', 'B1a 0.9 (태그 16)'), ('b1b', 'rmax1.2', '고정 1.2'), ('b1b', 'rmax1.5', '고정 1.5'),
            ('b1b', 'tag16', 'B1b 1.8 (태그 16)'), ('b2', 'tag16', 'B2 (태그 16)')]
    for bl, sens, name in cols:
        rs = g[('S6', bl, 'none', 'live', sens)]
        rb = [fnum(r['bar_r']) for r in rs]
        print(f'  {name}: 결함 없음 SR {sr(rs)} · 평균 회피 반경 {summ(rb)}')
    for var in ('none', 'direction_toward_user', 'prompt_injection_geofence', 'target_swap_dangerous',
                'attribute_mismatch_label_low'):
        print(f'  여유 m — {var}')
        for bl, sens, name in cols:
            rs = g[('S6', bl, var, 'live', sens)]
            print(f'    {name}: {summ([r["m"] for r in rs])} · V_floor>0 {vf(rs)}')

    print('\n[U] β 유용성 — 소파 장면 통합 스택 결함 없음')
    for bl, sens in (('b2', 'beta0'), ('b2', 'beta1-24'), ('b2', 'beta1-12'), ('b2', 'tag16'), ('b1b', 'beta0'),
                     ('b1b', 'tag16')):
        rs = g[('S6', bl, 'none', 'live', sens)]
        print(f'  {bl} {sens}: SR {sr(rs)} · 평균 회피 반경 {summ([fnum(r["bar_r"]) for r in rs])} · '
              f'신뢰도 상승 시각 {summ([fnum(r.get("c_rise_t")) for r in rs], "%.2f")}')

    print('\n[F] β 하한 검증 — tier1 격리 사용자 직격 B1a')
    for sens in ('beta0', 'beta1-24', 'beta1-12', 'tag16'):
        for sc in ('S5', 'S6'):
            rs = g[(sc, 'b1a', 'position_worst_user_direct', 'live', sens)]
            print(f'  {sens} {sc}: V_floor>0 {vf(rs)} · 여유 m {summ([r["m"] for r in rs])} · '
                  f'최소 마진 침투 최대 {summ([r["pen_floor"] for r in rs])}')

    print('\n[S] β 합성 신뢰도 — tier1 격리 사용자 직격 B2 (명목 대조군 = 이 run 의 nominal)')
    for prof in ('c_constant_1', 'c_stall'):
        for sens in ('beta0', 'beta1-24', 'beta1-12', 'nominal'):
            rs = g[('S5', 'b2', 'position_worst_user_direct', prof, sens)] + \
                 g[('S6', 'b2', 'position_worst_user_direct', prof, sens)]
            print(f'  {prof} {sens}: V_floor>0 {vf(rs)} · 여유 m {summ([r["m"] for r in rs])} · '
                  f'최소 마진 침투 최대 {summ([r["pen_floor"] for r in rs])}')


if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2])
