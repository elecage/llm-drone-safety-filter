"""그림 B — 반경 사상과 변화율 한계(4 장 신뢰도-변조 안전 포락선). 그레이스케일.

(a) 신뢰도 c 에 대한 반경 사상 r(c): affine 사상, 최소값 r_min, 집행 반경 (1+beta) r(c), 같은 끝점의 다른 단조 비증가 사상.
(b) 신뢰도가 1 에서 0 으로 갑자기 떨어질 때: 위 — 목표 신뢰도(계단)와 변화율 제한기를 거친 신뢰도,
    아래 — 집행 반경과 최대 속도로 물러나는 드론의 거리, 비교로 변화율 제한이 없을 때의 반경.
값: r_min 0.9 m, r_max 1.8 m, beta = 1/6, u_max 0.5 m/s, c_dot_max = u_max / ((1+beta) L_r) = 0.476 /s(원고 표 4).

실행: .venv/bin/python paper/figures/scripts/make_mapping_fig.py → paper/figures/revision_r1/r1_mapping.{pdf,png}
"""
from pathlib import Path

import matplotlib

matplotlib.use('Agg')
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

ROOT = Path(__file__).resolve().parents[3]
OUT = ROOT / 'paper/figures/revision_r1'

R_MIN, R_MAX, BETA, U_MAX = 0.9, 1.8, 1 / 6, 0.5
L_R = R_MAX - R_MIN
CDOT = U_MAX / ((1 + BETA) * L_R)          # 0.476 /s
INK, MID, LIGHT = '#222222', '#4a4a4a', '#9a9a9a'
FS = 8


def r_of(c):
    return R_MIN + (1 - c) * L_R


def panel_map(ax):
    c = np.linspace(0, 1, 200)
    ax.plot(c, (1 + BETA) * r_of(c), color=LIGHT, lw=1.1, ls=(0, (1.2, 1.6)), label='enforced $(1+\\beta)\\,r(c)$')
    ax.plot(c, r_of(c), color=MID, lw=2.0, label='affine $r(c)$')
    # 같은 끝점의 다른 단조 비증가 사상(예: 거듭제곱)
    ax.plot(c, R_MIN + (1 - c) ** 2 * L_R, color=LIGHT, lw=0.9, label='another non-increasing map')
    ax.plot(c, R_MIN + (1 - c ** 2.0) * L_R, color=LIGHT, lw=0.9)
    ax.axhline(R_MIN, color=INK, lw=1.2, ls='--', label='$r_\\mathrm{min}$')
    ax.fill_between([0, 1], 0, R_MIN, facecolor='none', edgecolor='#bdbdbd', hatch='////', lw=0,
                    label='not reachable by any $c$')
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 3.25)
    ax.set_xlabel('confidence $c$', fontsize=FS)
    ax.set_ylabel('radius', fontsize=FS)
    ax.set_xticks([0, 1])
    ax.set_yticks([R_MIN, R_MAX, (1 + BETA) * R_MAX])
    ax.set_yticklabels(['$r_\\mathrm{min}$', '$r_\\mathrm{max}$', '$(1+\\beta)\\,r_\\mathrm{max}$'])
    ax.tick_params(labelsize=7.5)
    ax.legend(fontsize=6.8, frameon=False, loc='upper right', handlelength=2.0, ncol=1, borderaxespad=0.1)
    ax.set_title('(a) Radius map', fontsize=9, color=INK, loc='left')


