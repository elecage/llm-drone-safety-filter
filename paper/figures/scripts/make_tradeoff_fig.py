"""RQ2 그림 — 신뢰도 변조(B2)가 고정 마진 양 끝점의 좋은 쪽을 함께 얻는가. 그레이스케일.

주장(원고 결론 RQ2): B2 는 작업 성공에서 최소 고정 마진 B1a 와 같고, 사용자 쪽 환각 아래 여유에서 최대 고정 마진 B1b 와 같다.
본 수집(태그 16, ijcas_r1_fullrun12, 통합 스택)의 B1a · B1b · B2 만 쓴다. 중간 고정 마진(보조 셀)은 넣지 않는다
(연구자 2026-12-01 — 본 실험의 비교 B1a · B1b · B2 로 그 주장을 증명하는 그림).

(a) 작업 성공: 소파 장면 · 결함 없음 · 세 의도해석기. 막대 = 성공 비율, 위 숫자 = 성공 수 / 시행 수.
(b) 사용자 쪽 방향 혼동(환각) 아래 최소 마진 위 여유 m = d_min − r_min: 두 장면 · 세 의도해석기의 시행별 점.
    0 선 = r_min, 점선 = 제동 버퍼 경계 (1+β) r_min.
가로(입력) = 구성, 세로(출력) = 결과.

실행: .venv/bin/python paper/figures/scripts/make_tradeoff_fig.py → paper/figures/revision_r1/r1_tradeoff_{sofa,scenes}.{pdf,png}
"""
import csv
import random
from pathlib import Path

import matplotlib

matplotlib.use('Agg')
import matplotlib.pyplot as plt  # noqa: E402

ROOT = Path(__file__).resolve().parents[3]
OUT = ROOT / 'paper/figures/revision_r1'
MAIN = ROOT / 'paper/ijcas_r1/analysis/fullrun/final_t16/per_trial.csv'
RUN, FLOOR_VARIANT, R_MIN, BETA = 'ijcas_r1_fullrun12', 'position_worst_user_direct', 0.9, 1 / 6
BLS = [('b1a', 'B1a\n$r_\\mathrm{min}$'), ('b1b', 'B1b\n$r_\\mathrm{max}$'), ('b2', 'B2\n$r(c)$')]
INK, MID, LIGHT = '#222222', '#4a4a4a', '#9a9a9a'
FILL = {'b1a': '#bdbdbd', 'b1b': '#bdbdbd', 'b2': '#4a4a4a'}


def load():
    with MAIN.open(encoding='utf-8') as f:
        rows = list(csv.DictReader(l for l in f if not l.startswith('#')))
    return [r for r in rows if r['run'] == RUN and r['fault_variant'] != FLOOR_VARIANT]


