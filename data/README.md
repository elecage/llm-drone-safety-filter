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
| `paper/ijcas_r1/analysis/supp3/` | Cell at the measured buffer (beta = 0.35, r_max = 1.5 m) with the ground-truth pose: per-trial CSVs and tables |
| `paper/ijcas_r1/analysis/supp5/` | Ground-truth repetition of the integrated stack (data in `truthband/gt_compare.csv`) |
| `paper/ijcas_r1/analysis/supp11/` | Second B4 collection with the revised verification gate: `per_trial.csv`, `latency.csv`, gate-decision tables, replay of B3 through the revised gate |
| `paper/ijcas_r1/analysis/supp12/`, `supp13/` | Cells at the measured buffer (reduced integrated stack, fault channels, confident move, Tier 0 altitude limit, ceiling, fixed margins, relative-direction commands, time-varying confidence): cell-level analyses |
| `paper/ijcas_r1/analysis/truthband/` | Ground-truth trial tables of every cell with the recorded ground-truth pose (`cell*.csv`) and the tables of the conditions of the sampled-implementation corollary (`hyp_table.md`, `budget_groups.md`, `obstruct_table.md`) |
| `paper/ijcas_r1/analysis/body_clearance/` | Clearance between the drone and the user and wheelchair meshes |
| `paper/ijcas_r1/analysis/pass11/`, `tier0/`, `loop_timing/` | Per-instant checks of the corollary conditions, Tier 0 interventions, and command intervals |
| `paper/ijcas_r1/analysis/confidence_components/`, `signal_replay/`, `action_arg_consistency/`, `pass12/` | Analyses of the recorded confidence signals, including the two-level rule replay |
| `paper/ijcas_r1/analysis/gate_revised_replay/`, `gate_fallback/`, `t14/` | Replays of recorded action calls through the gate decision functions |
| `paper/ijcas_r1/analysis/entropy_sim/`, `param_selection/`, `expF/`, `tradeoff/` | Computational model of the filter with the identified vehicle response, parameter checks, and the safety–utility comparison |
| `paper/ijcas_r1/analysis/theory_check/` | Numerical check of the robust minimum-margin corollary |
| `paper/figures/scripts/` | Extraction scripts that build the trial-level CSVs from the recorded runs |
| `data/submission/` | Aggregated data of the submitted manuscript (tag `v1.0-ijcas-submission`) |

Some deposited data belong to cells that the revised manuscript does not
report: `d31/` (intermediate fixed margins and braking-buffer ratios at the
nominal buffer), `d32/` (gate with confirmation questions exempt), and the
two-chair scene in the main-collection `per_trial.csv`. The scripts that compute
the reported numbers leave them out (for the confidence calibration, for
example, `CALIB_EXCLUDE=adr0051_s7_t16 python3 calib_report.py`).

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
