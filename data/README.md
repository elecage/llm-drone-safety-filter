# Trial-level data and analysis

The data and scripts of the revised manuscript keep the paths they have in the
private research repository, so that the scripts run unchanged:

| Path | Contents |
|---|---|
| `paper/ijcas_r1/analysis/fullrun/final_t16/` | Main data collection: `per_trial.csv` (per-trial metrics), `t14_trials.csv` (intention-level outcomes, declared-boundary and tracking-error measures), `latency.csv` (per-call inference latency), `calib_trials.csv` (confidence calibration), `enforced_pen.csv`, `det_trials_t16.csv`, interface-fuzzing and gate-replay results, and the scripts that compute the reported numbers (`*.py` with their outputs `*.txt`) |
| `paper/ijcas_r1/analysis/fullrun/t16/` | Per-stage checks run during the main collection (scripts and outputs) |
| `paper/ijcas_r1/analysis/d31/` | Supplementary cells: intermediate fixed margins and braking-buffer ratios (`final/per_trial.csv`, `final/t14_trials.csv`, `final/d31_report.txt`) |
| `paper/ijcas_r1/analysis/d32/` | Supplementary cell: revised verification gate with confirmation questions exempt from the confidence floor |
| `paper/ijcas_r1/analysis/supp2/` | Supplementary cells with the ground-truth drone pose (`results/truth_trials.csv`), the classification of the main collection by the estimator-origin altitude (`results/refalt_t16.csv`), and the low false-candidate rates (`results/falselow/`) |
| `paper/ijcas_r1/analysis/nonflight_b16235a_*` | Non-flight tests of the main-collection code: gate decision and node round-trip latency, CBF-QP solve time, interface fuzzing, gate specification replay |
| `paper/ijcas_r1/analysis/theory_check/` | Numerical check of the robust minimum-margin corollary |
| `paper/figures/scripts/` | Extraction scripts that build the trial-level CSVs from the recorded runs |
| `data/submission/` | Aggregated data of the submitted manuscript (tag `v1.0-ijcas-submission`) |

All distance metrics in `per_trial.csv` (closest approach, minimum-margin
violation) are computed from the vehicle position estimate that the safety
filter receives. The supplementary ground-truth cell compares this estimate with
the simulator's ground-truth pose.

Each CSV begins with a `# provenance:` header that records the run(s) and the
extraction script. Comments and text outputs of the analysis scripts are partly
in Korean.

The raw simulation logs (ROS bags) are not deposited because of their size.
Running the code again repeats the experimental conditions, but the intent
interpreters sample their outputs without a fixed seed, so individual trials do
not repeat exactly.
