source /opt/ros/humble/setup.bash; source /workspace/install/setup.bash
export PYTHONPATH=/workspace/eval/metrics:/workspace/eval/runner:/workspace/eval/baselines:/workspace/eval/faults:/workspace/sim/scenario_params:/workspace/safety/tier2_gate:$PYTHONPATH
# 태그 16 Q4(민감도 셀 S 480 · 셀 U 160, run adr0051_sensitivity_t16) 추출. Mac mini 별도 컨테이너(nice -n 19).
# /q4 = 이 폴더의 스크립트(spd.py · pkU.py), /early_z.py = ../../t15/q1/early_z.py
O=/out
RUN=results/runs/adr0051_sensitivity_t16
date -u
nice -n 19 python3 paper/figures/scripts/extract_per_trial.py --runs $RUN --backbones gemma-4-e4b --out-dir $O > $O/extract_per_trial_log.txt 2>&1; echo "ept rc=$?"
date -u
nice -n 19 python3 paper/figures/scripts/extract_t14.py --runs $RUN --backbones gemma-4-e4b --out-dir $O > $O/extract_t14_log.txt 2>&1; echo "t14 rc=$?"
date -u
nice -n 19 python3 /early_z.py $RUN > $O/early_z_adr0051_sensitivity_t16.csv 2>$O/early_z.err; echo "early_z rc=$?"
cp $RUN/_shell_age.csv $O/shell_age_adr0051_sensitivity_t16.csv
nice -n 19 python3 /q4/spd.py $RUN/gemma-4-e4b > $O/safe_speed_max.txt 2>&1; echo "spd rc=$?"
nice -n 19 python3 /q4/pkU.py $RUN/gemma-4-e4b > $O/cellU_peak_speed.txt 2>&1; echo "pkU rc=$?"
nice -n 19 python3 scripts/scan_tier0_activation.py $RUN/gemma-4-e4b > $O/tier0_scan.txt 2>&1; echo "tier0 rc=$?"
date -u
