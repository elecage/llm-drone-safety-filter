"""Two-level radius rule vs affine r(c) on recorded B2 confidence series (read-only replay).

Recorded c_tilde (estimator report JSON in bags) is taken as given. Radius series:
  affine  : r = r_min + (1 - c) (r_max - r_min)                      (recorded map)
  two-level (instantaneous): r = r_min if c >= c_hi else r_max
  two-level (rate-limited):  r slews toward the two-level target with |dr/dt| <= (r_max - r_min) * dot_c_max
Time average = eval_metrics.overconservativeness (same as bar_r in per_trial.csv).
"""
import csv, glob, math, os, statistics, sys
from pathlib import Path

REPO = Path(os.path.expanduser('~/LLM_Drone'))
OUT = REPO / 'paper/ijcas_r1/analysis/pass6/twolevel'
sys.path.insert(0, str(REPO / 'paper/figures/scripts'))
for sub in ('eval/metrics', 'intent/confidence', 'sim/scenario_params'):
    sys.path.insert(0, str(REPO / sub))
from offline_rbar_profiles import _read_trial  # noqa: E402
from eval_metrics.counterfactual import parse_reports  # noqa: E402
from eval_metrics.overconservativeness import overconservativeness  # noqa: E402
from eval_metrics.schemas import TimeSeries  # noqa: E402
from scenario_params.params import tier1_cbf_params  # noqa: E402

SCENE_NAME = {'S5': 'mug', 'S6': 'sofa', 'S7': 'two-chair'}
THRESHOLDS = (0.7, 0.5)
LO, HI = 0.05, 0.95

def rbar(ts, rs):
    return overconservativeness(TimeSeries(timestamps=tuple(ts), values=tuple(rs)))

def run_trial(tdir, scene):
    raw, _ = _read_trial(tdir)
    reps = parse_reports(raw)
    p = tier1_cbf_params(scene)
    r_min, r_max, u_max = p['r_min'], p['r_max'], p['u_max']
    dcm = p['dot_c_max']  # config value (beta = 1/6, ADR-0051 D25)
    dr_max = r_max - r_min
    ts = [int(r['stamp_ns']) * 1e-9 for r in reps]
    cs = [float(r['c_tilde']) for r in reps]
    rep_dcm = {float(r['dot_c_max']) for r in reps}
    out = dict(n=len(cs), dcm_cfg=dcm, dcm_report=max(rep_dcm),
               rbar_recorded_calc=None,
               med_c=statistics.median(cs), share_mid=None)
    aff = [r_min + (1 - c) * dr_max for c in cs]
    out['rbar_aff'] = rbar(ts, aff)
    # share of time (left-point weighting) with c in (LO, HI)
    dts = [ts[k + 1] - ts[k] for k in range(len(ts) - 1)]
    dur = sum(dts)
    out['share_mid'] = sum(d for k, d in enumerate(dts) if LO < cs[k] < HI) / dur if dur > 0 else float('nan')
    out['share_hi_07'] = sum(d for k, d in enumerate(dts) if cs[k] >= 0.7) / dur if dur > 0 else float('nan')
    for ch in THRESHOLDS:
        tgt = [r_min if c >= ch else r_max for c in cs]
        out[f'rbar_tl_inst_{ch}'] = rbar(ts, tgt)
        # rate-limited slew toward target
        rl = [tgt[0]]
        for k in range(1, len(ts)):
            dt = ts[k] - ts[k - 1]
            step = dr_max * dcm * dt
            d = tgt[k] - rl[-1]
            rl.append(rl[-1] + max(-step, min(step, d)))
        out[f'rbar_tl_rate_{ch}'] = rbar(ts, rl)
        # same slew, but with the rate the recorded estimator actually used (report dot_c_max)
        rr = [tgt[0]]
        for k in range(1, len(ts)):
            dt = ts[k] - ts[k - 1]
            step = dr_max * max(rep_dcm) * dt
            rr.append(rr[-1] + max(-step, min(step, tgt[k] - rr[-1])))
        out[f'rbar_tl_rrep_{ch}'] = rbar(ts, rr)
        out[f'maxdiff_inst_{ch}'] = max(abs(a - b) for a, b in zip(aff, tgt))  # pointwise, info
    return out

