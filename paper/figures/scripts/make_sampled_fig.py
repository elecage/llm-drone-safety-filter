"""그림 C — 표본화된 구현에서의 최소 마진(4 장, 따름정리 5). 그레이스케일, 문자 상수만.

(a) 사용자에서 바깥쪽으로 본 거리 축: r_min, 집행 경계 (1+beta) r_min, 폭 eta 의 띠, 버퍼 beta r_min 과
    따름정리가 허용하는 침투 깊이 w/gamma(버퍼 조건 beta r_min >= w/gamma 이면 버퍼 안).
(b) 설명용 궤적: 계산 시각 t_k 마다 명령을 내고 간격 T_k 동안 유지하는 필터와 1 차 추종 지연을 가진 기체.
    띠에 들어서면 필터가 접근을 늦추고, 추종 지연 때문에 집행 경계 안으로 조금 들어가지만 r_min 위에 머문다.
    궤적은 개념 설명용 단순 모델이며 실측이 아니다(캡션에 밝힌다).

실행: .venv/bin/python paper/figures/scripts/make_sampled_fig.py → paper/figures/revision_r1/r1_sampled.{pdf,png}
"""
from pathlib import Path

import matplotlib

matplotlib.use('Agg')
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

ROOT = Path(__file__).resolve().parents[3]
OUT = ROOT / 'paper/figures/revision_r1'

# 설명용 값(그림에는 문자 상수만 보인다)
R_MIN, BETA, ETA = 0.9, 1 / 6, 0.15
R_E = (1 + BETA) * R_MIN
W_G = 0.10                      # w / gamma (설명용, beta r_min = 0.15 보다 작게)
INK, MID, LIGHT, FILL = '#222222', '#4a4a4a', '#9a9a9a', '#e6e6e6'
FS = 8


def simulate():
    """유지 명령 + 1 차 추종 지연. 필터: g > eta 면 공칭 접근, 띠 안이면 u = max(u_nom, -gamma g)."""
    gamma, Tk, tau, dt = 4.0, 0.25, 0.22, 0.001
    u_nom = -0.45
    d, v, t = 1.65, u_nom, 0.0
    ts, ds, tks = [], [], []
    u = u_nom
    next_k = 0.0
    while t < 3.2:
        if t >= next_k - 1e-9:
            g = d - R_E
            u = max(u_nom, -gamma * g) if t < 2.4 else max(u_nom, -gamma * g, 0.0)
            tks.append(t)
            next_k += Tk
        v += (u - v) * dt / tau
        d += v * dt
        ts.append(t)
        ds.append(d)
        t += dt
    return np.array(ts), np.array(ds), np.array(tks), Tk


def panel_axis(ax):
    ax.set_xlim(0, 1.12)
    ax.set_ylim(R_MIN - 0.17, R_E + ETA + 0.12)
    ax.axis('off')
    x0 = 0.28
    ax.annotate('', xy=(x0, R_E + ETA + 0.1), xytext=(x0, R_MIN - 0.15),
                arrowprops=dict(arrowstyle='->', color=INK, lw=0.9))
    ax.text(x0 - 0.04, R_E + ETA + 0.1, 'distance from\nthe user', fontsize=7, color=INK, ha='right', va='top')
    # 띠
    ax.fill_between([x0, 0.95], R_E, R_E + ETA, color=FILL, lw=0)
    ax.text(0.62, R_E + ETA / 2, r'band $g \leq \eta$', fontsize=7.5, color=INK, ha='center', va='center')
    # 경계선
    ax.plot([x0, 0.95], [R_E, R_E], color=MID, lw=1.3, ls=(0, (1.2, 1.6)))
    ax.plot([x0, 0.95], [R_MIN, R_MIN], color=INK, lw=1.3, ls='--')
    ax.text(x0 - 0.03, R_E, r'$(1+\beta)\,r_\mathrm{min}$', fontsize=7.5, color=MID, ha='right', va='center')
    ax.text(x0 - 0.03, R_MIN, r'$r_\mathrm{min}$', fontsize=8, color=INK, ha='right', va='center')
    # 버퍼와 허용 침투
    ax.annotate('', xy=(0.36, R_MIN), xytext=(0.36, R_E), arrowprops=dict(arrowstyle='<->', color=MID, lw=0.8))
    ax.text(0.38, (R_MIN + R_E) / 2, r'buffer $\beta\, r_\mathrm{min}$', fontsize=7.5, color=MID, ha='left',
            va='center')
    ax.fill_between([0.7, 0.8], R_E - W_G, R_E, facecolor='none', edgecolor=LIGHT, hatch='////', lw=0)
    ax.annotate('', xy=(0.75, R_E - W_G), xytext=(0.75, R_E), arrowprops=dict(arrowstyle='<->', color=INK, lw=0.8))
    ax.text(0.82, R_E - W_G / 2, 'at most\n$w/\\gamma$', fontsize=7.5, color=INK, ha='left', va='center')
    ax.set_title('(a) Margins near the floor', fontsize=9, color=INK, loc='left', pad=2)


