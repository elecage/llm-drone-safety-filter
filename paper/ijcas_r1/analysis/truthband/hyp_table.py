# -*- coding: utf-8 -*-
"""참값 띠 기준 따름정리 5 가정 표 (외부 모의 심사 7 회차 Major 1, 2026-12-04). 표준 라이브러리만.

입력: run_truthband.sh 가 만든 <셀>.csv(truth_error.py 열 + truth_hyp.py 의 _tb 열). 필터 있는 기준선만(B0 제외).
셀마다 한 줄, 종전 표(assumption_table.py, 추정 띠)와 나란히:
  시행 · 띠 진입(추정 / 참값) · H1(전 계산 시각 ε < r_min) · H5(띠 안 · 밖 위반 0) · H9 시작(g_0 ≥ 0) · 전달(첫 계산 뒤 티어 0 정지 없음)
  · 띠 안 정지 · 참값 띠에 든 시행 가운데 H7 · H8 · 둘 다 · 결론 성립 · 모든 가정 성립 · 판정 불가 · 참값 r_min 침범.
실행: .venv/bin/python paper/ijcas_r1/analysis/truthband/hyp_table.py > paper/ijcas_r1/analysis/truthband/hyp_table.md
2026-12-06(모의 재심사 15 회차 새 심사자 M2 · 심사자 2 m9): `--sup` 이면 H7 · H8 · 둘 다 · 결론 성립 · 모든 가정을 표본 간
허용치를 더한 ē(truth_hyp.py 의 _sup 열)로 센다. 모든 가정 = verdict_tb 가 1 이고, 띠에 들었으면 H7 · H8 이 _sup 로도 성립.
충족 시행의 최소 여유(H7 [m/s] · H8 [m])를 함께 낸다.
  .venv/bin/python paper/ijcas_r1/analysis/truthband/hyp_table.py --sup > paper/ijcas_r1/analysis/truthband/hyp_table_sup.md
"""
import sys
import csv
from pathlib import Path

