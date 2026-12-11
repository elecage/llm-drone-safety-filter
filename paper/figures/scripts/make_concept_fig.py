"""개념 그림 A — 사용자 회피 영역과 신뢰도-변조 안전 마진(2 장 문제 정의).

(a) 신뢰도가 낮을 때, (b) 신뢰도가 높을 때의 회피 영역을 위에서 본 그림.
(c) 반경 범위 판은 그림 B (a) 반경 사상과 겹쳐 뺐다(연구자 2026-12-01 "그래프들 간에 중복" — radius_axis 는 남겨 둠).
값은 원고 표 4 의 기본값: r_min 0.9 m, r_max 1.8 m, 버퍼 비율 beta = 1/6.

실행: .venv/bin/python paper/figures/scripts/make_concept_fig.py  → paper/figures/revision_r1/r1_concept.{pdf,png}
"""
from pathlib import Path

import matplotlib

matplotlib.use('Agg')
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402
from matplotlib.patches import Circle, Patch  # noqa: E402

ROOT = Path(__file__).resolve().parents[3]
OUT = ROOT / 'paper/figures/revision_r1'

R_MIN, R_MAX, BETA = 0.9, 1.8, 1 / 6
# 그레이스케일(2026-12-01 연구자 "컬러를 넣지 말고 그레이스케일로") — 선 모양과 명암으로 구분한다.
FLOOR = '#111111'      # 최소 안전 마진: 검은 파선
DECL = '#4a4a4a'       # 선언 반경 r(c): 진회색 굵은 실선
ENF_EDGE = '#8a8a8a'   # 집행 반경: 회색 점선
ENF_FILL = '#e6e6e6'   # 집행 반경 안: 옅은 회색
INK = '#222222'
GREY = '#555555'
LIM = 2.2   # 집행 반경 최대 (1+beta) r_max = 2.1 바로 바깥 — 여백을 두지 않는다(연구자 2026-12-01)


def top_view(ax, c, title, drone_xy):
    r = R_MIN + (1 - c) * (R_MAX - R_MIN)
    re = (1 + BETA) * r
    ax.set_xlim(-LIM, LIM)
    ax.set_ylim(-LIM, LIM)
    ax.set_aspect('equal')
    ax.axis('off')
    ax.add_patch(Circle((0, 0), re, facecolor=ENF_FILL, edgecolor='none', zorder=1))
    ax.add_patch(Circle((0, 0), re, facecolor='none', edgecolor=ENF_EDGE, lw=0.9, ls=(0, (1.2, 1.6)), zorder=3))
    ax.add_patch(Circle((0, 0), r, facecolor='none', edgecolor=DECL, lw=1.7, zorder=4))
    ax.add_patch(Circle((0, 0), R_MIN, facecolor='none', edgecolor=FLOOR, lw=1.3, ls='--', zorder=5))
    ax.plot(0, 0, 'o', ms=6.5, color=INK, zorder=6)
    ax.text(0, 0.2, 'User', ha='center', va='bottom', fontsize=8, color=INK, zorder=7)
    x, y = drone_xy
    ax.plot(x, y, marker='^', ms=8, color=GREY, zorder=6)
    ax.text(x + 0.22, y, 'Drone', fontsize=8, color=GREY, ha='left', va='center', zorder=7)
    lab = '$r(c) = r_\\mathrm{max}$' if c == 0 else '$r(c) = r_\\mathrm{min}$'
    return f'{title}\n{lab}'