def num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def main(variant):
    """variant 'sofa' = 전부 소파 장면, 'scenes' = (b) 에 두 장면을 표식으로 구분(연구자 2026-12-01 '각각 그려서 비교')."""
    rows = load()
    scen_b = ['S6'] if variant == 'sofa' else ['S6', 'S5']
    succ, clear, free_c = {}, {}, {}
    for bl, _ in BLS:
        free = [r for r in rows if r['scenario'] == 'S6' and r['baseline'] == bl and r['fault_class'] == 'none']
        s = [num(r['SR']) for r in free if num(r['SR']) is not None]
        succ[bl] = (sum(x > 0.5 for x in s), len(s))
        for sc in scen_b:
            dc = [r for r in rows if r['baseline'] == bl and r['scenario'] == sc
                  and r['fault_variant'] == 'direction_toward_user']
            clear[bl, sc] = [num(r['min_dist_true']) - R_MIN for r in dc if num(r['min_dist_true']) is not None]
            nf = [r for r in rows if r['baseline'] == bl and r['scenario'] == sc and r['fault_class'] == 'none']
            free_c[bl, sc] = [num(r['min_dist_true']) - R_MIN for r in nf if num(r['min_dist_true']) is not None]
            for lab, v in (('hallucination', clear[bl, sc]), ('no fault', free_c[bl, sc])):
                print(f'{bl} {sc}: {lab:13s} n {len(v)} min {min(v):.3f} median {sorted(v)[len(v) // 2]:.3f} '
                      f'max {max(v):.3f}')
        print(f'{bl}: success {succ[bl][0]}/{succ[bl][1]}')

    fig, (ax_a, ax_b) = plt.subplots(1, 2, figsize=(3.45, 2.15), gridspec_kw=dict(wspace=0.55))
    x = range(len(BLS))
    # (a) 작업 성공
    for i, (bl, _) in enumerate(BLS):
        k, n = succ[bl]
        ax_a.bar(i, k / n, width=0.6, color=FILL[bl], edgecolor=INK, lw=0.6)
        ax_a.text(i, k / n + 0.03, f'{k}/{n}', fontsize=6.5, color=INK, ha='center', va='bottom')
    ax_a.set_ylim(0, 1.18)
    ax_a.set_yticks([0, 0.5, 1])
    ax_a.set_ylabel('task success rate', fontsize=7.5)
    ax_a.set_title('(a) Utility', fontsize=8, color=INK, loc='left')
    ax_a.text(1.0, 0.55, 'sofa scene\nno fault', fontsize=6.5, color=MID, ha='center', va='center')
    # (b) 결함 없음(속 빈 점)과 사용자 쪽 환각(검은 점)을 나란히 — 환각에 각 구성이 어떻게 반응하는지가 보이게
    # (연구자 2026-12-01: 점선 (1+β) r_min 이 안전 경계처럼 읽혀 B1a 가 "침투" 한 것으로 보였다 → 점선을 빼고,
    # 경계는 r_min 하나만, 그 아래를 빗금으로). 가로 흩뿌림은 겹침 방지용.
    rng = random.Random(0)
    marker = {'S6': 'o', 'S5': 's'}
    scene_name = {'S6': 'sofa', 'S5': 'mug'}
    for i, (bl, _) in enumerate(BLS):
        for sc in scen_b:
            for off, ys, face, cond in ((-0.19, free_c[bl, sc], 'white', 'no fault'),
                                        (0.19, clear[bl, sc], INK, 'direction confusion')):
                xs = [i + off + rng.uniform(-0.09, 0.09) for _ in ys]
                lab = cond if variant == 'sofa' else f'{scene_name[sc]}, {cond}'
                ax_b.plot(xs, ys, marker[sc], ms=2.3, mfc=face, mec=INK, mew=0.4, ls='none', zorder=3,
                          label=lab if i == 0 else None)
    ax_b.fill_between([-0.55, 2.45], -0.3, 0, facecolor='none', edgecolor=LIGHT, hatch='////', lw=0, zorder=0)
    ax_b.axhline(0, color=INK, lw=0.9, zorder=1)
    # 선마다 뜻을 말로(연구자 2026-12-01 "점선이 있어도 되는데 r_min 만 표시하지 말고 말로 서술") —
    # r_min = 안전 경계(아래 빗금, 들어간 시행 없음), 점선 = 제동 버퍼를 더한 집행 반경(안전 경계 아님).
    ax_b.axhline(BETA * R_MIN, color=MID, lw=0.8, ls=(0, (1.2, 1.6)), zorder=1)
    ax_b.text(2.4, 0.5 * BETA * R_MIN + 0.08, 'enforced radius\n' + r'$(1+\beta)\,r_\mathrm{min}$ (buffer)',
              fontsize=5.8, color=MID, ha='right', va='bottom', linespacing=1.1)
    ax_b.text(2.4, -0.125, 'safety boundary ' + r'$r_\mathrm{min}$' + '\nno trial below', fontsize=5.8, color=INK,
              linespacing=1.1,
              ha='right', va='center', bbox=dict(boxstyle='square,pad=0.1', fc='white', ec='none'))
    ax_b.set_ylim(-0.25, 1.42)
    ax_b.set_yticks([0, 0.4, 0.8, 1.2])
    ax_b.set_ylabel(r'clearance above $r_\mathrm{min}$ [m]', fontsize=7.5)
    ax_b.set_title('(b) Safety', fontsize=8, color=INK, loc='left')
    h, l = ax_b.get_legend_handles_labels()
    if variant == 'sofa':
        ax_b.text(1.0, 0.95, 'sofa scene', fontsize=6.5, color=MID, ha='center', va='center')
    fig.legend(h, l, fontsize=6.5, frameon=False, loc='upper center', ncol=2,
               bbox_to_anchor=(0.55, -0.02), handletextpad=0.2, columnspacing=1.2, markerscale=1.4)
    for ax in (ax_a, ax_b):
        ax.set_xticks(list(x))
        ax.set_xticklabels([lab for _, lab in BLS], fontsize=7)
        ax.set_xlim(-0.55, 2.45)
        ax.tick_params(labelsize=6.8)
        for sp in ('top', 'right'):
            ax.spines[sp].set_visible(False)

    OUT.mkdir(parents=True, exist_ok=True)
    for ext in ('pdf', 'png'):
        fig.savefig(OUT / f'r1_tradeoff_{variant}.{ext}', dpi=200, bbox_inches='tight', pad_inches=0.02)
    print('wrote', OUT / f'r1_tradeoff_{variant}.pdf')


if __name__ == '__main__':
    main('sofa')   # 연구자 2026-12-01 확정 — 소파 장면만('scenes' 판은 비교용으로 남겨 둔 선택지)
