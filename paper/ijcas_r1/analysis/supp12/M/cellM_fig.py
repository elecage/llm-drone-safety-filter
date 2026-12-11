"""셀 M(ADR-0051 D48) 절충 그림 — 제안 구성(β 0.35 · r_max 1.5 m)에서 고정 마진 대 신뢰도 변조. 그레이스케일.

본문 RQ2 그림 fig:rq2(파일 r1_tradeoff, 2026-12-05 연구자 "그렇게 해" — 명목 β 판은 ESM 으로).
주장(한 문장): 측정 오차로 고른 버퍼에서, 결함 없는 과제를 모두 끝내는 고정 마진 가운데 지시 대상 없는 이동 아래
신뢰도 변조만큼 여유를 남기는 것은 없다. 다만 사용자 쪽을 확신하는 명령 아래 변조의 여유는 최소 고정 마진 수준이다.

(a) 결함 없는 소파 과제 성공: 가로(입력) = 다섯 구성, 세로(출력) = 성공률, 막대 위 = 성공 / 시행.
(b) 참값 최근접 − r_min, 두 묶음: 지시 대상 없는 이동(방향 혼동) · 신뢰도 1 로 고정한 사용자 쪽 이동.
    시행별 점, 막대 · 숫자 = 시행 최소. 고정 마진은 신뢰도를 읽지 않으므로 둘째 묶음에서 방향 혼동 비행을 빗금으로 다시 쓴다.
가로(입력) = 구성, 세로(출력) = 결과. 범주 사이 선 없음. 0 선 = r_min(말로 표기).

입력: cellM_merged.csv(셀 M · 셀 A U · 셀 K Gemma 소파, `summary.md`), 신뢰도 1 사용자 쪽 이동 =
../../truthband/conf_user_b035.csv 의 B2 Gemma 10 시행(supp4_conf_user_b035_c1). 모두 Gemma 4 E4B.
실행: .venv/bin/python paper/ijcas_r1/analysis/supp12/M/cellM_fig.py → 같은 폴더 fig/cellM_tradeoff · paper/figures/revision_r1/r1_tradeoff.{pdf,png}
"""
import csv
import random
from pathlib import Path

import matplotlib

matplotlib.use('Agg')
import matplotlib.pyplot as plt  # noqa: E402

HERE = Path(__file__).resolve().parent
CONF = HERE.parents[1] / 'truthband' / 'conf_user_b035.csv'
FIG_OUT = HERE.parents[4] / 'paper/figures/revision_r1'   # 본문 그림 fig:rq2 (2026-12-05)
R_MIN = 0.9
INK, LIGHT = '#222222', '#9a9a9a'
CFG = [('b1a_beta0.35-rmax1.5', 'B1a, fixed 0.9 m', '#e6e6e6'),
       ('b1b_beta0.35-rmax1.1', 'fixed 1.1 m', '#cfcfcf'),
       ('b1b_beta0.35-rmax1.3', 'fixed 1.3 m', '#b3b3b3'),
       ('b1b_beta0.35-rmax1.5', 'B1b, fixed 1.5 m', '#959595'),
       ('b2_beta0.35-rmax1.5', 'B2, modulated', '#3a3a3a')]
W = 0.16


def clearances(rows, key, fc):
    return [float(r['min_dist_truth']) - R_MIN for r in rows if r['cfg'] == key and r['fault_class'] == fc]


def bar(ax, x, vals, fill, hatched, rnd, top):
    lo = min(vals)
    ax.bar(x, lo, width=W * 0.92, color=fill, edgecolor=INK, lw=0.5, zorder=2, hatch='////' if hatched else None)
    if not hatched:
        ax.plot([x + rnd.uniform(-0.045, 0.045) for _ in vals], vals, ls='none', marker='o', ms=1.4, mfc='white',
                mec=INK, mew=0.35, zorder=3)
    ax.text(x, max(vals) + 0.03 * top, f'{lo:.2f}', rotation=90, fontsize=5.2, ha='center', va='bottom', color=INK)