HERE = Path(__file__).resolve().parent
CELLS = [
    ('floor_nominal', '하한 검증 · 명목 β · 정지 · 접근', 'Floor verification, nominal $\\beta$'),
    ('cellA_F', '셀 A F · 격리 · β 0.35', 'Isolated, $\\beta = 0.35$'),
    ('cellA_U', '셀 A U · 통합 소파 · β 0.35', 'Integrated, $\\beta = 0.35$'),
    ('conf_user_c1', '셀 C · 신뢰도 1 사용자 쪽 · 명목 β', 'Confident toward user, nominal $\\beta$'),
    ('conf_user_b035', '셀 C′ · 신뢰도 1 사용자 쪽 · β 0.35', 'Confident toward user, $\\beta = 0.35$'),
    ('wheelchair', '셀 C3 · 휠체어 지시 대상 · 명목 β', 'Wheelchair as referent, nominal $\\beta$'),
    ('gt_compare', '실험 B · 통합 B0–B4 · 명목 β', 'Integrated stack, B1a--B4, nominal $\\beta$'),
    ('baro', '셀 D · 기압계 · 명목 β', 'Barometer as height source, nominal $\\beta$'),
    ('conf_ablation', '셀 E · 신뢰도 출처 · B4 · 명목 β', 'Confidence sources, B4, nominal $\\beta$'),
    ('far_view', '셀 G1 · 먼 관측 지점 · 명목 β', 'Farther viewpoint, nominal $\\beta$'),
    ('fixed_g23', '셀 G23 · 중간 고정 마진 · 명목 β', 'Intermediate fixed margins, mug and two-chair, nominal $\\beta$'),
    ('cellH', '셀 H · 머그컵 · 두 의자 · β 0.35', 'Integrated, mug and two-chair, $\\beta = 0.35$'),
    # 2026-12-05 §16.47 ESM · 본문 대조: 정지 사용자(840 에 듦)와 접근 사용자(0.1 m/s)를 나눔
    ('cellL:none', '셀 L · 격리 · 고도 한계 · 정지 사용자 · β 0.35', 'Isolated, altitude limit, stationary user, $\\beta = 0.35$'),
    ('cellL:A10', '셀 L · 격리 · 고도 한계 · 접근 0.1 m/s · β 0.35', 'Isolated, altitude limit, user approaching at 0.1~m/s, $\\beta = 0.35$'),
    # 2026-12-05 §16.46 셀 K · J · M(세 모델 셀은 한 줄로 합침)
    (('cellK_gemma', 'cellK_llama', 'cellK_gpt'), '셀 K · 통합 축소 반복 · 세 모델 · β 0.35', 'Integrated, three models, $\\beta = 0.35$'),
    (('cellJ_gemma', 'cellJ_llama', 'cellJ_gpt'), '셀 J · 정상 상대 방향 명령 · 세 모델 · β 0.35', 'Relative directions, three models, $\\beta = 0.35$'),
    ('cellM', '셀 M · 고정 마진 · 소파 · β 0.35', 'Fixed margins, sofa, $\\beta = 0.35$'),
    # 2026-12-06 셀 N(ADR-0051 D51) — 측정 버퍼에서 빠졌던 대상 바꿔치기 · 속성 오검출, 세 모델
    (('cellN_gemma', 'cellN_llama', 'cellN_gpt'), '셀 N · 통합 · 바꿔치기 · 속성 오검출 · 세 모델 · β 0.35', 'Integrated, substitution and false detection, three models, $\\beta = 0.35$'),
    # 2026-12-06 셀 O(ADR-0051 D53) — 확신 관측 뒤 지시 대상 없는 사용자 쪽 이동, 세 모델
    (('cellO_gemma', 'cellO_llama', 'cellO_gpt'), '셀 O · 통합 · 확신 관측 뒤 이동 · 세 모델 · β 0.35', 'Integrated, confident observation then move, three models, $\\beta = 0.35$'),
    # 2026-12-06 셀 P(ADR-0051 D53) — 천장 있는 방, 고도 한계 경고만(GF 1), 정지 · 접근 0.1 m/s
    ('cellP:none', '셀 P · 격리 · 천장 · 정지 사용자 · β 0.35', 'Isolated, ceiling, stationary user, $\\beta = 0.35$'),
    ('cellP:A10', '셀 P · 격리 · 천장 · 접근 0.1 m/s · β 0.35', 'Isolated, ceiling, user approaching at 0.1~m/s, $\\beta = 0.35$'),
    # 2026-12-07 셀 Q(ADR-0051 D76) — 시변 합성 신뢰도. cellQ.csv 를 기준선 · 프로파일로 나눈 cellQ_b1a · cellQ_step · cellQ_osc
    ('cellQ_b1a', '셀 Q · 격리 · B1a 대조 · β 0.35', 'Isolated, B1a alongside the time-varying cell, $\\beta = 0.35$'),
    ('cellQ_step', '셀 Q · 격리 · B2 신뢰도 계단 상승 · β 0.35', 'Isolated, B2, confidence stepped up, $\\beta = 0.35$'),
    ('cellQ_osc', '셀 Q · 격리 · B2 신뢰도 진동 · β 0.35', 'Isolated, B2, confidence alternating at the rate bound, $\\beta = 0.35$'),
]


def i(v):
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return None


