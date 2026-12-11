# -*- coding: utf-8 -*-
"""ESM Figure S7 (A-8.3-06): command-level reliability diagram. Reads the analysis folder read-only.

2026-12-06 (ADR-0051 D54 scope narrowing): the two-chair scene (run adr0051_s7_t16) is no longer reported, so it is
excluded here, matching calib_report.py run with CALIB_EXCLUDE=adr0051_s7_t16 (calib_report_d54.txt, n 1,122).
"""
import csv, importlib.util, math, sys
from collections import Counter
from pathlib import Path
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parents[3]
AN = ROOT / 'paper/ijcas_r1/analysis/fullrun/final_t16'
OUT = ROOT / 'paper/figures/revision_r1'
spec = importlib.util.spec_from_file_location('calib_report', AN / 'calib_report.py')
cr = importlib.util.module_from_spec(spec); spec.loader.exec_module(cr)  # reuse cls() and the bin edges

def num(v):
    try:
        x = float(v); return None if math.isnan(x) else x
    except (TypeError, ValueError):
        return None

P = {(r['run'], r['backbone'], r['trial_id']): r for r in csv.DictReader(l for l in open(AN / 'per_trial.csv') if not l.startswith('#'))}
EXCL = {'adr0051_s7_t16'}  # D54: two-chair scene not reported
rows = []
for c in csv.DictReader(open(AN / 'calib_trials.csv')):
    p = P.get((c['run'], c['backbone'], c['trial_id']))
    if c['run'] in EXCL:
        continue
    if p is None or p['baseline'] not in ('b2', 'b3', 'b4') or p['fault_variant'] == 'position_worst_user_direct':
        continue
    if 'detector_perturbation' in c['run'] or 'candidate_profiles' in c['run'] and False:
        continue
    if 'detector_perturbation' in c['run'] or not int(c['n_inspect'] or 0) or num(p['c_grounded']) is None:
        continue
    if 'candidate_profiles' in c['run']:
        k = 3 if p['candidate_profile'].startswith('K3') else 2
    else:
        k = cr.K_SCENE[p['scenario']]
    tc = cr.cls(c['first_target'], c['first_class'])
    q = 0.0 if tc != cr.UTT_CLASS[p['scenario']] else 1.0 / k
    rows.append((num(p['c_grounded']), q, tc != cr.UTT_CLASS[p['scenario']]))
print('analysed commands', len(rows), 'wrong-class', sum(r[2] for r in rows))

pts = []
for lo, hi in zip(cr.BINS, cr.BINS[1:]):
    b = [r for r in rows if lo <= r[0] < hi]
    if not b:
        continue
    cbar = sum(r[0] for r in b) / len(b)
    qbar = sum(r[1] for r in b) / len(b)
    wbar = sum(r[2] for r in b) / len(b)
    pts.append((lo, min(hi, 1.0), len(b), cbar, qbar, wbar))
    print(f'[{lo:.1f},{min(hi,1):.1f}] n={len(b)} cbar={cbar:.3f} qbar={qbar:.3f} wrong={sum(r[2] for r in b)}/{len(b)}')

plt.rcParams['axes.unicode_minus'] = False
plt.rcParams['font.family'] = 'DejaVu Sans'
fig, ax = plt.subplots(figsize=(4.8, 4.0))
ax.plot([0, 1], [0, 1], ls='--', color='#888', lw=0.9, zorder=1)
ax.text(0.80, 0.88, r'$\bar q = \bar c$', fontsize=8, color='#666', ha='right', rotation=0)
xs = [p[3] for p in pts]
ax.scatter(xs, [p[4] for p in pts], s=[18 + 0.25 * p[2] for p in pts], color='#333333', zorder=3,
           label=r'expected correctness $\bar q$')
ax.scatter(xs, [p[5] for p in pts], s=[18 + 0.25 * p[2] for p in pts], facecolors='none',
           edgecolors='#333333', linewidths=1.2, zorder=3, label='share of wrong-class commands')
for p in pts:
    ax.annotate(f'n={p[2]}', (p[3], p[4]), xytext=(6, -3), textcoords='offset points', fontsize=7, color='#333')
ax.set_xlim(-0.03, 1.03); ax.set_ylim(-0.05, 1.05)
ax.set_xlabel(r'Mean confidence $\bar c$ in confidence bin', fontsize=9)
ax.set_ylabel(r'Mean value in bin', fontsize=9)
ax.tick_params(labelsize=8.5)
ax.legend(fontsize=7.5, loc='upper left', framealpha=0.9)
fig.tight_layout()
for ext in ('pdf', 'png'):
    fig.savefig(OUT / f'r1_reliability.{ext}', dpi=150, bbox_inches='tight')
print('wrote', OUT / 'r1_reliability.pdf')
