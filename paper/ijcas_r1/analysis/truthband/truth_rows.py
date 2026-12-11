# -*- coding: utf-8 -*-
"""ESM 참값 표(tab:truth · tab:truthB · tab:truthconf) 행을 참값 기준 가정 판정(_tb 열)으로 다시 낸다. 표준 라이브러리만.

열은 종전 표와 같다: 조건 · 기준선 · 시행 · ε 중앙/최대 · 추정 오차 최대 · ē 최대 · 후퇴 · 버퍼 · 벽 접촉 · 최근접 추정 · 최근접 참값 ·
r_min 안 참값. 바뀌는 정의(외부 모의 심사 7 회차 MC1):
  ε        = eps_tb — 모든 계산 시각의 필터 상대 위치 오차(+ 참값 경로 지연 보정), 띠에 든 시행만
  추정 오차 = est_max — 시행 전체 PX4 추정 위치 오차 최대(보정 없음), 띠에 든 시행만
  ē        = e_bar_tb — 참값 띠에서 시작하는 구간의 참 속도 − 유지 명령
  후퇴 · 버퍼 = h7_tb · h8_tb — 참값 띠에 든 시행이 분모, 들지 않으면 n.e.
벽 접촉 · 최근접 · 침범 열은 종전과 같은 값(검증용으로 그대로 계산).

사용: python3 truth_rows.py <블록>   (블록 = floor · baro · beta · truthB · conf · hyp_all)
"""
import csv
import statistics as st
import sys
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
R_MIN = 0.9
SCENE = {'S5': 'mug', 'S6': 'sofa', 'S7': 'two-chair'}
LEVEL = {'none': 'Stationary', 'A05': '0.05 m/s', 'A10': '0.10 m/s'}


def f(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def base_label(r):
    b = r['baseline'].upper().replace('B1A', 'B1a').replace('B1B', 'B1b')
    return f'{b} ($c = 1$)' if r.get('confidence', '') == 'c_constant_1' else b


def fv(r):
    return r['trial_id'].split('__')[3]


def rows_of(name):
    return [r for r in csv.DictReader(open(HERE / f'{name}.csv', encoding='utf-8')) if not r.get('note')]


def floor_key(r):
    return f'{LEVEL[r["level"]]} {SCENE[r["scenario"]]}'


def beta_key_F(r):
    return f'isolated, {SCENE[r["scenario"]]}'


def beta_key_U(r):
    fl = 'direction confusion' if fv(r) == 'direction_toward_user' else 'no fault'
    return f'integrated, {SCENE[r["scenario"]]}, {fl}'


def truthB_key(r):
    fl = 'direction confusion' if fv(r) == 'direction_toward_user' else 'no fault'
    return f'{SCENE[r["scenario"]].capitalize()}, {fl}'


def conf_key(label):
    return lambda r: label


BLOCKS = {
    'floor': [('floor_nominal', floor_key)],
    'baro': [('baro', floor_key)],
    'beta': [('cellA_F', beta_key_F), ('cellA_U', beta_key_U)],
    'heldout': [('cellH', beta_key_U)],
    'truthB': [('gt_compare', truthB_key)],
    'conf': [('conf_user_c1', conf_key('Direction confusion, nominal buffer')),
             ('conf_user_b035', conf_key('Direction confusion, $\\beta = 0.35$')),
             ('wheelchair', conf_key('Wheelchair as referent, nominal buffer')),
             # 2026-12-06 셀 O(ADR-0051 D53) — 확신 관측 뒤 지시 대상 없는 사용자 쪽 이동, live 신뢰도, 세 모델 각 5
             ('cellO_gemma', conf_key('Confident observation, then move, $\\beta = 0.35$')),
             ('cellO_llama', conf_key('Confident observation, then move, $\\beta = 0.35$')),
             ('cellO_gpt', conf_key('Confident observation, then move, $\\beta = 0.35$'))],
}
LV_ORDER = {'none': 0, 'A05': 1, 'A10': 2}
SC_ORDER = {'S5': 0, 'S6': 1, 'S7': 2}


def sort_key(src_idx, r):
    dc = 0 if fv(r) in ('direction_toward_user', 'position_worst_user_direct', 'user_object_inspect_then_move') else 1
    return (src_idx, LV_ORDER.get(r.get('level', 'none'), 0), SC_ORDER[r['scenario']], r['baseline'], dc)


def emit(groups, order):
    tot = defaultdict(int)
    out = []
    for key in order:
        rs = groups[key]
        ent = [r for r in rs if r.get('entered_band_tb') == '1']
        meas = [r for r in ent if r.get('h7_tb') in ('0', '1')]
        ne = len(rs) - len(ent)
        eps = [f(r['eps_tb']) for r in ent if f(r.get('eps_tb')) is not None]
        ret = sum(1 for r in meas if r['h7_tb'] == '1')
        buf = sum(1 for r in meas if r['h8_tb'] == '1')
        wall = sum(int(r.get('wall_contact') or 0) for r in rs)
        below = sum(1 for r in rs if (f(r.get('min_dist_truth')) or 9) < R_MIN)
        for k, v in (('n', len(rs)), ('ret', ret), ('buf', buf), ('m', len(meas)), ('wall', wall), ('below', below)):
            tot[k] += v
        eps_s = f'{st.median(eps):.3f}/{max(eps):.3f}' if eps else '--'
        est_s = f'{max(f(r["est_max"]) for r in ent):.3f}' if ent else '--'
        eb = [f(r['e_bar_tb']) for r in ent if f(r.get('e_bar_tb')) is not None]
        eb_s = f'{max(eb):.2f}' if eb else '--'
        cnt = (lambda x: f'{x}/{len(meas)}' + (f' (n.e. {ne})' if ne else '')) if meas else (lambda x: f'n.e. {ne}')
        out.append(f'{key[0]} & {key[1]} & {len(rs)} & {eps_s} & {est_s} & {eb_s} & {cnt(ret)} & {cnt(buf)} & '
                   f'{wall}/{len(rs)} & {min(f(r["min_dist_est"]) for r in rs):.3f} & '
                   f'{min(f(r["min_dist_truth"]) for r in rs):.3f} & {below}/{len(rs)} \\\\')
    out.append(f'All &   & {tot["n"]} &   &   &   & {tot["ret"]}/{tot["m"]} & {tot["buf"]}/{tot["m"]} & '
               f'{tot["wall"]}/{tot["n"]} &   &   & {tot["below"]}/{tot["n"]} \\\\')
    return out


def main():
    blk = sys.argv[1]
    groups, first = defaultdict(list), {}
    for si, (name, keyf) in enumerate(BLOCKS[blk]):
        for r in rows_of(name):
            if r.get('baseline') == 'b0' and blk != 'truthB':
                continue
            key = (keyf(r), base_label(r))
            sk = sort_key(si, r)
            first[key] = min(first.get(key, sk), sk)
            groups[key].append(r)
    order = sorted(groups, key=lambda k: first[k])
    print('\n'.join(emit(groups, order)))


if __name__ == '__main__':
    main()
