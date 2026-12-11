# -*- coding: utf-8 -*-
"""Pass 11 (reviewer request: a-priori envelope for Corollary 5, per-instant fractions).

Re-runs the truth-band judge of supp2/truth_error.py for the cells of the 1,058-trial
measured-buffer group and dumps, for every computation instant t_k, the quantities that
the corollary uses, computed exactly as truth_hyp.judge does:
  g_k        = |q_k - u(t_k)| - (1+beta) r_min - delta           (band: g_k <= 0.15 m)
  eps_k      = |p_k - q_k| + v_drone * (path excess_k + path_delay)  (augmented, as in judge)
  ebar_k     = max |v(t) - u_k| over [t_k, t_{k+1}] (true velocity vs held command)
  H7_k, H8_k = conditions(eps_k, ebar_k, v_user, beta) evaluated per instant
The trial maxima of eps_k and ebar_k are written too, so they can be compared with the
existing eps_tb / e_bar_tb columns (validation).

Run inside the sim container (same environment as truthband/run_truthband.sh), e.g.
  bash paper/ijcas_r1/analysis/pass11/run_dump.sh
Output: paper/ijcas_r1/analysis/pass11/instants/<cell>.csv (instant rows) and <cell>_trials.csv.
"""
import argparse
import bisect
import csv
import math
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[3]
sys.path.insert(0, str(REPO / 'paper' / 'ijcas_r1' / 'analysis' / 'supp2'))
import truth_error as TE  # noqa: E402
import truth_hyp as TH  # noqa: E402
import truth_lib as L  # noqa: E402

H0 = TH.H0
CUR = {}
INST = []
TRIAL = []


def instant_rows(px4, g_rec, g_stamp, g_loc, sp, user_at, r_min, beta, delta, v_user, path_delay):
    gain = 1.0 + beta
    p_rec = [t for t, _, _, _ in px4]
    vel = TH.true_velocity(g_stamp, g_loc)
    v_drone = max(math.hypot(*v) for v in vel)
    t_g0, t_g1 = g_rec[0], g_rec[-1]
    excess = L.truth_path_excess(g_rec, g_stamp)
    pd = path_delay if path_delay is not None else 0.0
    ks = []
    for t, u in sp:  # same as TH.judge
        j = L.latest_before(p_rec, t)
        arr = L.arrival_sim_time(g_rec, g_stamp, t)
        q = None if arr is None else L.interp_at(g_stamp, g_loc, arr[1], max_gap_s=TH.MAX_GAP_S)
        if j < 0 or q is None:
            continue
        g = math.dist(q, user_at(t)) - gain * r_min - delta
        jt = L.latest_before(g_rec, t)
        ks.append((t, arr[1], q, g, math.dist(px4[j][3], q), u, excess[jt] if 0 <= jt < len(excess) else 0.0))
    rows = []
    for n, k in enumerate(ks):
        eps_k = k[4] + v_drone * (k[6] + pd)
        has_next = n + 1 < len(ks)
        ebar_k = None
        if has_next:
            b = ks[n + 1]
            i0 = bisect.bisect_left(g_stamp, k[1])
            i1 = bisect.bisect_right(g_stamp, b[1])
            vals = [math.dist(vel[i], k[5]) for i in range(i0, max(i0 + 1, i1)) if i < len(vel)]
            ebar_k = max(vals) if vals else 0.0
        if ebar_k is not None:
            ret_ok, buf_ok, bound = TH.conditions(eps_k, ebar_k, v_user, beta, r_min)
        else:
            ret_ok = buf_ok = None
            bound = (1.0 + beta) * r_min - (ebar_k or 0.0)  # unused
        rows.append(dict(t_rec=round(k[0], 4), sim_k=round(k[1], 4), g_k=round(k[3], 4),
                         in_band=int(k[3] <= H0), eps_k=round(eps_k, 5), eps_raw_k=round(k[4], 5),
                         path_term_k=round(v_drone * (k[6] + pd), 5),
                         has_next=int(has_next), ebar_k=('' if ebar_k is None else round(ebar_k, 5)),
                         T_k=('' if not has_next else round(ks[n + 1][0] - k[0], 4)),
                         H7_k=('' if ret_ok is None else int(ret_ok)), H8_k=('' if buf_ok is None else int(buf_ok)),
                         inside_k=('' if ret_ok is None else int(ret_ok and buf_ok)),
                         v_user=v_user, beta=beta, v_drone=round(v_drone, 4)))
    return rows, ks, v_drone


def judge_wrap(px4, g_rec, g_stamp, g_loc, sp, user_at, r_min, beta, delta, v_user, path_delay, holds, d_truth_min):
    out = ORIG_JUDGE(px4, g_rec, g_stamp, g_loc, sp, user_at, r_min, beta, delta, v_user, path_delay, holds, d_truth_min)
    key = dict(CUR)
    if not sp or not px4 or len(g_stamp) < 3:
        return out
    rows, ks, v_drone = instant_rows(px4, g_rec, g_stamp, g_loc, sp, user_at, r_min, beta, delta, v_user, path_delay)
    for r in rows:
        r.update(key)
    INST.extend(rows)
    band_eb = [r['ebar_k'] for r in rows if r['in_band'] and r['ebar_k'] != '']
    TRIAL.append(dict(key, n_inst=len(rows), n_band_inst=sum(r['in_band'] for r in rows),
                      eps_max_aug=(max((r['eps_k'] for r in rows), default='')),
                      ebar_max_band=(max(band_eb) if band_eb else ''),
                      eps_tb_judge=out.get('eps_tb', ''), e_bar_tb_judge=out.get('e_bar_tb', ''),
                      verdict_tb=out.get('verdict_tb', ''), entered_band_tb=out.get('entered_band_tb', ''),
                      h9_delivery_tb=out.get('h9_delivery_tb', ''), beta=beta))
    return out


ORIG_JUDGE = TH.judge
TH.judge = judge_wrap
ORIG_PROCESS = TE.process


def process_wrap(run_dir, bb, trial_dir, delta, ratio_run):
    CUR.clear()
    CUR.update(run=run_dir.name, backbone=bb, trial_id=trial_dir.name)
    return ORIG_PROCESS(run_dir, bb, trial_dir, delta, ratio_run)


TE.process = process_wrap


def write(path, rows):
    if not rows:
        return
    keys = []
    for r in rows:
        keys += [k for k in r if k not in keys]
    with open(path, 'w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=keys)
        w.writeheader()
        w.writerows(rows)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--cell', required=True, help='cell name used for output files')
    ap.add_argument('--runs', nargs='+', required=True)
    a = ap.parse_args()
    outdir = HERE / 'instants'
    outdir.mkdir(parents=True, exist_ok=True)
    INST.clear()
    TRIAL.clear()
    for rd in a.runs:
        run_dir = Path(rd)
        delta, ratio, _ = TE.x14.resolve_buffer(str(run_dir))
        for bbdir in sorted(p for p in run_dir.iterdir() if p.is_dir() and not p.name.startswith('_')):
            for td in sorted(p for p in bbdir.iterdir() if (p / 'trial_meta.yaml').is_file()):
                try:
                    TE.process(run_dir, bbdir.name, td, delta, ratio)
                except Exception as e:  # noqa: BLE001
                    print('FAIL', run_dir.name, bbdir.name, td.name, repr(e), file=sys.stderr)
    write(outdir / f'{a.cell}_instants.csv', INST)
    write(outdir / f'{a.cell}_trials.csv', TRIAL)
    print(f'{a.cell}: trials {len(TRIAL)} instants {len(INST)}', file=sys.stderr)


if __name__ == '__main__':
    main()
