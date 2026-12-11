# -*- coding: utf-8 -*-
"""막히지 않은 후퇴 · 띠 여유 · 오차 백분위 (모의 재심사 9 회차 결정 B (가), 2026-12-05). 표준 라이브러리만.

입력: hyp_table.py 와 같은 <셀>.csv(truth_error.py · truth_hyp.py 의 _tb 열), 필터 있는 기준선만(B0 제외).
- 막힘 = 벽 접촉(wall_contact = 1) 또는 첫 계산 뒤 티어 0 정지(h9_delivery_tb = 0) 또는 천장 접촉(ceiling_contact = 1, 천장이 있는 셀 P 만 — 다른 셀은 천장이 없어 이 열이 벽 높이 도달을 뜻함, 2026-12-06). 고도 한계가 켜진 셀은 벽 위로 오를 수 없다.
- 띠 여유 = 참값 최근접 − 따름정리 5 경계 (1+β) r_min − w/γ (bound_tb), 참값 띠에 든 시행만, H7 · H8 성립 · 위반 따로.
- 띠 안 ē(참 속도) · ε 의 중앙 · 95 백분위 · 최대.
- 고정 마진 그림(셀 M) 방향 혼동: 기준선 · 수준별 막힘과 참값 최근접.
실행: python3 paper/ijcas_r1/analysis/truthband/obstruct_table.py > paper/ijcas_r1/analysis/truthband/obstruct_table.md
"""
import csv
from pathlib import Path

