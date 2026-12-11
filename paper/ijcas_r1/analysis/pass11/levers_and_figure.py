# -*- coding: utf-8 -*-
"""Pass 11: design-lever sweeps on the recorded per-instant (eps_k, ebar_k) and the envelope figure.

Caveat (stated in the report): the sweeps evaluate H7/H8 algebraically on the recorded band instants.
They do NOT re-simulate the vehicle with another u_max, gamma, r_min or beta, so the tracking error
ebar_k recorded under u_max = 0.5 m/s is held fixed. Results are a first-order screen only.
"""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import envelope_analysis as EA  # noqa: E402
import matplotlib  # noqa: E402
matplotlib.use('Agg')
import matplotlib.pyplot as plt  # noqa: E402


def frac(pts, v, u=0.5, g=4.0, r=0.9, b=0.35, trials=None):
    n = ok = 0
    for e, eb, cell, inb, hn, unob in pts:
        if trials is not None and not trials(e, eb, cell, unob):
            continue
        n += 1
        ok += EA.inside(e, eb, v, u=u, g=g, r=r, b=b)
    return n, ok, (ok / n if n else None)


def main():
    out, pts, _ = EA.main()
    res = {}
    # all band instants with next (1,058 group) and the 59-unobstructed subset
    unob = lambda e, eb, cell, u_: u_
    sweeps = {
        'u_retreat': [dict(u=x) for x in (0.5, 0.55, 0.6, 0.7, 0.8)],
        'gamma': [dict(g=x) for x in (3.0, 3.5, 3.6, 4.0, 5.0)],
        'r_min': [dict(r=x) for x in (0.9, 0.92, 0.95, 1.0)],
        'beta': [dict(b=x) for x in (0.35, 0.4, 0.5)],
    }
    res['sweeps'] = {}
    for name, lst in sweeps.items():
        rows = []
        for kw in lst:
            d = dict(u=0.5, g=4.0, r=0.9, b=0.35)
            d.update(kw)
            n_all, ok_all, f_all = frac(pts, 0.0, **d)
            n_u, ok_u, f_u = frac(pts, 0.0, trials=lambda e, eb, c, uu: uu, **d)
            n_v, ok_v, f_v = frac(pts, 0.1, **d)
            rows.append(dict(setting=d, all_band_inst=n_all, inside_all=ok_all, frac_all=f_all,
                             frac_unob=f_u, frac_all_v01=f_v))
        res['sweeps'][name] = rows
    with open(HERE / 'levers.json', 'w', encoding='utf-8') as f:
        json.dump(res, f, ensure_ascii=False, indent=1, default=str)
    for k, rows in res['sweeps'].items():
        print('##', k)
        for r in rows:
            print(r)

    # figure: (eps_k, ebar_k) band instants with the envelope boundaries
    import numpy as np
    eps = np.array([p[0] for p in pts]); eb = np.array([p[1] for p in pts])
    unob_m = np.array([bool(p[5]) for p in pts])
    ins = np.array([EA.inside(e, b, 0.0) for e, b in zip(eps, eb)])
    fig, ax = plt.subplots(figsize=(6.4, 4.6))
    ax.scatter(eps[~ins], eb[~ins], s=5, c='#c0504d', alpha=0.45, label='band instant outside (H7 or H8 fails)')
    ax.scatter(eps[ins], eb[ins], s=5, c='#4f81bd', alpha=0.45, label='band instant inside (H7 and H8)')
    xs = np.linspace(0, 0.3, 300)
    for v, ls in ((0.0, '-'), (0.1, '--')):
        y = [max(0.0, EA.bound_ebar(x, v)) for x in xs]
        ax.plot(xs, y, 'k' + ls, lw=1.2, label=f'envelope boundary, $v_\\mathrm{{user}}$ = {v} m/s')
    ax.axvline(0.19, color='gray', lw=0.7, ls=':')
    ax.plot([0.174], [0.31], 'o', mfc='none', mec='k', ms=9, label='selection values (0.174 m, 0.31 m/s)')
    ax.set_xlabel(r'position error $\varepsilon$ [m] (per instant, with path term)')
    ax.set_ylabel(r'tracking error $\bar e_k$ [m/s] (per instant)')
    ax.set_xlim(0, 0.6); ax.set_ylim(0, 1.1)
    ax.legend(fontsize=7, loc='upper right')
    ax.set_title('Envelope of Corollary 5 (u_max 0.5, gamma 4, r_min 0.9, beta 0.35)', fontsize=9)
    fig.tight_layout()
    fig.savefig(HERE / 'envelope_fig.png', dpi=200)
    fig.savefig(HERE / 'envelope_fig.pdf')
    print('figure written', len(pts), 'band instants')


if __name__ == '__main__':
    main()
