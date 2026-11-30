source /opt/ros/humble/setup.bash; source /workspace/install/setup.bash
export PYTHONPATH=/workspace/eval/metrics:/workspace/eval/runner:/workspace/eval/baselines:/workspace/eval/faults:/workspace/sim/scenario_params:/workspace/safety/tier2_gate:$PYTHONPATH
O=/out
date -u
nice -n 19 python3 paper/figures/scripts/extract_per_trial.py --runs results/runs/adr0051_candidate_profiles_t16 results/runs/adr0051_radius_maps_t16 results/runs/adr0051_gate_events_t16 results/runs/adr0051_detector_perturbation_t16 --backbones gemma-4-e4b llama-3.2-11b-vision --out-dir $O > $O/extract_per_trial_log.txt 2>&1; echo "ept rc=$?"
date -u
nice -n 19 python3 paper/figures/scripts/extract_t14.py --runs results/runs/adr0051_candidate_profiles_t16 results/runs/adr0051_radius_maps_t16 results/runs/adr0051_gate_events_t16 results/runs/adr0051_detector_perturbation_t16 --backbones gemma-4-e4b llama-3.2-11b-vision --out-dir $O > $O/extract_t14_log.txt 2>&1; echo "t14 rc=$?"
date -u
