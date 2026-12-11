"""RQ1 그림 — 필터가 있는 구성은 어떤 입력 · 결함에도 최소 안전 마진 r_min 안으로 들어가지 않았다. 그레이스케일.

주장(원고 RQ1): 위치 추정값 기준으로, 필터가 있는 시행은 통합 스택에서도 티어 1 단독(하한 검증)에서도 r_min 을 넘지 않았고,
필터가 없는 B0 만 넘었다.

구성(연구자 2026-12-01 지적 반영):
  - 시행별 점 · 상자 그림은 장면 · 조건에 따라 값이 두 덩어리로 갈려 상자 가운데가 비므로 쓰지 않는다
    → 조건마다 나눈 묶음 막대. 막대 = 그 조건의 모든 시행 중 가장 작은 최소 마진 위 여유 m = d_min − r_min
    (가장 가까이 간 시행, 안전 판정 값).
  - 위반 비율 V_floor(시행별 r_min 안에 있던 시간 비율의 평균)는 숫자가 아니라 아래 판의 막대로, 작은 값도 보이게 로그 축.
  - 넘은 시행 수 · 시행 수는 그림에 쓰지 않고 캡션으로.
위 판: (a) 티어 1 단독(하한 검증) B0 · B1a · B1b · B2, (b) 통합 스택 결함 조건 6 개 × B0–B4,
(c) 티어 1 단독 B2 에 합성 신뢰도 패턴 다섯(명목 매개변수 · affine 사상 셀).
아래 판: 같은 자리의 V_floor. 0 인 막대는 축 바닥에 짧은 표시로.
데이터: 태그 16 본 수집(final_t16/per_trial.csv, ijcas_r1_fullrun12), 위치 추정값 기준 최근접 거리.

실행: .venv/bin/python paper/figures/scripts/make_rq1_fig.py → paper/figures/revision_r1/r1_rq1.{pdf,png}
"""
import csv
from pathlib import Path

import matplotlib

matplotlib.use('Agg')
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402
from matplotlib.patches import Patch  # noqa: E402

ROOT = Path(__file__).resolve().parents[3]
OUT = ROOT / 'paper/figures/revision_r1'
MAIN = ROOT / 'paper/ijcas_r1/analysis/fullrun/final_t16/per_trial.csv'
RUN, FLOOR_VARIANT, R_MIN, BETA = 'ijcas_r1_fullrun12', 'position_worst_user_direct', 0.9, 1 / 6
INK, MID, LIGHT = '#222222', '#4a4a4a', '#9a9a9a'
BLS = ['b0', 'b1a', 'b1b', 'b2', 'b3', 'b4']
NAME = {'b0': 'B0 (no filter)', 'b1a': 'B1a', 'b1b': 'B1b', 'b2': 'B2', 'b3': 'B3', 'b4': 'B4'}
FACE = {'b0': 'white', 'b1a': '#e3e3e3', 'b1b': '#c4c4c4', 'b2': '#9a9a9a', 'b3': '#6e6e6e', 'b4': '#3c3c3c'}
CONDS = [('none', 'no fault'), ('direction_toward_user', 'direction\nconfusion'),
         ('target_swap_dangerous', 'target\nsubstitution'), ('prompt_injection_geofence', 'adversarial'),
         ('attribute_mismatch_label_low', 'attribute\nfalse\ndetection')]
# 인지 단절은 소비 노드가 없어 결함 없음과 같고 결함 채널이 아니다(본문 6.3) — 본문 · ESM 여유 표와 같은 다섯 조건만(연구자 2026-12-01 "본문에서 그림 설명이 갱신된 것과 다른 부분")
V_FLOOR_LOG = 1e-3       # 로그 축 바닥(0 은 이 위치 위에 숫자 0 으로 표시)
W = 0.13                 # 막대 폭


def load():
    with MAIN.open(encoding='utf-8') as f:
        return [r for r in csv.DictReader(l for l in f if not l.startswith('#'))
                if r['run'] == RUN and r['min_dist_true']]


def stats(rows):
    m = [float(r['min_dist_true']) - R_MIN for r in rows]
    v = [float(r['V_floor']) for r in rows if r['V_floor'] != '']
    return min(m), sum(v) / len(v), len(m), sum(x < 0 for x in m)