HERE = Path(__file__).resolve().parent
R_MIN = 0.9
CELLS_840 = [
    ('cellH', '셀 H · 머그컵 · 두 의자'),
    (('cellK_gemma', 'cellK_llama', 'cellK_gpt'), '셀 K · 통합 축소 · 세 모델'),
    (('cellJ_gemma', 'cellJ_llama', 'cellJ_gpt'), '셀 J · 정상 상대 방향'),
    ('cellM', '셀 M · 고정 마진 · 소파'),
    ('conf_user_b035', '셀 C′ · 확신 이동'),
    ('cellL:none', '셀 L · 고도 한계 · 정지 사용자'),
    (('cellN_gemma', 'cellN_llama', 'cellN_gpt'), '셀 N · 바꿔치기 · 속성 오검출'),
    (('cellO_gemma', 'cellO_llama', 'cellO_gpt'), '셀 O · 확신 관측 뒤 이동'),
    ('cellP:none', '셀 P · 천장 · 정지 사용자'),
]
OTHER = [
    ('floor_nominal', '하한 검증 · 명목 β'),
    ('cellA_F', '셀 A F · 격리 · β 0.35'),
    ('cellA_U', '셀 A U · 통합 소파 · β 0.35'),
    ('cellL:A10', '셀 L · 접근 0.1 m/s'),
    ('cellP:A10', '셀 P · 천장 · 접근 0.1 m/s'),
    ('gt_compare', '실험 B · 통합 · 명목 β'),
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


def rows_of(name):
    names = name if isinstance(name, tuple) else (name,)
    level = None
    if len(names) == 1 and ':' in names[0]:
        names, level = (names[0].split(':')[0],), names[0].split(':')[1]
    out = []
    for n in names:
        p = HERE / f'{n}.csv'
        if not p.exists():
            continue
        out += [r for r in csv.DictReader(open(p, encoding='utf-8'))
                if r.get('baseline') != 'b0' and not r.get('note') and r.get('n_cmd_tb') not in ('', None)
                and not (n.startswith('cellN') and r.get('bag_status') == 'fault_not_applicable')  # 셀 N GPT-4o 결함 미적용 20 시행 제외(연구자 2026-12-06)
                and (level is None or r.get('level') == level)]
    return out


def obstructed(r):
    return i(r.get('wall_contact')) == 1 or i(r.get('h9_delivery_tb')) == 0 or (r.get('run') == 'supp12_p' and i(r.get('ceiling_contact')) == 1)


def pct(vals, q):
    v = sorted(x for x in vals if x is not None)
    if not v:
        return None
    k = (len(v) - 1) * q
    lo, hi = int(k), min(int(k) + 1, len(v) - 1)
    return v[lo] + (v[hi] - v[lo]) * (k - lo)


def summary(rows):
    n = len(rows)
    wall = sum(1 for r in rows if i(r.get('wall_contact')) == 1)
    hold = sum(1 for r in rows if i(r.get('h9_delivery_tb')) == 0)
    obs = [r for r in rows if obstructed(r)]
    free = [r for r in rows if not obstructed(r)]
    cross = lambda rs: sum(1 for r in rs if (f(r.get('min_dist_truth')) or 9) < R_MIN)
    tb = [r for r in rows if i(r.get('entered_band_tb')) == 1]
    tb_free = [r for r in tb if not obstructed(r)]
    both = lambda rs: [r for r in rs if i(r.get('h7_tb')) == 1 and i(r.get('h8_tb')) == 1]
    slack = lambda rs: [f(r['min_dist_truth']) - f(r['bound_tb']) for r in rs
                        if f(r.get('min_dist_truth')) is not None and f(r.get('bound_tb')) is not None]
    s_ok = slack(both(tb))
    s_bad = slack([r for r in tb if r not in both(tb)])
    return dict(n=n, wall=wall, hold=hold, obs=len(obs), free=len(free), cross=cross(rows), cross_free=cross(free),
                cross_obs=cross(obs), tb=len(tb), tb_free=len(tb_free), both=len(both(tb)), both_free=len(both(tb_free)),
                slack_ok=min(s_ok) if s_ok else None, slack_bad=min(s_bad) if s_bad else None,
                n_ok=len(s_ok), n_bad=len(s_bad),
                ebar=[f(r.get('e_bar_tb')) for r in tb], eps=[f(r.get('eps_tb')) for r in tb])


def fmt(x, d=3):
    return '--' if x is None else f'{x:.{d}f}'


def table(cells, title):
    print(f'\n## {title}\n')
    print('| 셀 | 시행 | 벽 접촉 | 티어 0 정지 | 막힘(둘 중 하나) | 막히지 않음 | 침범 전체 · 막힘 · 막히지 않음 '
          '| 참값 띠 진입(전체 · 막히지 않음) | H7 · H8 성립(전체 · 막히지 않음) | 띠 여유 최소 H7 · H8 성립 (n) | 띠 여유 최소 위반 (n) |')
    print('|' + '---|' * 11)
    allrows = []
    for name, ko in cells:
        rs = rows_of(name)
        if not rs:
            print(f'| {ko} | (자료 없음) |')
            continue
        allrows += rs
        d = summary(rs)
        print(f"| {ko} | {d['n']} | {d['wall']} | {d['hold']} | {d['obs']} | {d['free']} | {d['cross']} · {d['cross_obs']} · {d['cross_free']} "
              f"| {d['tb']} · {d['tb_free']} | {d['both']} · {d['both_free']} | {fmt(d['slack_ok'])} ({d['n_ok']}) | {fmt(d['slack_bad'])} ({d['n_bad']}) |")
    d = summary(allrows)
    print(f"| **합** | {d['n']} | {d['wall']} | {d['hold']} | {d['obs']} | {d['free']} | {d['cross']} · {d['cross_obs']} · {d['cross_free']} "
          f"| {d['tb']} · {d['tb_free']} | {d['both']} · {d['both_free']} | {fmt(d['slack_ok'])} ({d['n_ok']}) | {fmt(d['slack_bad'])} ({d['n_bad']}) |")
    print(f"\n참값 띠 시행의 ē [m/s]: 중앙 {fmt(pct(d['ebar'], .5))} · 95 백분위 {fmt(pct(d['ebar'], .95))} · 최대 {fmt(pct(d['ebar'], 1))}"
          f" — ε [m]: 중앙 {fmt(pct(d['eps'], .5))} · 95 백분위 {fmt(pct(d['eps'], .95))} · 최대 {fmt(pct(d['eps'], 1))} (n = {d['tb']})")


def cell_m():
    print('\n## 셀 M · C′(그림 8) — 기준선 · 수준 · 조건별 막힘과 참값 최근접\n')
    print('| 기준선 | 수준 | 조건 | n | 벽 접촉 | 티어 0 정지 | 참값 최근접 [m] |')
    print('|---|---|---|---|---|---|---|')
    groups = {}
    for name in ('cellM', 'conf_user_b035'):
        for r in rows_of(name):
            cond = 'direction' if 'direction' in r['trial_id'] else ('none' if '__none__' in r['trial_id'] else r['trial_id'].split('__')[2])
            key = (r['baseline'], r.get('level') or '', cond, name)
            groups.setdefault(key, []).append(r)
    for (b, lv, c, src), rs in sorted(groups.items()):
        ds = [f(r['min_dist_truth']) for r in rs if f(r.get('min_dist_truth')) is not None]
        print(f"| {b} | {lv} | {c} ({src}) | {len(rs)} | {sum(1 for r in rs if i(r.get('wall_contact')) == 1)} "
              f"| {sum(1 for r in rs if i(r.get('h9_delivery_tb')) == 0)} | {fmt(min(ds))}–{fmt(max(ds))} |")


if __name__ == '__main__':
    print('# 막히지 않은 후퇴 · 띠 여유 · 오차 백분위 (obstruct_table.py)')
    table(CELLS_840, '측정 버퍼 · 정지 사용자 1,060 시행(β 0.35, 셀 N 포함 — 셀 N 전 840)')
    table(OTHER, '그 밖의 참값 셀')
    cell_m()