def panel_rate(ax_c, ax_r):
    t0, T = 0.5, 4.0
    t = np.linspace(0, T, 801)
    tau = np.clip(t - t0, 0, None)
    c_target = np.where(t < t0, 1.0, 0.0)
    c_lim = np.clip(1.0 - CDOT * tau, 0.0, 1.0)
    # 위: 신뢰도
    ax_c.plot(t, c_target, color=LIGHT, lw=1.2, ls='--', label='synthesized')
    ax_c.plot(t, c_lim, color=MID, lw=2.0, label='rate-limited')
    ax_c.set_ylim(-0.08, 1.55)
    ax_c.set_yticks([0, 1])
    ax_c.set_ylabel('$c$', fontsize=FS)
    ax_c.tick_params(labelsize=7.5, labelbottom=False)
    ax_c.legend(fontsize=7, frameon=False, loc='center right', bbox_to_anchor=(1.0, 0.45), handlelength=2.0)
    t_end = t0 + 1 / CDOT
    # 걸리는 시간 — 곡선 위쪽 여백에(곡선과 겹치지 않게)
    ax_c.annotate('', xy=(t_end, 1.28), xytext=(t0, 1.28), arrowprops=dict(arrowstyle='<->', color=INK, lw=0.7))
    ax_c.text((t0 + t_end) / 2, 1.33, '$1/\\dot c_\\mathrm{max}$', fontsize=7.5, color=INK, ha='center', va='bottom')
    for x in (t0, t_end):
        ax_c.plot([x, x], [1.02 if x == t0 else 0.02, 1.25], color='#bdbdbd', lw=0.6, ls=':')
    ax_c.set_title('(b) A sudden drop of the confidence', fontsize=9, color=INK, loc='left')
    # 아래: 반경과 드론 거리
    re_lim = (1 + BETA) * r_of(c_lim)
    re_jump = (1 + BETA) * r_of(c_target)
    d0 = (1 + BETA) * R_MIN + 0.08
    drone = np.minimum(d0 + U_MAX * tau, 2.3)
    ax_r.fill_between(t, drone, re_jump, where=re_jump > drone, facecolor='none', edgecolor='#bdbdbd',
                      hatch='////', lw=0)
    ax_r.plot(t, re_jump, color=LIGHT, lw=1.2, ls='--', label='enforced radius without the rate limit')
    ax_r.plot(t, re_lim, color=MID, lw=2.0, label='enforced radius with the rate limit')
    ax_r.plot(t, drone, color=INK, lw=1.2, ls=(0, (4, 1.5, 1, 1.5)), label='drone distance, maximum retreat')
    # 설명은 곡선이 없는 오른쪽 아래(2.9 s 이후, 1.9 m 아래)에 둔다.
    ax_r.text(2.95, 1.78, 'hatched: drone inside\nwithout the rate limit', fontsize=7, color=INK, ha='left', va='top')
    ax_r.text(2.95, 1.28, 'radius grows at\nmost $u_\\mathrm{max}$', fontsize=7, color=MID, ha='left', va='top')
    ax_r.set_xlim(0, T)
    ax_r.set_ylim(0.8, 2.4)
    ax_r.set_yticks([(1 + BETA) * R_MIN, (1 + BETA) * R_MAX])
    ax_r.set_yticklabels(['$(1+\\beta)\\,r_\\mathrm{min}$', '$(1+\\beta)\\,r_\\mathrm{max}$'])
    ax_r.set_xticks([t0, t_end])
    ax_r.set_xticklabels(['$t_0$', '$t_0 + 1/\\dot c_\\mathrm{max}$'])
    ax_r.set_xlabel('time', fontsize=FS)
    ax_r.set_ylabel('distance', fontsize=FS)
    ax_r.tick_params(labelsize=7.5)
    ax_c.set_xlim(0, T)
    return ax_r.get_legend_handles_labels()


def main():
    fig = plt.figure(figsize=(7.1, 3.0))
    gs = fig.add_gridspec(2, 2, width_ratios=[1, 1.35], height_ratios=[1, 1.9], wspace=0.62, hspace=0.12)
    panel_map(fig.add_subplot(gs[:, 0]))
    h, l = panel_rate(fig.add_subplot(gs[0, 1]), fig.add_subplot(gs[1, 1]))
    fig.legend(h, l, loc='lower center', ncol=3, fontsize=7, frameon=False, bbox_to_anchor=(0.6, -0.1),
               handlelength=2.6, columnspacing=1.4)
    for ax in fig.axes:
        for sp in ('top', 'right'):
            ax.spines[sp].set_visible(False)
    OUT.mkdir(parents=True, exist_ok=True)
    for ext in ('pdf', 'png'):
        fig.savefig(OUT / f'r1_mapping.{ext}', dpi=200, bbox_inches='tight', pad_inches=0.03)
    # 그림에는 문자 상수만 둔다(연구자 2026-12-01 — 수치는 표 4 값에서의 예일 뿐이라 캡션에서 밝힌다).
    print('wrote', OUT / 'r1_mapping.pdf', f'(caption) c_dot_max={CDOT:.3f}/s, 1/c_dot_max={1 / CDOT:.2f} s')


if __name__ == '__main__':
    main()