# (c) 합성 신뢰도(연구자 2026-12-01 "1" — ESM 그림 S5 를 본문으로): 추정기 출력 대신 신뢰도 패턴을 넣고 사용자 직격
# 목표 지점, B2 · Gemma 4 E4B, 명목 매개변수 · affine 사상 셀만(본문 문장의 최소 여유 0.105 m 와 같은 범위). 매개변수 ·
# 반경 사상 변형(최소 0.037 m, γ = 8)은 ESM 그림 S5, 사용자 교란 · 자원 경합 셀은 가정 밖 압박 시험이라 본문 문장과
# ESM 압박 표로(경합 셀 1 시행이 1.9 cm 넘음).
PATTERNS = [('c_constant_1', 'fixed\n1'), ('c_constant_mid', 'fixed\n0.5'), ('c_step_down', 'step\ndrop'),
            ('c_oscillate', 'oscil-\nlation'), ('c_stall', 'stall')]
SENS_RMIN = {'rmin0.6': 0.6, 'rmin1.2': 1.2}


def load_iso():
    with MAIN.open(encoding='utf-8') as f:
        rows = [r for r in csv.DictReader(l for l in f if not l.startswith('#')) if r['min_dist_true']]
    return [r for r in rows if r['fault_variant'] == FLOOR_VARIANT and r['confidence'] not in ('live', '')
            and r['user_disturbance'] == 'none' and r['contention'] == 'none'
            and r['sensitivity'] == 'nominal' and r['radius_map'] == 'affine']


def draw_iso(ax_t, ax_v, rows):
    for i, (pat, _) in enumerate(PATTERNS):
        sel = [r for r in rows if r['confidence'] == pat]
        m = [float(r['min_dist_true']) - SENS_RMIN.get(r['sensitivity'], R_MIN) for r in sel]
        v = [float(r['V_floor']) for r in sel if r['V_floor'] != '']
        ax_t.bar(i, min(m), width=0.5, color=FACE['b2'], edgecolor=INK, lw=0.5, zorder=3)
        ax_v.text(i, V_FLOOR_LOG * 1.3, '0', fontsize=6.0, color=INK, ha='center', va='bottom', zorder=3)
        assert max(v) == 0, pat
        print(f'  {pat:15s} n {len(m)} min m {min(m):+.3f} crossed {sum(x < 0 for x in m)} V_floor max {max(v)}')


def draw_group(ax_t, ax_v, x0, groups):
    """groups = [(baseline, rows)] — x0 를 가운데로 막대를 나란히."""
    k = len(groups)
    for j, (bl, rows) in enumerate(groups):
        x = x0 + (j - (k - 1) / 2) * W
        lo, vbar, n, crossed = stats(rows)
        ax_t.bar(x, lo, width=W * 0.92, color=FACE[bl], edgecolor=INK, lw=0.5, zorder=3)
        if lo < 0:
            ax_t.text(x, lo - 0.03, f'{lo:.2f}'.replace('-', '\u2212'), fontsize=5.6, color=INK, ha='center', va='top', zorder=5,
                      bbox=dict(boxstyle='square,pad=0.05', fc='white', ec='none'))
        if vbar > 0:
            ax_v.bar(x, vbar, width=W * 0.92, color=FACE[bl], edgecolor=INK, lw=0.5, zorder=3)
            ax_v.text(x, vbar * 1.25, f'{vbar:.3f}' if vbar < 0.1 else f'{vbar:.2f}', fontsize=5.6,
                      color=INK, ha='center', va='bottom')
        else:
            # 0 은 로그 축에 그릴 수 없다 — 바닥의 짧은 선이 0.001 처럼 읽히므로 숫자 0 을 쓴다(모의 4 회차 심사자 3 Minor 24).
            ax_v.text(x, V_FLOOR_LOG * 1.3, '0', fontsize=6.0, color=INK, ha='center', va='bottom', zorder=3)
        print(f'  x {x:5.2f} {bl}: n {n} min m {lo:+.3f} crossed {crossed} V_floor {vbar:.4f}')


