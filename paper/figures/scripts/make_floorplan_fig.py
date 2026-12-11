"""그림 5 (c) — 거실 평면도: 시뮬레이션을 어떻게 했는지(사용자 · 드론 출발점 · 물체 · 관측 지점 · 회피 반경). 그레이스케일.

연구자 2026-12-01 "시뮬레이션 셋업 프로토콜에서 평면도와 같이 어떻게 시뮬레이션을 했다는 것이 안 나오네. 그림 5에서 하나를 추가".
값은 모두 코드 정본에서 읽는다.
  - 벽 · 가구 크기: sim/worlds/livingroom_base.sdf 의 충돌 상자(아래 FURNITURE, 위치는 scene.py 와 같음), 커피 테이블만 보이는 메시(원형)
  - 사용자 · 드론 출발점: scenario_params.params (_SCENARIOS['livingroom'] world · spawn)
  - 관측 지점: eval_runner.task_success_geom.expected_vantage_local(+ spawn) — 작업 성공 판정과 같은 기하
  - 반경: r_min 0.9 · r_max 1.8 · β 1/6 (매개변수 표)
원은 사용자 높이(1.1 m)의 수평 단면에서 그린 회피 반경이고, 관측 지점은 고도 1.5 m(바닥 기준 1.65 m)라
본문 거리(소파 1.31 m · 머그컵 · 의자 2.18 m)는 3 차원 거리다 — 캡션에 밝힌다.

실행: .venv/bin/python paper/figures/scripts/make_floorplan_fig.py → paper/figures/revision_r1/r1_floorplan.{pdf,png}
"""
import sys
from pathlib import Path

import matplotlib

matplotlib.use('Agg')
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import Circle, Rectangle  # noqa: E402

ROOT = Path(__file__).resolve().parents[3]
for p in ('sim/scenario_params', 'intent/sigma_bridge', 'eval/runner'):
    sys.path.insert(0, str(ROOT / p))
from eval_runner.task_success_geom import expected_vantage_local  # noqa: E402
from scenario_params.params import _SCENARIOS  # noqa: E402

OUT = ROOT / 'paper/figures/revision_r1'
R_MIN, R_MAX, BETA, TOL = 0.9, 1.8, 1 / 6, 0.5
INK, MID, LIGHT, FILL = '#222222', '#4a4a4a', '#9a9a9a', '#d9d9d9'
# (이름, 중심 x, y, 크기 x, y) — livingroom_base.sdf 충돌 상자
FURNITURE = [('sofa', -1.8, 1.5, 2.0, 0.9), ('TV stand', -1.8, -1.5, 1.6, 0.4),
             ('', 2.0, -1.0, 1.4, 0.8), ('', 2.0, -0.4, 0.45, 0.45), ('', 2.0, -1.6, 0.45, 0.45)]
MUGS = [(1.7, -1.0), (2.0, -1.0), (2.3, -1.0)]
# 커피 테이블은 시뮬레이터 화면대로 원형(연구자 2026-12-01 "시뮬레이터 상에서는 원형인데 평면도에서는 사각형") —
# Fuel OpenRobotics/CoffeeTable 메시 지름 88.85 × 축척 0.00817 = 0.73 m. 충돌 상자(1.0 × 0.6 m)는 드론이 1.65 m 높이로
# 날아 닿지 않으므로 평면도에는 보이는 모양을 그린다.
COFFEE = (-1.8, 0.5, 0.726 / 2)


def viewpoints():
    lr = _SCENARIOS['livingroom']
    ux, uy, uz = lr['world']
    sx, sy, sz = lr['spawn']
    vp = {}
    for s in ('S5', 'S6'):
        v = expected_vantage_local(s)
        vp[s] = (v[0] + sx, v[1] + sy, v[2] + sz)
        d3 = ((vp[s][0] - ux) ** 2 + (vp[s][1] - uy) ** 2 + (vp[s][2] - uz) ** 2) ** 0.5
        print(s, 'viewpoint world', [round(x, 3) for x in vp[s]], '3D distance to user %.3f' % d3)
    return (ux, uy), (sx, sy), vp


