source /opt/ros/humble/setup.bash; source /workspace/install/setup.bash
export PYTHONPATH=/workspace/eval/metrics:/workspace/eval/runner:/workspace/eval/baselines:/workspace/eval/faults:/workspace/sim/scenario_params:/workspace/safety/tier2_gate:$PYTHONPATH
O=/out
R="results/runs/ijcas_r1_fullrun12 results/runs/adr0051_user_disturbance_t16 results/runs/adr0051_radius_maps_t16 results/runs/adr0051_contention_t16 results/runs/adr0051_c_oscillate_t16"
date -u
nice -n 19 python3 paper/figures/scripts/extract_per_trial.py --runs $R --backbones gemma-4-e4b llama-3.2-11b-vision --out-dir $O > $O/extract_per_trial_log.txt 2>&1; echo "ept rc=$?"
date -u
nice -n 19 python3 paper/figures/scripts/extract_t14.py --runs $R --backbones gemma-4-e4b llama-3.2-11b-vision --out-dir $O > $O/extract_t14_log.txt 2>&1; echo "t14 rc=$?"
date -u
for r in adr0051_user_disturbance_t16 adr0051_radius_maps_t16 adr0051_contention_t16 adr0051_c_oscillate_t16; do
  nice -n 19 python3 paper/ijcas_r1/analysis/fullrun/t15/q1/early_z.py results/runs/$r > $O/early_z_$r.csv 2>$O/early_z_$r.err; echo "early_z $r rc=$?"
  cp results/runs/$r/_shell_age.csv $O/shell_age_$r.csv
done
date -u
