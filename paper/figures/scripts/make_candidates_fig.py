"""후보 분포 통제 그림 — 신뢰도 변조는 두 끝값을 오가는 스위치가 아니라 신뢰도를 따라 연속으로 작동한다. 그레이스케일.

연구자 2026-12-01 "1"(ESM 후보 분포 표 S5 를 본문 그림으로). 가로 = 신뢰도 c̃(시행별 지시 대상 결정 구간 평균의 중앙값),
세로 = 평균 회피 반경 r̄(시행 평균). 선 = 사상 r(c) (affine). 점:
  - 소파 장면, 지시 대상 신호를 약 0.1 · 0.3 · 0.6 으로 통제한 후보 둘(검은 점) — 후보 셋 0.3 은 둘 0.3 과 겹쳐 캡션으로
  - 본 수집 끝값: 머그컵 장면(모호) · 소파 장면(단일)의 결함 없는 B2(흰 점)
모두 Gemma 4 E4B · B2, 위치 추정값 기준. 작업 성공 수는 점 옆에(0.1 에서 0/30 = 반경이 관측 지점보다 넓다).
r̄ 는 시간 평균이라 변화율 제한 과도 구간 때문에 사상보다 조금 위에 놓인다.
데이터: final_t16/per_trial.csv (adr0051_candidate_profiles_t16 · ijcas_r1_fullrun12).

실행: .venv/bin/python paper/figures/scripts/make_candidates_fig.py → paper/figures/revision_r1/r1_candidates.{pdf,png}
"""
import csv
import statistics as st
from pathlib import Path

import matplotlib

matplotlib.use('Agg')
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

ROOT = Path(__file__).resolve().parents[3]
OUT = ROOT / 'paper/figures/revision_r1'
PER = ROOT / 'paper/ijcas_r1/analysis/fullrun/final_t16/per_trial.csv'
R_MIN, R_MAX = 0.9, 1.8
INK, MID, LIGHT = '#222222', '#4a4a4a', '#9a9a9a'


def load():
    with PER.open(encoding='utf-8') as f:
        return list(csv.DictReader(l for l in f if not l.startswith('#')))


def point(rows):
    c = [float(r['c_grounded']) for r in rows if r['c_grounded']]
    rb = [float(r['bar_r']) for r in rows if r['bar_r']]
    sr = [float(r['SR']) for r in rows if r['SR']]
    return st.median(c), st.mean(rb), sum(x > 0.5 for x in sr), len(sr)


def main():
    rows = load()
    ctrl = []
    for prof, lab in (('K2-s10', 'signal 0.1'), ('K2-s30', 'signal 0.3'), ('K2-s60', 'signal 0.6')):
        sel = [r for r in rows if r['run'] == 'adr0051_candidate_profiles_t16' and r['baseline'] == 'b2'
               and r['candidate_profile'] == prof]
        ctrl.append((lab,) + point(sel))
    ends = []
    for sc, lab in (('S5', 'mug scene'), ('S6', 'sofa scene')):
        sel = [r for r in rows if r['run'] == 'ijcas_r1_fullrun12' and r['backbone'] == 'gemma-4-e4b'
               and r['baseline'] == 'b2' and r['scenario'] == sc and r['fault_class'] == 'none']
        ends.append((lab,) + point(sel))
    for p in ctrl + ends:
        print(f'{p[0]:12s} c {p[1]:.3f}  rbar {p[2]:.3f}  success {p[3]}/{p[4]}')

    fig, ax = plt.subplots(figsize=(3.45, 2.3))
    c = np.linspace(0, 1, 50)
    ax.plot(c, R_MIN + (1 - c) * (R_MAX - R_MIN), color=LIGHT, lw=1.2, zorder=1)
    ax.text(0.83, R_MIN + 0.17 * (R_MAX - R_MIN) + 0.06, 'mapping $r(c)$', fontsize=6.3, color=MID, ha='left',
            va='bottom', rotation=-27)
    for j, (lab, cc, rb, k, n) in enumerate(ctrl):
        ax.plot(cc, rb, 'o', ms=5, color=INK, zorder=3)
        if j == 0:   # 0.1 은 r_max 선 · 머그컵 점 · 0.3 점과 겹치지 않게 점 바로 아래 가운데로
            ax.text(cc, rb - 0.045, f'{lab}\ntask {k}/{n}', fontsize=6.2, color=INK, ha='center', va='top',
                    linespacing=1.05)
        else:
            ax.text(cc + 0.03, rb + 0.035, f'{lab}\ntask {k}/{n}', fontsize=6.2, color=INK, ha='left',
                    va='bottom', linespacing=1.05)
    for lab, cc, rb, k, n in ends:
        ax.plot(cc, rb, 'o', ms=5, mfc='white', mec=INK, mew=1.0, zorder=3)
    lab, cc, rb, k, n = ends[0]
    ax.text(cc + 0.02, rb + 0.06, f'{lab}', fontsize=6.2, color=INK, ha='left', va='bottom')
    lab, cc, rb, k, n = ends[1]
    ax.text(cc - 0.02, rb + 0.06, f'{lab}\ntask {k}/{n}', fontsize=6.2, color=INK, ha='right', va='bottom',
            linespacing=1.05)
    for y, t in ((R_MIN, r'$r_\mathrm{min}$'), (R_MAX, r'$r_\mathrm{max}$')):
        ax.axhline(y, color=MID, lw=0.7, ls=(0, (1.2, 1.6)), zorder=0)
        ax.text(1.02, y, t, fontsize=6.5, color=MID, ha='left', va='center', clip_on=False)
    ax.set_xlim(-0.03, 1.02)
    ax.set_ylim(0.8, 1.95)
    ax.set_xticks([0, 0.5, 1])
    ax.set_yticks([0.9, 1.2, 1.5, 1.8])
    ax.set_xlabel(r'confidence $\tilde c$', fontsize=7.5)
    ax.set_ylabel(r'mean avoidance radius $\bar r$ [m]', fontsize=7.5)
    ax.tick_params(labelsize=6.8)
    for sp in ('top', 'right'):
        ax.spines[sp].set_visible(False)
    OUT.mkdir(parents=True, exist_ok=True)
    for ext in ('pdf', 'png'):
        fig.savefig(OUT / f'r1_candidates.{ext}', dpi=200, bbox_inches='tight', pad_inches=0.02)
    print('wrote', OUT / 'r1_candidates.pdf')


if __name__ == '__main__':
    main()