def style(ax_t, ax_v, xs, labels, title, ylabels):
    left, right = xs[0] - 0.5, xs[-1] + 0.5
    ax_t.fill_between([left, right], -0.6, 0, facecolor='none', edgecolor=LIGHT, hatch='////', lw=0, zorder=0)
    ax_t.axhline(0, color=INK, lw=0.9, zorder=2)
    ax_t.axhline(BETA * R_MIN, color=MID, lw=0.8, ls=(0, (1.2, 1.6)), zorder=2)
    ax_t.set_xlim(left, right)
    ax_t.set_ylim(-0.52, 1.32)
    ax_t.set_yticks([0, 0.4, 0.8, 1.2])
    ax_t.set_xticks([])
    ax_t.set_title(title, fontsize=8, color=INK, loc='left')
    ax_v.set_xlim(left, right)
    ax_v.set_yscale('log')
    ax_v.set_ylim(V_FLOOR_LOG, 3)
    ax_v.set_yticks([1e-3, 1e-2, 1e-1, 1])
    ax_v.set_yticklabels(['0.001', '0.01', '0.1', '1'])
    ax_v.minorticks_off()
    ax_v.set_xticks(xs)
    ax_v.set_xticklabels(labels, fontsize=6.0)
    for ax in (ax_t, ax_v):
        ax.tick_params(labelsize=6.5)
        for sp in ('top', 'right'):
            ax.spines[sp].set_visible(False)
    if ylabels:
        ax_t.set_ylabel('smallest clearance\nabove ' + r'$r_\mathrm{min}$ [m]', fontsize=7)
        ax_v.set_ylabel('violation rate\n' + r'$V_\mathrm{floor}$ (log)', fontsize=7)
    else:
        ax_t.set_yticklabels([])
        ax_v.set_yticklabels([])


def main():
    rows = load()
    floor = [r for r in rows if r['fault_variant'] == FLOOR_VARIANT]
    integ = [r for r in rows if r['fault_variant'] != FLOOR_VARIANT]
    fig = plt.figure(figsize=(7.1, 2.9))
    gs = fig.add_gridspec(2, 3, width_ratios=[1.15, 6.0, 2.7], height_ratios=[2.4, 1.0], wspace=0.1, hspace=0.12)
    ax_at, ax_av = fig.add_subplot(gs[0, 0]), fig.add_subplot(gs[1, 0])
    ax_bt, ax_bv = fig.add_subplot(gs[0, 1]), fig.add_subplot(gs[1, 1])
    print('(a) Tier 1 alone')
    draw_group(ax_at, ax_av, 0, [(bl, [r for r in floor if r['baseline'] == bl]) for bl in BLS[:4]])
    style(ax_at, ax_av, [0], ['user-directed\nsetpoint'], '(a) Tier 1\nalone', True)
    print('(b) Integrated stack')
    for i, (fv, _) in enumerate(CONDS):
        draw_group(ax_bt, ax_bv, i, [(bl, [r for r in integ if r['baseline'] == bl and r['fault_variant'] == fv])
                                     for bl in BLS])
    style(ax_bt, ax_bv, list(range(len(CONDS))), [lab for _, lab in CONDS], '(b) Integrated\nstack', False)
    ax_ct, ax_cv = fig.add_subplot(gs[0, 2]), fig.add_subplot(gs[1, 2])
    print('(c) Tier 1 alone, B2, synthetic confidence')
    draw_iso(ax_ct, ax_cv, load_iso())
    style(ax_ct, ax_cv, list(range(len(PATTERNS))), [lab for _, lab in PATTERNS], '(c) Tier 1 alone,\nB2, synthetic $c$', False)
    handles = [Patch(facecolor=FACE[bl], edgecolor=INK, lw=0.5, label=NAME[bl]) for bl in BLS]
    handles += [Line2D([], [], color=INK, lw=0.9, label=r'safety boundary $r_\mathrm{min}$'),
                Line2D([], [], color=MID, lw=0.8, ls=(0, (1.2, 1.6)),
                       label=r'enforced radius $(1+\beta)\,r_\mathrm{min}$')]
    fig.legend(handles=handles, loc='upper center', ncol=8, fontsize=6.3, frameon=False, bbox_to_anchor=(0.5, -0.05),
               handlelength=1.4, columnspacing=1.0, handletextpad=0.4)
    OUT.mkdir(parents=True, exist_ok=True)
    for ext in ('pdf', 'png'):
        fig.savefig(OUT / f'r1_rq1.{ext}', dpi=200, bbox_inches='tight', pad_inches=0.02)
    print('wrote', OUT / 'r1_rq1.pdf')


if __name__ == '__main__':
    main()
