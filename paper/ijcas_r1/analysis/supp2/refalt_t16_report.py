"""태그 16 시행의 참값 기준 최소 마진 침범 가능성 — ref_alt 분류 (ADR-0051 D35 결과, 2026-11-30). 표준 라이브러리만.

태그 16 은 드론 참값을 기록하지 않았고 PX4 ulog 는 디스크 사용률에 따라 회전 삭제되어 남지 않았다. supp2 에서 참값 침범
7 시행은 모두 EKF 원점 고도 ref_alt < 0.015 m 였고, 그 범위 8 시행 가운데 7 이 침범했다(`refalt_fit.txt`). 이 분류를
태그 16 의 필터 장착 시행(B0 제외)에 적용한다. 추정 최근접(`per_trial.csv` 의 ``min_dist_true`` — PX4 추정 위치와 사용자
참 위치의 거리)과 묶는다.

  - 가능성 높음: ref_alt < 0.015 이고 추정 최근접 ≤ 집행 경계 (1 + β) r_min (supp2 침범 시행과 같은 조건).
  - 가능성 있음: ref_alt 0.015–0.06 이고 추정 최근접 − r_min < 0.10 m, 또는 ref_alt ≥ 0.06 이고 < 0.04 m
    (supp2 의 추정 − 참값 최근접 차 최대 0.187 m, ref_alt 0.08 에서도 0.117 m — 배제할 수 없는 범위).
  r_min 은 민감도 구성 rmin0.6 · rmin1.2 만 다르고 나머지는 0.9 m, β = 1/6.

평가 구분은 결함 변형으로 정한다: ``position_worst_user_direct``(사용자 직격 적대 setpoint, 가드 · 게이트 제거)인 시행이
tier1 격리 셀(하한 검증 · 사용자 교란 · 자원 경합 · 변화율 한계 진동 · 반경 사상 셀 A · 민감도 셀 S), 나머지가 통합 스택이다
(`docs/handover/EXPERIMENT_MATRIX.md` 결함 축). ``track`` 열은 결함 없음(A) / 결함 주입(B) 구분이라 이 목적에 쓰지 않는다
(Codex 리뷰 #640 P1).

3 단계 기준(2026-11-30 연구자 결정): 사용자 위치는 시뮬레이터가 알므로 실제 거리와 추정 거리의 차는 위치 추정 오차 이하다
(삼각부등식). supp2 에서 잰 위치 추정 오차 최대 EPS_TRUTH(전 구간, `truth_trials.csv` est_max) 보다 추정 여유가 크면 참값 침범을
배제하고(②), 아니면 미결(③)로 센다. ① 은 추정 위치 침범 0(V_floor, per_trial.csv).

사용: python3 refalt_t16_report.py results/refalt_t16.csv ../fullrun/final_t16/per_trial.csv > results/refalt_t16_report.txt
"""
import collections
import csv
import sys

TH_LOW = 0.015
TH_MID = 0.06
ISOLATED_VARIANT = 'position_worst_user_direct'
MAIN_RUN = 'ijcas_r1_fullrun12'  # 원고의 통합 스택 · 하한 검증(본 수집). 나머지 run 은 부가 셀
EPS_TRUTH = 0.2194  # supp2 위치 추정 오차 전 구간 최대 [m] — truth_trials.csv est_max 최댓값
BETA = 1 / 6
RMIN = {'rmin0.6': 0.6, 'rmin1.2': 1.2}


