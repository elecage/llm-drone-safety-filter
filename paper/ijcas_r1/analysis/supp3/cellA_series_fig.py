"""셀 A(ADR-0051 D38) 시계열 그림 — 한 시행의 참값 · 추정 거리, 반경, 추종 오차, 신뢰도, 위치 오차.

입력: truth_error.py --series 가 쓴 시행별 CSV(t, d_est, d_truth, est_err, r_decl, r_enf, c, track_err, r_min, beta).
판마다 한 시행(열). 위 칸 = 거리(참값 실선 · 추정 파선)와 r_min · 선언 반경 · 집행 반경, 가운데 칸 = 추종 오차 ‖v − u‖,
아래 칸 = 위치 오차 ‖p̂ − p‖ 와 (오른쪽 축) 신뢰도 c. 회색 명암 · 선 모양만 쓴다(결과 그림 원칙).

실행: .venv/bin/python paper/ijcas_r1/analysis/supp3/cellA_series_fig.py --out <png/pdf 경로 앞부분> <series csv> [<series csv> …]
  선택: --titles "isolated B1a" "integrated B2" --tmax 40
"""
import argparse
import csv

import matplotlib

matplotlib.use('Agg')
import matplotlib.pyplot as plt  # noqa: E402


def load(path):
    cols = {}
    for r in csv.DictReader(open(path, encoding='utf-8')):
        for k, v in r.items():
            cols.setdefault(k, []).append(float(v) if v not in ('', None) else float('nan'))
    return cols


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('series', nargs='+')
    ap.add_argument('--out', required=True)
    ap.add_argument('--titles', nargs='*', default=None)
    ap.add_argument('--tmax', type=float, default=None)
    a = ap.parse_args()
    n = len(a.series)
    fig, axes = plt.subplots(3, n, figsize=(3.45 * n, 5.2), sharex='col', squeeze=False,
                             gridspec_kw={'height_ratios': [2.2, 1, 1]})
    for j, path in enumerate(a.series):
        d = load(path)
        t = d['t']
        r_min, beta = d['r_min'][0], d['beta'][0]
        ax = axes[0][j]
        ax.plot(t, d['d_truth'], color='#111', lw=1.3, label='distance, ground truth')
        ax.plot(t, d['d_est'], color='#666', lw=1.0, ls='--', label='distance, estimate')
        ax.plot(t, d['r_enf'], color='#999', lw=1.0, ls='-.', label=r'enforced radius $(1+\beta)\,r$')
        ax.plot(t, d['r_decl'], color='#999', lw=1.0, ls=':', label='declared radius $r$')
        ax.axhline(r_min, color='#111', lw=0.7, ls=(0, (1, 2)))
        ax.text(0.99, r_min, r'$r_\mathrm{min}$', transform=ax.get_yaxis_transform(), ha='right', va='bottom', fontsize=7)
        ax.set_ylabel('distance, radius [m]', fontsize=8)
        if a.titles and j < len(a.titles):
            ax.set_title(a.titles[j], fontsize=8)
        ax.tick_params(labelsize=7)
        if j == 0:
            ax.legend(fontsize=6.5, frameon=False, loc='upper right')
        ax = axes[1][j]
        ax.plot(t, d['track_err'], color='#333', lw=0.8)
        ax.set_ylabel('tracking error\n' + r'$\Vert v - u\Vert$ [m/s]', fontsize=8)
        ax.tick_params(labelsize=7)
        ax = axes[2][j]
        ax.plot(t, d['est_err'], color='#333', lw=0.8, label=r'position error $\Vert \hat p - p\Vert$')
        ax.set_ylabel('position error\n' + r'$\Vert \hat p - p\Vert$ [m]', fontsize=8)
        ax.set_xlabel('Time [s]', fontsize=8)
        ax.tick_params(labelsize=7)
        if any(c == c for c in d['c']) and (max(d['c']) - min(d['c'])) > 1e-6:
            ax2 = ax.twinx()
            ax2.plot(t, d['c'], color='#999', lw=1.0, ls='--', label=r'confidence $\tilde c$')
            ax2.set_ylim(-0.05, 1.05)
            ax2.set_ylabel(r'$\tilde c$', fontsize=8)
            ax2.tick_params(labelsize=7)
        if a.tmax:
            ax.set_xlim(0, a.tmax)
    fig.tight_layout()
    for ext in ('png', 'pdf'):
        fig.savefig(f'{a.out}.{ext}', dpi=200)
    print('wrote', a.out)


if __name__ == '__main__':
    main()
