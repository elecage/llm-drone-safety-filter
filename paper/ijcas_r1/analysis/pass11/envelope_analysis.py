# -*- coding: utf-8 -*-
"""Pass 11: a-priori envelope of Corollary 5 (H7, H8) and per-instant fractions.

Inputs : paper/ijcas_r1/analysis/pass11/instants/<cell>_instants.csv and <cell>_trials.csv (instant_dump.py),
         paper/ijcas_r1/analysis/truthband/<cell>.csv (trial membership, wall_contact, h9_delivery_tb),
         obstruct_table.py rows_of() for the 1,058-trial group (same filters as the reported table).
Outputs: paper/ijcas_r1/analysis/pass11/envelope.json (numbers) and printed tables (redirected to envelope_tables.md).
Envelope constants (proposed configuration): u_max = 0.5, gamma = 4.0, r_min = 0.9, beta = 0.35.
Closed form (w = ebar + v_user + 2 eps u / r + gamma eps):
  H7: ebar <= u - v_user - 2u eps^2 / r^2   (2026-12-06, mock re-review 16 M1: the unit-vector identity
      n.nhat = 1 - |n - nhat|^2 / 2 with (L1) gives the quadratic direction term; the earlier linear term was weaker)
  H8: ebar <= gamma beta r - v_user - (2u/r + gamma) eps
  crossing: root of 2u eps^2 / r^2 - (2u/r + gamma) eps + gamma beta r - u = 0
"""
import csv
import json
import math
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
TB = HERE.parent / 'truthband'
sys.path.insert(0, str(TB))
import obstruct_table as OT  # noqa: E402

U, G, R, B = 0.5, 4.0, 0.9, 0.35
BUF = B * R


def h7(eps, ebar, v):
    return ebar + v + 2 * eps * eps * U / (R * R) <= U


def h8(eps, ebar, v):
    w = ebar + v + 2 * eps * U / R + G * eps
    return B * R >= w / G


def inside(eps, ebar, v, u=U, g=G, r=R, b=B):
    kk = 2 * eps * u / r
    w = ebar + v + kk + g * eps
    return (ebar + v + 2 * eps * eps * u / (r * r) <= u) and (b * r >= w / g)


def bound_ebar(eps, v, u=U, g=G, r=R, b=B):
    """Largest admissible ebar at eps for the two conditions."""
    return min(u - v - 2 * eps * eps * u / (r * r), g * b * r - v - (2 * u / r + g) * eps)


def eps_zero_ebar(v, u=U, g=G, r=R, b=B):
    """Largest eps with ebar = 0 (H7 and H8 separately, and the min)."""
    e7 = r * math.sqrt((u - v) / (2 * u))
    e8 = (g * b * r - v) / (2 * u / r + g)
    return e7, e8, min(e7, e8)


def load_instants(cell):
    p = HERE / 'instants' / f'{cell}_instants.csv'
    if not p.exists():
        return []
    return list(csv.DictReader(open(p, encoding='utf-8')))


def keyset(rows):
    return {(r['run'], r['backbone'], r['trial_id']) for r in rows}