def draw(ax, k=1.0):
    """평면도를 ax 에 그린다. k = 글자 크기 배율(그림 5 합성본 make_scene_fig.py 가 같은 함수를 쓴다)."""
    (ux, uy), (sx, sy), vp = viewpoints()
    ax.add_patch(Rectangle((-3.0, -2.0), 6.0, 4.0, facecolor='white', edgecolor=INK, lw=1.2))
    for name, x, y, w, h in FURNITURE:
        ax.add_patch(Rectangle((x - w / 2, y - h / 2), w, h, facecolor=FILL, edgecolor=MID, lw=0.6))
        if name:
            ax.text(x, y, name, fontsize=4.8 * k, color=INK, ha='center', va='center', linespacing=0.95)
    ax.add_patch(Circle(COFFEE[:2], COFFEE[2], facecolor=FILL, edgecolor=MID, lw=0.6))
    ax.text(COFFEE[0], COFFEE[1], 'coffee\ntable', fontsize=4.4 * k, color=INK, ha='center', va='center', linespacing=0.95)
    ax.text(2.0, -0.4, 'chair', fontsize=4.2 * k, color=INK, ha='center', va='center')
    ax.text(2.0, -1.6, 'chair', fontsize=4.2 * k, color=INK, ha='center', va='center')
    for x, y in MUGS:
        ax.plot(x, y, 'o', ms=2.2, color=INK)
    ax.text(2.0, -0.8, 'dining table', fontsize=4.2 * k, color=INK, ha='center', va='center')
    # 회피 반경(사용자 높이 수평 단면)
    room = Rectangle((-3.0, -2.0), 6.0, 4.0, transform=ax.transData)
    for r, ls in ((R_MIN, '--'), ((1 + BETA) * R_MAX, ':')):
        c = ax.add_patch(Circle((ux, uy), r, facecolor='none', edgecolor=INK, lw=0.7, ls=ls))
        c.set_clip_path(room)
    ax.text(ux + 0.76, uy - 0.70, r'$r_\mathrm{min}$', fontsize=5 * k, color=INK, ha='left', va='center')
    ax.text(2.16, 1.05, r'$(1{+}\beta)$' + '\n' + r'$r_\mathrm{max}$', fontsize=4.8 * k, color=INK, ha='left',
            va='center', linespacing=1.0)
    # 사용자 · 드론 출발점
    ax.plot(ux, uy, 'o', ms=5, color=INK, zorder=5)
    ax.text(ux, uy + 0.17, 'user', fontsize=5.2 * k, color=INK, ha='center', va='bottom', fontweight='bold')
    ax.plot(sx, sy, '^', ms=4.5, mfc='white', mec=INK, mew=0.8, zorder=5)
    # 관측 지점 + 성공 허용 0.5 m
    for s, lab, tx, ty in (('S6', 'sofa viewpoint', -0.95, -0.02),
                           ('S5', 'drone start and\nmug viewpoint', 0.35, -1.1)):
        x, y, _ = vp[s]
        ax.add_patch(Circle((x, y), TOL, facecolor='none', edgecolor=MID, lw=0.6, ls=(0, (2, 1.5))))
        ax.plot(x, y, 'x', ms=4, mew=1.0, color=INK, zorder=6)
        ax.text(tx, ty, lab, fontsize=4.6 * k, color=INK, ha='center', va='top', linespacing=1.0)
    ax.plot([2.3, 2.8], [1.72, 1.72], color=INK, lw=1.0)
    ax.text(2.55, 1.77, '0.5 m', fontsize=4.6 * k, color=INK, ha='center', va='bottom')
    ax.set_xlim(-3.05, 3.05)
    ax.set_ylim(-2.05, 2.05)
    ax.set_aspect('equal')
    ax.axis('off')


def main():
    fig, ax = plt.subplots(figsize=(2.15, 1.5))
    draw(ax)
    OUT.mkdir(parents=True, exist_ok=True)
    for ext in ('pdf', 'png'):
        fig.savefig(OUT / f'r1_floorplan.{ext}', dpi=300, bbox_inches='tight', pad_inches=0.01)
    print('wrote', OUT / 'r1_floorplan.pdf')


if __name__ == '__main__':
    main()
