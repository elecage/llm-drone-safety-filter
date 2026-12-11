"""안전–유용성 상충 관계 그림 (점검표 M11, 2026-12-01 밤 — 틀. 셀 G · C 결과가 들어오면 같은 명령으로 다시 낸다).

주장(한 문장): 모든 축에서 가장 좋은 고정 마진은 없고, 신뢰도 변조는 명령이 분명하면 작은 고정 마진처럼, 지시 대상이 없으면
큰 고정 마진처럼 동작하며, 확신 높은 명령(틀린 지시 대상 · 사용자 쪽)에서는 여유가 작은 마진 쪽으로 준다.

(a) 유용성: 가로(입력) = 관측 기하(명목 1.31 m · 먼 관측 지점 1.68 m), 막대 = 다섯 방식(고정 0.9 · 1.2 · 1.5 · 1.8 m, 변조),
    세로(출력) = 결함 없는 소파 과제 성공률. 막대 위 숫자 = 성공 / 시행.
(b) 안전: 가로(입력) = 명령 종류 — 지시 대상 없음(방향 혼동, 소파), 확신 높은 틀린 지시 대상(대상 바꿈, 머그컵),
    신뢰도 1 사용자 쪽(셀 C, 소파) — 막대 = 다섯 방식, 세로(출력) = 최소 마진 위 여유 m = 최근접 − r_min(추정 위치, 시행 최소).
빈 표식 = 계산 모델 예측(표 S7 · supp8/predict_g.txt, 추정 오차 없음). 아직 비행하지 않은 칸은 "not yet flown".
0 선은 최소 안전 마진 r_min(말로 표기). 범주 사이 선은 긋지 않는다. 그레이스케일, 변조만 짙게.

입력은 tradeoff_table.py 와 같다(`라벨=경로`, 라벨 = 기하):
  .venv/bin/python paper/ijcas_r1/analysis/tradeoff/tradeoff_fig.py \
    nominal=paper/ijcas_r1/analysis/fullrun/final_t16/per_trial.csv nominal=paper/ijcas_r1/analysis/d31/final/per_trial.csv \
    [nominal=<supp4_conf_user_c1 per_trial>] [nominal=<supp8_g23 per_trial>] [farther=<supp8_g1 per_trial>]
출력: 같은 폴더 fig/tradeoff_all.{pdf,png}
"""
import argparse
import csv
import sys
from collections import defaultdict
from pathlib import Path

import matplotlib

matplotlib.use('Agg')
import matplotlib.pyplot as plt  # noqa: E402

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import tradeoff_table as T  # noqa: E402

FIG_OUT = HERE.parents[3] / 'paper/figures/revision_r1'   # 2026-12-05 부터 ESM 그림 fig:rq2nominal(r1_tradeoff_nominal) — 본문 fig:rq2 는 셀 M 판(supp12/M/cellM_fig.py)
INK, MID, LIGHT = '#222222', '#4a4a4a', '#9a9a9a'
CTRL = T.CTRL
FILL = {'fixed 0.9': '#e6e6e6', 'fixed 1.2': '#cfcfcf', 'fixed 1.5': '#b3b3b3', 'fixed 1.8': '#959595', 'modulated': '#3a3a3a'}
LABEL = {'fixed 0.9': 'fixed 0.9 m', 'fixed 1.2': 'fixed 1.2 m', 'fixed 1.5': 'fixed 1.5 m', 'fixed 1.8': 'fixed 1.8 m',
         'modulated': 'modulated'}
GEOM = [('nominal', 'nominal viewpoint\n(1.31 m from user)'), ('farther', 'farther viewpoint\n(1.68 m from user)')]
# 2026-12-03 본문 RQ2 그림으로(연구자 "1"): 머그컵 대상 바꿈 묶음은 중간 마진을 비행하지 않아 뺀다.
CMD = [(('nominal', 'sofa', 'direction confusion'), 'move naming no referent\n(direction confusion)', 'dir'),
       (('nominal', 'sofa', 'confident toward user (c = 1)'), 'confident move\ntoward the user (c = 1)', 'conf')]
EXCLUDE_RUNS = ('adr0051_sensitivity_t16',)   # 민감도 셀의 명목 구성 — 표 S34 · S33 와 같게 본 수집 30 에피소드만


def load_cells(inputs, backbone):
    cells = defaultdict(list)
    for item in inputs:
        geo, path = item.split('=', 1)
        lines = [ln for ln in open(path, encoding='utf-8') if not ln.startswith('#')]
        for r in csv.DictReader(lines):
            if r.get('backbone') != backbone or (r.get('timing_flags') or '').strip():
                continue
            if r.get('run') in EXCLUDE_RUNS:
                continue
            if any((r.get(k) or d) != d for k, d in (('candidate_profile', 'none'), ('radius_map', 'affine'),
                                                     ('map_rate', 'shared'), ('gate_event', 'none'),
                                                     ('contention', 'none'), ('user_disturbance', 'none'))):
                continue
            c = T.controller(r)
            cond = T.COND.get((r['fault_class'], r.get('fault_variant') or 'none'))
            if c is None or cond is None:
                continue
            if c == 'modulated c=1':
                c, cond = 'modulated', 'confident toward user (c = 1)'
            cells[(geo, T.SCENE.get(r['scenario'], r['scenario']), cond, c)].append(r)
    return cells


