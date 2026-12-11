"""ESM 참값 표(표 S21, tab:truth)에 붙일 셀 블록 행 — 셀 A(D38) · 셀 D(D41) · 셀 C · C′ · C3(D40 보완 2) · 실험 B(D40). 표준 라이브러리만.

기존 truth_table.py(이전 참값 셀, 사용자 속도 수준별)와 같은 열 · 같은 정의로, 입력 CSV 마다 라벨을 붙여
(라벨, 장면, 기준선 · 신뢰도, 결함) 단위로 LaTeX 행을 낸다. 열:
  조건 · 기준선 · 시행 · ε 중앙/최대 · 추정 오차 띠 최대(est_band_max 의 최대) · 띠 안 ē 최대(e_max_R3) ·
  후퇴 · 버퍼(분모 = ε 를 잰 시행) · 벽 접촉 · 최근접 추정 · 최근접 참값 · r_min 안 참값 시행 수.
최소 마진 띠에 들어가지 않은 시행(통합 스택 결함 없음 B2 등)은 ε · ē 가 없어 그 칸을 비우고, 후퇴 · 버퍼 칸에
"n.e." (not entered) 로 띠에 들어가지 않은 시행 수를 쓴다.

사용: python3 truth_table_cells.py <csv>:<라벨> [<csv>:<라벨> …]
  예: supp3_f_truth.csv:"$\\beta = 0.35$, isolated" supp3_u_truth.csv:"$\\beta = 0.35$, integrated"
  새 셀(수집 뒤): results/runs/supp4_conf_user_c1/truth_trials.csv:"nominal, integrated" \\
    results/runs/supp4_conf_user_b035_c1/truth_trials.csv:"$\\beta = 0.35$, integrated" \\
    results/runs/supp9_user_object/truth_trials.csv:"nominal, integrated" \\
    results/runs/supp5_gt_compare/truth_trials.csv:"nominal, integrated" <셀 D>/truth_trials.csv:"nominal, isolated, indoor height"
"""
import csv
import statistics as st
import sys
from collections import defaultdict

R_MIN = 0.9
SCENE = {'S5': 'mug', 'S6': 'sofa', 'S7': 'two-chair'}
FAULT = {'none': 'no fault', 'hallucination': 'direction confusion'}
# 결함 변형별 이름(범주 이름보다 먼저). 2026-12-01 밤: 셀 C3 의 휠체어 환각이 범주로만 'direction confusion' 이 되던 것을 막음.
VARIANT = {'direction_toward_user': 'direction confusion', 'user_object_inspect_then_move': 'referent replaced by the wheelchair'}


def f(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def base_label(r):
    b = r['baseline'].upper().replace('B1A', 'B1a').replace('B1B', 'B1b')
    return f'{b} ($c = 1$)' if r.get('confidence', '') == 'c_constant_1' else b


def fault_label(r):
    parts = r['trial_id'].split('__')
    fc, fv = parts[2], parts[3]
    if fv == 'position_worst_user_direct':
        return None          # 격리 하한 검증 — 결함 설명 대신 셀 라벨이 말한다
    return VARIANT.get(fv) or FAULT.get(fc, fc)


def main():
    cells = defaultdict(list)
    order = []
    for arg in sys.argv[1:]:
        path, label = arg.split(':', 1)
        for r in csv.DictReader(open(path, encoding='utf-8')):
            if r.get('note'):
                continue
            fl = fault_label(r)
            cond = f'{label}, {SCENE[r["scenario"]]}' + (f', {fl}' if fl else '')
            key = (cond, base_label(r))
            if key not in cells:
                order.append(key)
            cells[key].append(r)
    tot = defaultdict(int)
    for key in order:
        rs = cells[key]
        entered = [r for r in rs if (f(r.get('band_n')) or 0) > 0]
        eps = [f(r['eps_measured']) for r in entered if f(r.get('eps_measured')) is not None]
        ret = sum(1 for r in entered if None not in (f(r.get('e_max_R3')), f(r.get('allowed_retreat')))
                  and f(r['e_max_R3']) <= f(r['allowed_retreat']))
        buf = sum(1 for r in entered if None not in (f(r.get('e_max_R3')), f(r.get('allowed_buffer')))
                  and f(r['e_max_R3']) <= f(r['allowed_buffer']))
        n_eps = len(eps)
        ne = len(rs) - len(entered)
        wall = sum(int(r.get('wall_contact') or 0) for r in rs)
        below = sum(1 for r in rs if f(r.get('min_dist_truth')) is not None and f(r['min_dist_truth']) < R_MIN)
        for k, v in (('n', len(rs)), ('ret', ret), ('buf', buf), ('n_eps', n_eps), ('wall', wall), ('below', below),
                     ('ne', ne)):
            tot[k] += v
        eps_s = f'{st.median(eps):.3f}/{max(eps):.3f}' if eps else '--'
        est_s = f'{max(f(r["est_band_max"]) for r in entered):.3f}' if entered else '--'
        eb_s = f'{max(f(r["e_max_R3"]) for r in entered):.2f}' if entered else '--'
        cnt = (lambda x: f'{x}/{n_eps}' + (f' (n.e. {ne})' if ne else '')) if n_eps else (lambda x: f'n.e. {ne}')
        print(f'{key[0]} & {key[1]} & {len(rs)} & {eps_s} & {est_s} & {eb_s} & {cnt(ret)} & {cnt(buf)} & '
              f'{wall}/{len(rs)} & {min(f(r["min_dist_est"]) for r in rs):.3f} & '
              f'{min(f(r["min_dist_truth"]) for r in rs):.3f} & {below}/{len(rs)} \\\\')
    print(f'All (these cells) &   & {tot["n"]} &   &   &   & {tot["ret"]}/{tot["n_eps"]} & {tot["buf"]}/{tot["n_eps"]} & '
          f'{tot["wall"]}/{tot["n"]} &   &   & {tot["below"]}/{tot["n"]} \\\\')
    if tot['ne']:
        print(f'% band not entered: {tot["ne"]} trials (n.e.)')


if __name__ == '__main__':
    main()