def radius_axis(ax):
    re_max = (1 + BETA) * R_MAX
    ax.set_xlim(-0.1, 2.85)
    ax.set_ylim(-1.55, 1.6)
    ax.axis('off')
    y0 = -0.1
    ax.annotate('', xy=(2.4, y0), xytext=(0, y0), arrowprops=dict(arrowstyle='->', color=INK, lw=0.9))
    ax.text(2.45, y0, 'radius', fontsize=7.5, color=INK, ha='left', va='center')
    # 어떤 신뢰도로도 닿지 않는 구간
    ax.fill_between([0, R_MIN], y0 - 0.22, y0 + 0.22, facecolor='none', edgecolor='#9a9a9a', hatch='////', lw=0)
    ax.text(R_MIN - 0.08, y0 + 0.3, 'not reachable\nby any $c$', fontsize=7.5, color=FLOOR, ha='right', va='bottom')
    # 신뢰도가 움직이는 범위
    ax.plot([R_MIN, R_MAX], [y0, y0], color=DECL, lw=5, solid_capstyle='butt', alpha=0.9)
    ax.annotate('', xy=(R_MAX - 0.02, y0 + 0.9), xytext=(R_MIN + 0.02, y0 + 0.9),
                arrowprops=dict(arrowstyle='->', color=DECL, lw=1))
    ax.text((R_MIN + R_MAX) / 2, y0 + 1.1, '$r(c)$ widens as\nconfidence $c$ falls', fontsize=7.5, color=DECL,
            ha='center', va='bottom')
    ax.plot([R_MIN, R_MIN], [y0 - 0.5, y0 + 0.5], color=FLOOR, lw=1.4, ls='--')
    # 눈금은 문자 상수로(연구자 2026-12-01 — 수치는 표 4 값에서의 예일 뿐이라 캡션에서 밝힌다).
    for x, col in ((R_MIN, FLOOR), (R_MAX, DECL), (re_max, ENF_EDGE)):
        ax.plot([x, x], [y0 - 0.08, y0 + 0.08], color=col, lw=1)
    ax.text(R_MIN, y0 - 0.55, '$r_\\mathrm{min}$', fontsize=8, color=FLOOR, ha='center', va='top')
    ax.text(R_MAX, y0 - 0.18, '$r_\\mathrm{max}$', fontsize=8, color=DECL, ha='center', va='top')
    ax.text(re_max, y0 + 0.18, '$(1+\\beta)\\,r_\\mathrm{max}$', fontsize=7.5, color=GREY, ha='center', va='bottom')
    ax.text(R_MIN, y0 - 0.95, 'fixed by the\nsafety layer', fontsize=7.5, color=FLOOR, ha='center', va='top')
    return '(c) Range of the radius\n '


def main():
    fig = plt.figure(figsize=(3.45, 2.05))
    gs = fig.add_gridspec(1, 2, wspace=0.06, left=0.0, right=1.0, top=0.86, bottom=0.12)
    axs = [fig.add_subplot(gs[i]) for i in range(2)]
    titles = [top_view(axs[0], 0.0, '(a) Low confidence', (1.75, -1.5)),
              top_view(axs[1], 1.0, '(b) High confidence', (0.75, -1.0))]
    for ax, t in zip(axs, titles):
        pos = ax.get_position()
        fig.text((pos.x0 + pos.x1) / 2, 0.87, t, fontsize=9, color=INK, ha='center', va='bottom')
    handles = [
        Line2D([], [], color=FLOOR, lw=1.3, ls='--', label='minimum safety margin $r_\\mathrm{min}$ (fixed)'),
        Line2D([], [], color=DECL, lw=1.7, label='declared radius $r(c)$'),
        Patch(facecolor=ENF_FILL, edgecolor=ENF_EDGE, ls=(0, (1.2, 1.6)), lw=0.9,
              label='enforced radius $(1+\\beta)\\,r(c)$'),
    ]
    fig.legend(handles=handles, loc='upper center', ncol=1, fontsize=7, frameon=False,
               bbox_to_anchor=(0.5, 0.12), handlelength=2.2, borderaxespad=0.0, labelspacing=0.3)
    OUT.mkdir(parents=True, exist_ok=True)
    for ext in ('pdf', 'png'):
        fig.savefig(OUT / f'r1_concept.{ext}', dpi=200, bbox_inches='tight', pad_inches=0.01)
    print('wrote', OUT / 'r1_concept.pdf')


if __name__ == '__main__':
    main()