def panel_time(ax, ts, ds, tks, Tk):
    ax.fill_between([0, ts[-1]], R_E, R_E + ETA, color=FILL, lw=0)
    ax.axhline(R_E, color=MID, lw=1.1, ls=(0, (1.2, 1.6)))
    ax.axhline(R_MIN, color=INK, lw=1.2, ls='--')
    ax.plot(ts, ds, color=INK, lw=1.7)
    # 띠 안의 계산 시각
    in_band = [t for t in tks if np.interp(t, ts, ds) <= R_E + ETA + 0.02]
    for t in in_band:
        y = np.interp(t, ts, ds)
        ax.plot([t], [y], 'o', ms=3, color=INK, zorder=5)
    # 유지 간격 T_k 표시(한 구간)
    k = len(in_band) // 2
    t1, t2 = in_band[k], in_band[k] + Tk
    ytop = R_E + ETA + 0.06
    ax.annotate('', xy=(t2, ytop), xytext=(t1, ytop), arrowprops=dict(arrowstyle='<->', color=INK, lw=0.7))
    ax.text((t1 + t2) / 2, ytop + 0.01, '$T_k$', fontsize=7.5, color=INK, ha='center', va='bottom')
    for x in (t1, t2):
        ax.plot([x, x], [np.interp(x, ts, ds), ytop], color=LIGHT, lw=0.6, ls=':')
    dmin_i = int(np.argmin(ds))
    # 짧은 구간이라 양쪽 화살촉이 붙어 다이아몬드처럼 보이므로 치수선(|-|)으로(연구자 2026-12-01)
    ax.annotate('', xy=(ts[dmin_i], ds[dmin_i]), xytext=(ts[dmin_i], R_E),
                arrowprops=dict(arrowstyle='|-|, widthA=0.25, widthB=0.25', color=MID, lw=0.8,
                                shrinkA=0, shrinkB=0))
    ax.text(ts[dmin_i], ds[dmin_i] - 0.02, r'$\leq w/\gamma$', fontsize=7.5, color=MID, ha='center', va='top')
    ax.text(ts[-1] - 0.05, R_E + ETA - 0.012, r'band (width $\eta$)', fontsize=7, color=INK, ha='right', va='top')
    ax.set_xlim(0, ts[-1])
    ax.set_ylim(R_MIN - 0.08, R_E + ETA + 0.16)
    ax.set_yticks([R_MIN, R_E])
    ax.set_yticklabels([r'$r_\mathrm{min}$', r'$(1+\beta)\,r_\mathrm{min}$'])
    ax.set_xticks([])
    ax.set_xlabel('time (dots: computation instants $t_k$, command held for $T_k$)', fontsize=7.5)
    ax.set_ylabel('distance', fontsize=FS)
    ax.tick_params(labelsize=7.5)
    for sp in ('top', 'right'):
        ax.spines[sp].set_visible(False)
    ax.set_title('(b) Held commands and tracking lag', fontsize=9, color=INK, loc='left', pad=2)


def main():
    ts, ds, tks, Tk = simulate()
    fig = plt.figure(figsize=(7.1, 2.1))
    gs = fig.add_gridspec(1, 2, width_ratios=[0.85, 1.25], wspace=0.25, left=0.0, right=1.0, top=0.9, bottom=0.17)
    panel_axis(fig.add_subplot(gs[0]))
    panel_time(fig.add_subplot(gs[1]), ts, ds, tks, Tk)
    OUT.mkdir(parents=True, exist_ok=True)
    for ext in ('pdf', 'png'):
        fig.savefig(OUT / f'r1_sampled.{ext}', dpi=200, bbox_inches='tight', pad_inches=0.01)
    print('wrote', OUT / 'r1_sampled.pdf', f'(illustrative) min d - (1+b) r_min = {ds.min() - R_E:.3f}')


if __name__ == '__main__':
    main()