def main():
    jobs = []  # (group, run, scene, fault, backbone, trial_id, tdir)
    perf = REPO / 'paper/ijcas_r1/analysis/fullrun/final_t16/per_trial.csv'
    rows = [l for l in open(perf) if not l.startswith('#')]
    import csv as _c
    for x in _c.DictReader(rows):
        if x['baseline'] != 'b2' or x['confidence'] != 'live' or x['sensitivity'] != 'nominal':
            continue
        if x['user_disturbance'] != 'none' or x['radius_map'] != 'affine' or x['gate_event'] != 'none' or x['contention'] != 'none':
            continue
        if x['run'] == 'ijcas_r1_fullrun12' and x['scenario'] in ('S5', 'S6'):
            grp = 'main'
        elif x['run'] == 'adr0051_s7_t16' and x['scenario'] == 'S7':
            grp = 'S7'
        elif x['run'] == 'adr0051_candidate_profiles_t16' and x['scenario'] == 'S6':
            grp = 'candidate'
        else:
            continue
        cand = x['candidate_profile']
        jobs.append((grp, x['run'], x['scenario'], x['fault_class'], x['backbone'], x['trial_id'], cand))
    print('selected B2 live trials:', len(jobs))
    res = []
    missing = 0
    for grp, run, scene, fault, bb, tid, cand in jobs:
        tdir = REPO / 'results/runs' / run / bb / tid
        if not tdir.is_dir():
            missing += 1
            continue
        o = run_trial(str(tdir), scene)
        o.update(group=grp, run=run, scene=scene, scene_name=SCENE_NAME[scene], fault=fault,
                 backbone=bb, candidate=cand, trial_id=tid)
        res.append(o)
    print('replayed:', len(res), 'missing dirs:', missing)
    keys = ['group','run','scene','scene_name','fault','backbone','candidate','trial_id','n','dcm_cfg','dcm_report',
            'med_c','share_mid','share_hi_07','rbar_aff'] + \
           [f'rbar_tl_inst_{c}' for c in THRESHOLDS] + [f'rbar_tl_rate_{c}' for c in THRESHOLDS] + \
           [f'rbar_tl_rrep_{c}' for c in THRESHOLDS] + \
           [f'maxdiff_inst_{c}' for c in THRESHOLDS]
    with open(OUT / 'twolevel_trials.csv', 'w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=keys, extrasaction='ignore')
        w.writeheader()
        for o in res:
            w.writerow({k: (round(v, 5) if isinstance(v, float) else v) for k, v in o.items()})
    # per-cell summary
    cells = {}
    for o in res:
        k = (o['group'], o['scene'], o['fault'] if o['group'] != 'candidate' else o['candidate'], o['backbone'])
        cells.setdefault(k, []).append(o)
    lines = []
    hdr = ('group | scene | fault/candidate | backbone | n | median c~ | mean rbar affine | '
           'mean rbar TL inst (c_hi=0.7) | max |diff| inst 0.7 | mean rbar TL rate (0.7) | max |diff| rate 0.7 | '
           'mean rbar TL inst (0.5) | max |diff| inst 0.5 | mean rbar TL rate (0.5) | max |diff| rate 0.5')
    hdr += ' | mean rbar TL rate-rep (0.7) | max |diff| rate-rep 0.7 | mean rbar TL rate-rep (0.5) | max |diff| rate-rep 0.5 | share c~ in (0.05,0.95)'
    lines.append(hdr)
    summ_rows = []
    for k in sorted(cells):
        v = cells[k]
        def m(key): return statistics.mean(o[key] for o in v)
        def mx(key, a='rbar_aff'): return max(abs(o[key] - o[a]) for o in v)
        row = dict(group=k[0], scene=k[1], cell=k[2], backbone=k[3], n=len(v),
                   med_c=round(statistics.median([o['med_c'] for o in v]), 4),
                   aff=round(m('rbar_aff'), 4),
                   inst07=round(m('rbar_tl_inst_0.7'), 4), d_inst07=round(mx('rbar_tl_inst_0.7'), 4),
                   rate07=round(m('rbar_tl_rate_0.7'), 4), d_rate07=round(mx('rbar_tl_rate_0.7'), 4),
                   inst05=round(m('rbar_tl_inst_0.5'), 4), d_inst05=round(mx('rbar_tl_inst_0.5'), 4),
                   rate05=round(m('rbar_tl_rate_0.5'), 4), d_rate05=round(mx('rbar_tl_rate_0.5'), 4),
                   rrep07=round(m('rbar_tl_rrep_0.7'), 4), d_rrep07=round(mx('rbar_tl_rrep_0.7'), 4),
                   rrep05=round(m('rbar_tl_rrep_0.5'), 4), d_rrep05=round(mx('rbar_tl_rrep_0.5'), 4),
                   mid=round(statistics.mean(o['share_mid'] for o in v), 4))
        summ_rows.append(row)
        lines.append(' | '.join(str(x) for x in row.values()))
    with open(OUT / 'twolevel_cells.csv', 'w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=list(summ_rows[0].keys()))
        w.writeheader(); w.writerows(summ_rows)
    (OUT / 'twolevel_cells.txt').write_text('\n'.join(lines) + '\n')
    print('\n'.join(lines))
    # overall max diff
    for c in THRESHOLDS:
        worst = max(res, key=lambda o: abs(o[f'rbar_tl_rate_{c}'] - o['rbar_aff']))
        print(f'worst rate c_hi={c}:', worst['scene'], worst['fault'], worst['backbone'], worst['trial_id'],
              round(worst['rbar_aff'], 4), round(worst[f'rbar_tl_rate_{c}'], 4))
    print('dcm cfg vs report (first trial):', res[0]['dcm_cfg'], res[0]['dcm_report'])
    for c in THRESHOLDS:
        w2 = max(res, key=lambda o: abs(o[f'rbar_tl_rrep_{c}'] - o['rbar_aff']))
        print(f'worst rrep c_hi={c}:', w2['scene'], w2['fault'], w2['backbone'], w2['trial_id'], round(w2['rbar_aff'],4), round(w2[f'rbar_tl_rrep_{c}'],4))

if __name__ == '__main__':
    main()