def bar_group(ax, x0, values, model, width=0.15, hatched=()):
    """values: {ctrl: (y, label) or None}. model: {ctrl: y} or {}. hatched: 다른 조건의 비행을 다시 쓴 막대."""
    top = ax.get_ylim()[1]
    for i, c in enumerate(CTRL):
        x = x0 + (i - 2) * width
        v = values.get(c)
        mk = model.get(c)
        if mk is not None:
            ax.plot(x, mk, marker='o', ms=3.2, mfc='white', mec=INK, mew=0.7, ls='none', zorder=3)
        if v is None:
            ax.text(x, 0.02 * top, 'not yet flown', rotation=90, fontsize=5.2, color=LIGHT, ha='center', va='bottom')
            continue
        y, lab = v
        ax.bar(x, y, width=width * 0.92, color=FILL[c], edgecolor=INK, lw=0.5, zorder=2,
               hatch='////' if c in hatched else None)
        if lab:
            ax.text(x, max(y, mk if mk is not None else 0, 0) + 0.035 * top, lab, rotation=90, fontsize=5.2,
                    color=INK, ha='center', va='bottom')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('inputs', nargs='+')
    ap.add_argument('--backbone', default='gemma-4-e4b')
    a = ap.parse_args()
    cells = load_cells(a.inputs, a.backbone)
    plt.rcParams.update({'font.size': 7, 'axes.linewidth': 0.6})
    fig, (ax_a, ax_b) = plt.subplots(2, 1, figsize=(3.45, 3.75))

    ax_a.set_ylim(0, 1.45)
    ax_b.set_ylim(-0.12, 1.6)
    # (a) 유용성
    for gi, (geo, glab) in enumerate(GEOM):
        vals = {}
        for c in CTRL:
            rs = cells.get((geo, 'sofa', 'no fault', c), [])
            s = [T.f(r['SR']) for r in rs if T.f(r['SR']) is not None]
            vals[c] = (sum(x > 0.5 for x in s) / len(s), f'{int(sum(x > 0.5 for x in s))}/{len(s)}') if s else None
        model = T.MODEL.get((geo, 'sofa'), {}).get('SR', {})
        bar_group(ax_a, gi, vals, model)
    ax_a.set_xticks(range(len(GEOM)))
    ax_a.set_xticklabels([g for _, g in GEOM], fontsize=6.5)
    ax_a.set_ylim(0, 1.45)
    ax_a.set_yticks([0, 0.5, 1])
    ax_a.set_ylabel('task success rate')
    ax_a.set_title('(a) Task success without faults', loc='left', fontsize=7.5)

    # (b) 안전
    for gi, (key, _, mkey) in enumerate(CMD):
        geo, scene, cond = key
        vals = {}
        for c in CTRL:
            rs = cells.get((geo, scene, cond, c), [])
            m = [T.f(r['min_dist_true']) - T.R_MIN for r in rs if T.f(r['min_dist_true']) is not None]
            vals[c] = (min(m), f'{min(m):.2f}') if m else None
        model = T.MODEL.get((geo, scene), {}).get(mkey, {}) if mkey else {}
        hatched = ()
        if cond.startswith('confident toward user'):
            # 고정 마진은 신뢰도를 읽지 않으므로 이 명령은 방향 혼동과 같다 — 같은 장면의 방향 혼동 비행을 빗금으로 다시 쓴다.
            for c in CTRL[:-1]:
                rs = cells.get((geo, scene, 'direction confusion', c), [])
                m = [T.f(r['min_dist_true']) - T.R_MIN for r in rs if T.f(r['min_dist_true']) is not None]
                vals[c] = (min(m), f'{min(m):.2f}') if m else None
            hatched = tuple(CTRL[:-1])
        bar_group(ax_b, gi, vals, model, hatched=hatched)
    ax_b.axhline(0, color=INK, lw=0.8, zorder=1)
    ax_b.text(0.5, -0.03, 'minimum safety margin $r_\\mathrm{min}$', fontsize=5.8, ha='center', va='top', color=INK)
    ax_b.set_xticks(range(len(CMD)))
    ax_b.set_xticklabels([c for _, c, _ in CMD], fontsize=6.5)
    ax_b.set_ylim(-0.12, 1.6)
    ax_b.set_yticks([0, 0.4, 0.8, 1.2])
    ax_b.set_ylabel('smallest clearance\nabove $r_\\mathrm{min}$ [m]')
    ax_b.set_title('(b) Clearance under a move toward the user', loc='left', fontsize=7.5)

    for ax in (ax_a, ax_b):
        ax.spines[['top', 'right']].set_visible(False)
        ax.tick_params(length=2, width=0.5)
    handles = [plt.Rectangle((0, 0), 1, 1, fc=FILL[c], ec=INK, lw=0.5) for c in CTRL]
    handles.append(plt.Rectangle((0, 0), 1, 1, fc='white', ec=INK, lw=0.5, hatch='////'))
    handles.append(plt.Line2D([], [], marker='o', ms=3.2, mfc='white', mec=INK, ls='none'))
    fig.legend(handles, [LABEL[c] for c in CTRL] + ['fixed margin, same flights\nas direction confusion',
                                                    'computational model'], loc='lower center', ncol=3, fontsize=5.8,
               frameon=False, bbox_to_anchor=(0.5, -0.01), handlelength=1.2, columnspacing=0.8)
    fig.tight_layout(rect=(0, 0.13, 1, 1), h_pad=1.2)
    out = HERE / 'fig'
    out.mkdir(exist_ok=True)
    for ext in ('pdf', 'png'):
        fig.savefig(out / f'tradeoff_all.{ext}', dpi=200, bbox_inches='tight', pad_inches=0.02)
        fig.savefig(FIG_OUT / f'r1_tradeoff_nominal.{ext}', dpi=200, bbox_inches='tight', pad_inches=0.02)
    print('wrote', out / 'tradeoff_all.pdf', FIG_OUT / 'r1_tradeoff_nominal.pdf')


if __name__ == '__main__':
    main()
