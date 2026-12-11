"""그림 D — 실험 설계 흐름도(6 장 시뮬레이션 설정). 그레이스케일.

입력(장면 · 의도해석기 · 결함 채널) → 연결선 → 두 평가 구성(통합 스택 · 티어 1 격리 하한 검증) → 각 구성의 지표와 연구 질문,
아래 띠에 보조 셀. 내용은 원고 6 장(기준선 표, 결함 주입 · 평가 구성 소절, 지표 소절)과 같다.

실행: .venv/bin/python paper/figures/scripts/make_design_fig.py → paper/figures/revision_r1/r1_design.{pdf,png}
"""
from pathlib import Path

import matplotlib

matplotlib.use('Agg')
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch  # noqa: E402

ROOT = Path(__file__).resolve().parents[3]
OUT = ROOT / 'paper/figures/revision_r1'

INK, MID, EDGE = '#222222', '#4a4a4a', '#7a7a7a'
FILL_IN, FILL_EVAL, FILL_OUT = '#f2f2f2', '#dedede', '#f7f7f7'
TFS, BFS = 7.4, 6.6


def box(ax, x, y, w, h, title, body, fill, ls='-'):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle='round,pad=0.003,rounding_size=0.01',
                                facecolor=fill, edgecolor=EDGE, lw=0.8, ls=ls))
    ax.text(x + 0.01, y + h - 0.022, title, fontsize=TFS, color=INK, ha='left', va='top', fontweight='bold')
    if body:
        ax.text(x + 0.01, y + h - 0.095, body, fontsize=BFS, color=MID, ha='left', va='top', linespacing=1.22)


def line(ax, p, q, head=False):
    ax.add_patch(FancyArrowPatch(p, q, arrowstyle='-|>' if head else '-', mutation_scale=7, color=MID, lw=0.8,
                                 shrinkA=0, shrinkB=0))


def main():
    fig = plt.figure(figsize=(7.1, 2.6))
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.axis('off')

    # 입력(세 상자)
    xi, wi = 0.004, 0.258
    ins = [(0.71, 0.285, 'Scene (living room)', 'mug scene: three identical\nmugs, ambiguous referent\nsofa scene: one sofa'),
           (0.485, 0.2, '$\\it{Intent\\ interpreter}$', 'GPT-4o, Gemma 4 E4B,\nLlama 3.2 11B-Vision'),
           (0.23, 0.23, 'Faults (integrated only)', 'none, hallucination,\nadversarial, attribute false\ndetection, cognitive lapse')]
    for y, h, t, b in ins:
        box(ax, xi, y, wi, h, t, b, FILL_IN)
    # 연결선(버스)
    xb = xi + wi + 0.025
    for y, h, _, _ in ins:
        line(ax, (xi + wi, y + h / 2), (xb, y + h / 2))
    line(ax, (xb, 0.345), (xb, 0.853))

    # 평가 구성
    xe, we = xb + 0.03, 0.318
    evals = [(0.555, 0.44, 'Integrated-stack evaluation',
              'all layers: intent layer, Tier 2 gate (B4),\nintent-to-control interface, Tier 1, Tier 0\n'
              'baselines B0 to B4, normal and fault\n840 trials per $\\it{intent\\ interpreter}$'),
             (0.23, 0.3, 'Tier 1 isolated floor verification',
              'adversarial setpoint into the avoidance\nregion, guard and gate removed\n'
              'baselines B0, B1a, B1b, B2\n80 trials per $\\it{intent\\ interpreter}$')]
    for y, h, t, b in evals:
        box(ax, xe, y, we, h, t, b, FILL_EVAL)
        line(ax, (xb, y + h / 2), (xe, y + h / 2), head=True)

    # 각 구성의 지표와 질문
    xo, wo = xe + we + 0.035, 1 - (xe + we + 0.035) - 0.004
    outs = [(0.555, 0.44, 'Measures and questions',
             '$V_\\mathrm{floor}$, clearance $m$ $\\rightarrow$ RQ1\n'
             'efficiency $\\bar r$, utility SR, ARS $\\rightarrow$ RQ2\n'
             'loop period, inference latency $\\rightarrow$ RQ3\n'
             '$\\it{intent\\ interpreter}$ swap $\\rightarrow$ C1\n'
             'gate decisions $\\rightarrow$ C3'),
            (0.23, 0.3, 'Measures and questions',
             '$V_\\mathrm{floor}$, clearance $m$ of the\nTier 1 filter alone $\\rightarrow$ RQ1')]
    for y, h, t, b in outs:
        box(ax, xo, y, wo, h, t, b, FILL_OUT)
        line(ax, (xe + we, y + h / 2), (xo, y + h / 2), head=True)

    # 보조 셀
    box(ax, xi, 0.0, 0.992, 0.2, 'Supplementary cells with Gemma 4 E4B (ESM)',
        'user disturbance, processor contention, synthetic confidence, radius maps, parameter sensitivity, '
        'candidate distributions,\ndetector perturbation, gate specifications, two-chair scene, ground-truth pose',
        '#ffffff', ls=(0, (3, 2)))

    OUT.mkdir(parents=True, exist_ok=True)
    for ext in ('pdf', 'png'):
        fig.savefig(OUT / f'r1_design.{ext}', dpi=200, bbox_inches='tight', pad_inches=0.01)
    print('wrote', OUT / 'r1_design.pdf')


if __name__ == '__main__':
    main()