def f(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def frac(rows, key, want=1):
    vals = [i(r.get(key)) for r in rows]
    vals = [v for v in vals if v is not None]
    return f'{sum(1 for v in vals if v == want)}/{len(vals)}' if vals else '--'


def line(name):
    names = name if isinstance(name, tuple) else (name,)
    level = None
    if len(names) == 1 and ':' in names[0]:
        names, level = (names[0].split(':')[0],), names[0].split(':')[1]
    paths = [HERE / f'{n}.csv' for n in names]
    if not all(p.exists() for p in paths):
        return None
    rows = [r for p in paths for r in csv.DictReader(open(p, encoding='utf-8'))
            if r.get('baseline') != 'b0' and not r.get('note') and r.get('n_cmd_tb') not in ('', None)
            and not (names[0].startswith('cellN') and r.get('bag_status') == 'fault_not_applicable')  # 셀 N 은 결함이 적용되지 않은 GPT-4o 20 시행을 뺀다(연구자 2026-12-06). 다른 셀은 원고 표 그대로
            and (level is None or r.get('level') == level)]
    n = len(rows)
    est_band = sum(1 for r in rows if (i(r.get('band_n')) or 0) > 0)
    tb = [r for r in rows if i(r.get('entered_band_tb')) == 1]
    sx = '_sup' if SUP else ''
    both = [r for r in tb if i(r.get(f'h7{sx}_tb')) == 1 and i(r.get(f'h8{sx}_tb')) == 1]
    held = sum(1 for r in both if i(r.get('bound_held_tb')) == 1)
    deliv = [r for r in rows if r.get('h9_delivery_tb') not in ('', None)]
    hold_band = sum(1 for r in rows if (i(r.get('hold_in_band_tb')) or 0) > 0)
    allok = [r for r in rows if i(r.get('verdict_tb')) == 1
             and (i(r.get('entered_band_tb')) != 1 or (i(r.get(f'h7{sx}_tb')) == 1 and i(r.get(f'h8{sx}_tb')) == 1))]
    undecided = sum(1 for r in rows if r.get('verdict_tb') in ('', None))
    below = sum(1 for r in rows if (f(r.get('min_dist_truth')) or 9) < 0.9)
    h5 = sum(1 for r in rows if (i(r.get('h5_viol_tb')) or 0) == 0)
    return dict(n=n, est_band=est_band, tb=len(tb), h1=frac(rows, 'h1_tb'), h5=f'{h5}/{n}', h9=frac(rows, 'h9_init_tb'),
                deliv=f'{sum(1 for r in deliv if i(r.get("h9_delivery_tb")) == 1)}/{len(deliv)}', hold_band=hold_band,
                h7=frac(tb, f'h7{sx}_tb'), h8=frac(tb, f'h8{sx}_tb'),
                s7=min((v for v in (f(r.get(f'slack7{sx}_tb')) for r in both) if v is not None), default=None),
                s8=min((v for v in (f(r.get(f'slack8{sx}_tb')) for r in both) if v is not None), default=None), both=len(both), held=f'{held}/{len(both)}' if both else '--',
                allok=len(allok), undecided=undecided, below=f'{below}/{n}',
                allok_below=sum(1 for r in allok if (f(r.get('min_dist_truth')) or 9) < 0.9),
                eps=max((f(r.get('eps_tb')) or 0) for r in rows) if rows else None,
                ebar=max((f(r.get('e_bar_tb')) or 0) for r in tb) if tb else None,
                vmax=max((f(r.get('v_max_true_tb')) or 0) for r in rows) if rows else None)


SUP = '--sup' in sys.argv


def main():
    hdr = ('| 셀 | 시행 | 띠 진입 추정/참값 | H1 | H5 | H9 시작 | 전달(정지 없음) | 띠 안 정지 시행 | H7 | H8 | 둘 다 | 결론 성립 '
           '| 모든 가정 | 판정 불가 | 침범 | 모든 가정 성립 시행의 침범 | ε 최대 | 참값 띠 ē 최대 | 참 속력 최대 | 충족 최소 여유 H7 · H8 |')
    if SUP:
        print('<!-- --sup: H7 · H8 · 둘 다 · 결론 성립 · 모든 가정은 표본 간 허용치를 더한 ē 로 셈 -->')
    print(hdr)
    print('|' + '---|' * (hdr.count('|') - 1))
    tex = []
    for name, ko, en in CELLS:
        d = line(name)
        if d is None:
            print(f'| {ko} | (자료 없음) |')
            continue
        print(f"| {ko} | {d['n']} | {d['est_band']}/{d['tb']} | {d['h1']} | {d['h5']} | {d['h9']} | {d['deliv']} | {d['hold_band']} "
              f"| {d['h7']} | {d['h8']} | {d['both']} | {d['held']} | {d['allok']} | {d['undecided']} | {d['below']} | {d['allok_below']} "
              f"| {d['eps']:.3f} | {'' if d['ebar'] is None else format(d['ebar'], '.3f')} | {d['vmax']:.3f} "
              f"| {'' if d['s7'] is None else d['s7']} · {'' if d['s8'] is None else d['s8']} |")
        tex.append(f"{en} & {d['n']} & {d['tb']} & {d['h1']} & {d['h5']} & {d['h9']} & {d['deliv']} & {d['h7']} & {d['h8']} & "
                   f"{d['both']} & {d['held']} & {d['allok']} & {d['below']} \\\\")
    print('\n```latex')
    print('\n'.join(tex))
    print('```')


if __name__ == '__main__':
    main()