def main():
    rows = list(csv.DictReader(open(HERE / 'cellM_merged.csv', encoding='utf-8')))
    conf = [float(r['min_dist_truth']) - R_MIN for r in csv.DictReader(open(CONF, encoding='utf-8'))
            if r['baseline'] == 'b2' and r['backbone'] == 'gemma-4-e4b']
    plt.rcParams.update({'font.size': 7, 'axes.linewidth': 0.6})
    fig = plt.figure(figsize=(3.45, 3.2))
    gs = fig.add_gridspec(2, 2, width_ratios=[1, 1.15], height_ratios=[1, 1.35])
    ax_a = fig.add_subplot(gs[0, 0])
    ax_leg = fig.add_subplot(gs[0, 1])
    ax_leg.axis('off')
    ax_b = fig.add_subplot(gs[1, :])
    rnd = random.Random(0)
    ax_a.set_ylim(-0.16, 1.45)
    ax_b.set_ylim(-0.16, 1.45)
    for i, (key, _, fill) in enumerate(CFG):
        x = (i - 2) * W
        free = [r for r in rows if r['cfg'] == key and r['fault_class'] == 'none']
        n_ok = sum(r['success'] == '1' for r in free)
        ax_a.bar(x, n_ok / len(free), width=W * 0.92, color=fill, edgecolor=INK, lw=0.5, zorder=2)
        ax_a.text(x, n_ok / len(free) + 0.04, f'{n_ok}/{len(free)}', rotation=90, fontsize=5.2, ha='center',
                  va='bottom', color=INK)
        dc = clearances(rows, key, 'hallucination')
        bar(ax_b, x, dc, fill, False, rnd, 1.45)
        if key.startswith('b2_'):
            bar(ax_b, 1 + x, conf, fill, False, rnd, 1.45)
        else:   # 고정 마진은 신뢰도를 읽지 않는다 — 같은 방향 혼동 비행을 빗금으로
            bar(ax_b, 1 + x, dc, fill, True, rnd, 1.45)
    ax_a.set_xticks([])   # 2026-12-05 판 (a) 아래 남은 눈금 제거
    ax_a.axhline(0, color=INK, lw=0.8, zorder=1)
    ax_a.set_yticks([0, 0.5, 1])
    ax_a.set_ylabel('task success rate')
    ax_a.set_title('(a) Task success without faults', loc='left', fontsize=7.5)
    ax_a.set_xlim(-0.5, 0.5)
    ax_b.set_xlim(-0.55, 1.55)
    ax_b.axhline(0, color=INK, lw=0.8, zorder=1)
    ax_b.text(0.5, -0.03, 'minimum safety margin $r_\\mathrm{min}$', fontsize=5.8, ha='center', va='top', color=INK)
    ax_b.set_xticks([0, 1])
    ax_b.set_xticklabels(['move naming no referent\n(direction confusion)', 'confident move\ntoward the user (c = 1)'],
                         fontsize=6.5)
    ax_b.set_yticks([0, 0.4, 0.8, 1.2])
    ax_b.set_ylabel('smallest clearance\nabove $r_\\mathrm{min}$ in truth [m]')
    ax_b.set_title('(b) Clearance under a move toward the user', loc='left', fontsize=7.5)
    for ax in (ax_a, ax_b):
        ax.spines[['top', 'right']].set_visible(False)
        ax.tick_params(length=2, width=0.5)
    handles = [plt.Rectangle((0, 0), 1, 1, fc=f, ec=INK, lw=0.5) for _, _, f in CFG]
    handles.append(plt.Rectangle((0, 0), 1, 1, fc='white', ec=INK, lw=0.5, hatch='////'))
    handles.append(plt.Line2D([], [], marker='o', ms=2.4, mfc='white', mec=INK, mew=0.5, ls='none'))
    ax_leg.legend(handles, [lab for _, lab, _ in CFG] + ['fixed margin, same flights\nas direction confusion', 'trial'],
                  loc='center left', fontsize=5.8, frameon=False, handlelength=1.2, borderaxespad=0)
    fig.tight_layout(h_pad=1.0, w_pad=0.6)
    out = HERE / 'fig'
    out.mkdir(exist_ok=True)
    for ext in ('pdf', 'png'):
        fig.savefig(out / f'cellM_tradeoff.{ext}', dpi=200, bbox_inches='tight', pad_inches=0.02)
        fig.savefig(FIG_OUT / f'r1_tradeoff.{ext}', dpi=200, bbox_inches='tight', pad_inches=0.02)
    print('wrote', out / 'cellM_tradeoff.pdf')


if __name__ == '__main__':
    main()
