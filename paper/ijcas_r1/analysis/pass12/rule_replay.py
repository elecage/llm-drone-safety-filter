# -*- coding: utf-8 -*-
"""Mock review pass 12, G35: deterministic referent-status rule vs affine r(c), by replay of recorded B2 trials.

Rule (no LLM signal): the target radius is r_min when the recorded referent-resolution signal s1 is at least 0.5
(one dominant candidate of the named class) and r_max otherwise (several candidates, no referent named, no match or
no detection). s1 carries the latch of the recorded estimator. The self-consistency s2 and log-probability s3 are not
used. (The report field n_detections counts all classes, so a named-class count is not available from the report.) The target is slewed with
the recorded rate bound, |dr/dt| <= (r_max - r_min) * dot_c_max. Mean radius uses the same time average as bar r.
Selection is that of pass6/twolevel/twolevel_replay.py (B2, live confidence, nominal configuration).
Run: .venv/bin/python paper/ijcas_r1/analysis/pass12/rule_replay.py
"""
import csv
import statistics
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[4]
OUT = Path(__file__).resolve().parent
sys.path.insert(0, str(REPO / 'paper/figures/scripts'))
for sub in ('eval/metrics', 'intent/confidence', 'sim/scenario_params'):
    sys.path.insert(0, str(REPO / sub))
from offline_rbar_profiles import _read_trial  # noqa: E402
from eval_metrics.counterfactual import parse_reports  # noqa: E402
from eval_metrics.overconservativeness import overconservativeness  # noqa: E402
from eval_metrics.schemas import TimeSeries  # noqa: E402
from scenario_params.params import tier1_cbf_params  # noqa: E402


def rbar(ts, rs):
    return overconservativeness(TimeSeries(timestamps=tuple(ts), values=tuple(rs)))


def run_trial(tdir, scene):
    raw, _ = _read_trial(tdir)
    reps = parse_reports(raw)
    p = tier1_cbf_params(scene)
    r_min, r_max = p['r_min'], p['r_max']
    dr = r_max - r_min
    ts = [int(r['stamp_ns']) * 1e-9 for r in reps]
    cs = [float(r['c_tilde']) for r in reps]
    dcm = max(float(r['dot_c_max']) for r in reps)
    aff = [r_min + (1 - c) * dr for c in cs]
    tgt = []
    n_llm = 0
    for r in reps:
        # referent-status rule on the detector signal alone: s1 (referent-resolution signal from the candidate
        # scores of the named class) >= 0.5 means one dominant candidate, otherwise several or none.
        # No referent named, no match, or no detection -> s1 = 0 -> r_max. The latch of the recorded estimator is kept.
        s1 = float(r['s1'])
        tgt.append(r_min if s1 >= 0.5 else r_max)
        n_llm += float(r['s2']) < 0.999 or float(r['s3']) < 0.999
    rl = [r_max]
    for k in range(1, len(ts)):
        step = dr * dcm * (ts[k] - ts[k - 1])
        rl.append(rl[-1] + max(-step, min(step, tgt[k] - rl[-1])))
    return dict(rbar_aff=rbar(ts, aff), rbar_rule=rbar(ts, rl), maxdiff=max(abs(a - b) for a, b in zip(aff, rl)), llm_share=n_llm / len(reps))


def main():
    perf = REPO / 'paper/ijcas_r1/analysis/fullrun/final_t16/per_trial.csv'
    rows = csv.DictReader(l for l in open(perf, encoding='utf-8') if not l.startswith('#'))
    jobs = []
    for x in rows:
        if x['baseline'] != 'b2' or x['confidence'] != 'live' or x['sensitivity'] != 'nominal':
            continue
        if x['user_disturbance'] != 'none' or x['radius_map'] != 'affine' or x['gate_event'] != 'none' or x['contention'] != 'none':
            continue
        if x['run'] == 'ijcas_r1_fullrun12' and x['scenario'] in ('S5', 'S6'):
            grp = 'main'
        elif x['run'] == 'adr0051_s7_t16' and x['scenario'] == 'S7':
            grp = 'two-chair'
        elif x['run'] == 'adr0051_candidate_profiles_t16' and x['scenario'] == 'S6':
            grp = 'candidate'
        else:
            continue
        cell = x['fault_class'] + '/' + x['fault_variant'] if grp != 'candidate' else x['candidate_profile']
        jobs.append((grp, x['run'], x['scenario'], cell, x['backbone'], x['trial_id']))
    res = []
    for grp, run, scene, cell, bb, tid in jobs:
        tdir = REPO / 'results/runs' / run / bb / tid
        if tdir.is_dir():
            o = run_trial(str(tdir), scene)
            o.update(group=grp, scene=scene, cell=cell, backbone=bb, trial_id=tid)
            res.append(o)
    with open(OUT / 'rule_replay_trials.csv', 'w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=['group', 'scene', 'cell', 'backbone', 'trial_id', 'rbar_aff', 'rbar_rule', 'maxdiff', 'llm_share'])
        w.writeheader()
        for o in res:
            w.writerow({k: (round(v, 4) if isinstance(v, float) else v) for k, v in o.items()})
    cells = {}
    for o in res:
        cells.setdefault((o['group'], o['scene'], o['cell'], o['backbone']), []).append(o)
    print('selected', len(jobs), 'replayed', len(res))
    print('group | scene | cell | backbone | n | mean rbar affine | mean rbar rule | diff of means | max trial |diff of rbar| | share of updates with s2 or s3 below 1')
    worst = 0.0
    for k in sorted(cells):
        v = cells[k]
        a = statistics.mean(o['rbar_aff'] for o in v)
        b = statistics.mean(o['rbar_rule'] for o in v)
        dt = max(abs(o['rbar_aff'] - o['rbar_rule']) for o in v)
        worst = max(worst, abs(a - b))
        sh = statistics.mean(o['llm_share'] for o in v)
        print(f"{k[0]} | {k[1]} | {k[2]} | {k[3]} | {len(v)} | {a:.3f} | {b:.3f} | {b - a:+.3f} | {dt:.3f} | {sh:.3f}")
    print(f'largest |difference of cell means| {worst:.3f} m')


if __name__ == '__main__':
    main()