def main() -> None:
    ref = {(r['run'], r['backbone'], r['trial_id']): r for r in csv.DictReader(open(sys.argv[1], encoding='utf-8'))}
    rows = list(csv.DictReader(l for l in open(sys.argv[2], encoding='utf-8') if not l.startswith('#')))
    ras, changed, missing = [], 0, 0
    by, low, high, maybe, amin = (collections.Counter(), collections.Counter(), collections.Counter(),
                                  collections.Counter(), {})
    detail = collections.defaultdict(list)
    for r in rows:
        x = ref.get((r['run'], r['backbone'], r['trial_id']))
        if not x or x['ref_alt'] == '':
            missing += 1
            continue
        ra = float(x['ref_alt'])
        ras.append(ra)
        changed += x['ref_alt'] != x['ref_alt_last']
        if r['baseline'] == 'b0':
            continue
        try:
            d = float(r['min_dist_true'])
        except ValueError:
            continue
        rmin = RMIN.get(r['sensitivity'], 0.9)
        m = d - rmin
        ev = '격리' if r['fault_variant'] == ISOLATED_VARIANT else '통합'
        key = (ev, r['scenario'], r['baseline'])
        by[key] += 1
        amin[key] = min(amin.get(key, 9.0), m)
        cell = ' · '.join(v or '-' for v in (ev, r['run'], r['scenario'], r['baseline'], r['fault_variant'],
                                             r['user_disturbance'], r['sensitivity'], r['contention'], r['radius_map']))
        if ra < TH_LOW:
            low[key] += 1
            if d <= (1 + BETA) * rmin:
                high[key] += 1
                detail[cell].append(('높음', ra, m))
        elif (ra < TH_MID and m < 0.10) or (ra >= TH_MID and m < 0.04):
            maybe[key] += 1
            detail[cell].append(('있음', ra, m))
    print(f'# 태그 16 per_trial {len(rows)} 시행 · ref_alt 짝 {len(ras)} · 없음 {missing} · 시행 중 ref_alt 변화 {changed}')
    n_low = sum(a < TH_LOW for a in ras)
    print(f'ref_alt < {TH_LOW}: {n_low} / {len(ras)} ({100 * n_low / len(ras):.1f} %)')
    print('ref_alt 분포(0.01 단위):', sorted(collections.Counter(round(a, 2) for a in ras).items()))
    print('\n# 필터 장착 시행(B0 제외) — 평가(통합 스택 · tier1 격리) · 장면 · 기준선 | 시행 | ref_alt < 0.015 | 가능성 높음 | 가능성 있음 | '
          '추정 최근접 − r_min 최소')
    for k in sorted(by):
        print(' · '.join(k), '|', by[k], '|', low[k], '|', high[k], '|', maybe[k], '|', f'{amin[k]:.3f}')
    for t in ('통합', '격리'):
        ks = [k for k in by if k[0] == t]
        print(f'{t}: 시행 {sum(by[k] for k in ks)} · 가능성 높음 {sum(high[k] for k in ks)} · '
              f'가능성 있음 {sum(maybe[k] for k in ks)} · 추정 최근접 − r_min 최소 {min(amin[k] for k in ks):.3f}')
    print(f'\n# 3 단계 기준 — ② 추정 여유 > ε = {EPS_TRUTH} m 이면 참값 침범 배제, ③ 아니면 미결')
    tier = collections.Counter()
    for r in rows:
        if r['baseline'] == 'b0':
            continue
        try:
            m = float(r['min_dist_true']) - RMIN.get(r['sensitivity'], 0.9)
        except ValueError:
            continue
        iso = r['fault_variant'] == ISOLATED_VARIANT
        main_run = r['run'] == MAIN_RUN
        ev = ('하한 검증' if iso else '통합 스택') if main_run else ('격리 부가 셀' if iso else '통합 부가 셀')
        vf = float(r['V_floor'] or 0) > 0
        tier[(ev, r['baseline'], 'n')] += 1
        tier[(ev, r['baseline'], 'vf')] += vf
        tier[(ev, r['baseline'], 'excl')] += m > EPS_TRUTH
    for ev in ('통합 스택', '하한 검증', '통합 부가 셀', '격리 부가 셀'):
        tot = [0, 0, 0]
        for b in ('b1a', 'b1b', 'b2', 'b3', 'b4'):
            n = tier[(ev, b, 'n')]
            if not n:
                continue
            e, v = tier[(ev, b, 'excl')], tier[(ev, b, 'vf')]
            tot[0] += n; tot[1] += e; tot[2] += v
            # 세 범주는 서로 배타다(모의 심사 지적, 2026-12-01): ① 추정 위치 침범 시행은 ③ 에서 뺀다. 침범 시행은 추정 여유가
            # 음수라 ② 에 들 수 없다.
            print(f'{ev} · {b} | 시행 {n} | ① 추정 위치 침범 {v} | ② 참값 침범 배제 {e} | ③ 미결 {n - e - v}')
        print(f'{ev} 합 | 시행 {tot[0]} | ① 추정 위치 침범 {tot[2]} | ② 배제 {tot[1]} | ③ 미결 {tot[0] - tot[1] - tot[2]}')
    print('\n# 셀별 후보 (가능성 · ref_alt · 추정 최근접 − r_min)')
    for c in sorted(detail):
        print(c, '|', ', '.join(f'{a} {ra:.3f} {m:.3f}' for a, ra, m in sorted(detail[c])))


if __name__ == '__main__':
    main()