def main():
    out = {}
    # 1. trial membership of the 1,058-trial group (same filters as obstruct_table.py)
    members = []  # (cell_file, row)
    for name, _ in OT.CELLS_840:
        names = name if isinstance(name, tuple) else (name,)
        for n in names:
            base = n.split(':')[0]
            for r in OT.rows_of(n):
                members.append((base, r))
    print(f'group trials (CSV rows): {len(members)}')
    # obstruction and band status from the existing per-cell CSV (the same columns as the reported table)
    keys_by_cell = {}
    for base, r in members:
        keys_by_cell.setdefault(base, set()).add((r['run'], r['backbone'], r['trial_id']))
    meta = {}
    for base, r in members:
        meta[(base, r['run'], r['backbone'], r['trial_id'])] = r
    # 2. per-instant rows for group trials
    rows = []
    for base in keys_by_cell:
        for ir in load_instants(base):
            k = (base, ir['run'], ir['backbone'], ir['trial_id'])
            if k in meta:
                ir['cell'] = base
                ir['_meta'] = meta[k]
                rows.append(ir)
    print(f'instant rows in group: {len(rows)}')
    # trial-level sanity
    trial_keys = set((r['cell'], r['run'], r['backbone'], r['trial_id']) for r in rows)
    out['n_group_trials_csv'] = len(members)
    out['n_group_trials_with_instants'] = len(trial_keys)

    def obstructed(r):
        m = r['_meta']
        return (m.get('wall_contact') in ('1', '1.0')) or (m.get('h9_delivery_tb') in ('0', '0.0')) or (m.get('run') == 'supp12_p' and m.get('ceiling_contact') in ('1', '1.0'))

    def stats(rs, v=0.0):
        band = [r for r in rs if r['in_band'] == '1']
        band_nb = [r for r in band if r['has_next'] == '1']
        ins = 0
        h7n = h8n = 0
        for r in band_nb:
            e, eb = float(r['eps_k']), float(r['ebar_k'])
            vv = v
            if inside(e, eb, vv):
                ins += 1
            h7n += h7(e, eb, vv)
            h8n += h8(e, eb, vv)
        n = len(band_nb)
        # trials: band trials, and whether every band instant is inside
        tr = {}
        for r in band_nb:
            k = (r['cell'], r['run'], r['backbone'], r['trial_id'])
            tr.setdefault(k, [0, 0])
            tr[k][0] += 1
            tr[k][1] += inside(float(r['eps_k']), float(r['ebar_k']), vv)
        all_in = sum(1 for k, (n_, i_) in tr.items() if n_ == i_)
        return dict(band_instants=len(band), band_with_next=n, inside=ins,
                    frac_inside=(ins / n if n else None), frac_H7=(h7n / n if n else None),
                    frac_H8=(h8n / n if n else None), band_trials=len(tr), trials_all_band_inside=all_in,
                    eps_band_p50=None)

    by_trial = {}
    for r in rows:
        by_trial.setdefault((r['cell'], r['run'], r['backbone'], r['trial_id']), []).append(r)
    all_rs = rows
    unob = [r for r in rows if not obstructed(r)]
    # trials with per-trial CSV meta
    trial_unob = {k for k, rs in by_trial.items() if not obstructed(rs[0])}
    trial_both = set()
    for k, rs in by_trial.items():
        m = rs[0]['_meta']
        if (m.get('entered_band_tb') in ('1', '1.0')) and (m.get('h7_tb') in ('1', '1.0')) and (m.get('h8_tb') in ('1', '1.0')) and not obstructed(rs[0]):
            trial_both.add(k)
    trial_band = {k for k, rs in by_trial.items() if rs[0]['_meta'].get('entered_band_tb') in ('1', '1.0')}
    trial_band_unob = trial_band & trial_unob
    out['trials_band'] = len(trial_band)
    out['trials_band_unobstructed'] = len(trial_band_unob)
    out['trials_band_unob_H7H8'] = len(trial_both)
    print('band trials (CSV):', len(trial_band), 'unobstructed:', len(trial_band_unob), 'unob & H7&H8:', len(trial_both))

    def sel(keys):
        return [r for r in rows if (r['cell'], r['run'], r['backbone'], r['trial_id']) in keys]

    res = {}
    res['all_group'] = stats(all_rs, 0.0)
    res['band_trials_all'] = stats(sel(trial_band), 0.0)
    res['obstructed_band_trials'] = stats(sel(trial_band - trial_band_unob), 0.0)
    res['unobstructed_all_trials'] = stats(sel(trial_unob), 0.0)
    res['band_unobstructed_59'] = stats(sel(trial_band_unob), 0.0)
    res['band_unob_H7H8_48'] = stats(sel(trial_both), 0.0)
    res['unob_band_trials_failing_H7H8'] = stats(sel(trial_band_unob - trial_both), 0.0)
    res['band_unobstructed_59_v0.1'] = stats(sel(trial_band_unob), 0.1)
    res['band_unob_H7H8_48_v0.1'] = stats(sel(trial_both), 0.1)
    res['all_group_v0.1'] = stats(all_rs, 0.1)
    out['fractions'] = res
    for k, v in res.items():
        print(k, {a: (round(b, 4) if isinstance(b, float) else b) for a, b in v.items()})

    # 3. per-instant band-set distributions (for the figure and the report)
    band_pts = [(float(r['eps_k']), float(r['ebar_k']), r['cell'], int(r['in_band']),
                 int(r['has_next']), (r['cell'], r['run'], r['backbone'], r['trial_id']) in trial_band_unob)
                for r in rows if r['in_band'] == '1' and r['has_next'] == '1']
    out['band_points_n'] = len(band_pts)
    eps_list = sorted(p[0] for p in band_pts)
    eb_list = sorted(p[1] for p in band_pts)
    def pct(a, q):
        if not a:
            return None
        k = (len(a) - 1) * q
        lo, hi = int(math.floor(k)), int(math.ceil(k))
        return a[lo] + (a[hi] - a[lo]) * (k - lo)
    out['band_eps_pct'] = {q: pct(eps_list, q) for q in (0.5, 0.95, 1.0)}
    out['band_ebar_pct'] = {q: pct(eb_list, q) for q in (0.5, 0.95, 1.0)}

    # 4. closed-form envelope numbers
    env = {}
    for v in (0.0, 0.1):
        e7, e8, emax = eps_zero_ebar(v)
        env[f'v{v}'] = dict(eps_max_at_ebar0_H7=e7, eps_max_at_ebar0_H8=e8, eps_max_at_ebar0=emax,
                            ebar_max_at_eps0=U - v if U - v < G * B * R - v else G * B * R - v,
                            ebar_max_eps_grid={round(e, 3): round(bound_ebar(e, v), 4) for e in
                                               [0.0, 0.05, 0.1, 0.15, 0.174, 0.19, 0.2, 0.22, 0.2465]})
    out['envelope'] = env
    # H7 = H8 boundary crossing at v = 0: 2u e^2/r^2 - (2u/r + g) e + (g b r - u) = 0, smaller root
    qa, qb, qc = 2 * U / R ** 2, -(2 * U / R + G), G * B * R - U
    out['crossing_eps_star'] = (-qb - math.sqrt(qb * qb - 4 * qa * qc)) / (2 * qa)
    out['selection_check'] = dict(H7_lhs=0.31 + 2 * 0.174 ** 2 * U / R ** 2, H7_bound=U,
                                  H8_w_over_gamma=(0.31 + 2 * 0.174 * U / R + G * 0.174) / G, H8_bound=B * R)
    out['gamma_min_H8_at_sel'] = (0.31 + 2 * 0.174 * U / R) / (B * R - 0.174)
    with open(HERE / 'envelope.json', 'w', encoding='utf-8') as f:
        json.dump(out, f, ensure_ascii=False, indent=1, default=str)
    return out, band_pts, trial_band_unob


if __name__ == '__main__':
    main()
