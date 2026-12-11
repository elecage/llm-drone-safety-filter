"""Q1 supplement: false-candidate q05/q10 cells (run adr0051_supp2_false_low, b2, S6).
Not in per_trial.csv, so no paper SR to match; no-dwell is the same rule as sr_dwell.py."""
import os
import csv, glob, math, sqlite3, struct, statistics, sys, collections
sys.argv = sys.argv[:1]
exec(open(os.path.expanduser('~/LLM_Drone/paper/ijcas_r1/analysis/pass6/sr_dwell.py')).read().split("rows = []")[0])
res = collections.defaultdict(list)
for db3 in sorted(glob.glob(f'{R}/results/runs/adr0051_supp2_false_low/gemma-4-e4b/*/*_0.db3')):
    name = db3.split('/')[-1]
    q = 'q05' if 'k-false-q05' in name else 'q10' if 'k-false-q10' in name else None
    if q is None:
        continue
    pos = load_positions(db3)
    md = max_dwell(pos, expected_vantage_local('S6'), DEFAULT_DELTA_M)
    res[q].append(md)
    with open(f'{OUT}/sr_dwell_false_low_trials.csv', 'a') as f:
        f.write(f'{name},{q},{md:.3f}\n')
for q, v in res.items():
    print(q, 'n=', len(v), 'SR(no dwell)=', sum(x > 0 for x in v), 'SR(1s)=', sum(x >= 1 for x in v), 'SR(2s)=', sum(x >= 2 for x in v), 'median max-dwell=', round(statistics.median(v), 2))
