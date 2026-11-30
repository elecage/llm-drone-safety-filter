source /opt/ros/humble/setup.bash; source /workspace/install/setup.bash
# 태그 16 Q5·Q6(gpt-4o) 단계 점검 추출 — Mac mini 별도 컨테이너(nice -n 19). 수집이 끝난 뒤라 CPU 3.
# /early_z.py = ../../t15/q1/early_z.py · /expo_near.py = ../../offboard_holdz/expo/expo_near.py
# 두 스크립트는 <run>/*/*/ 를 훑으므로 gpt-4o 만 보도록 /tmp/v/<run>/gpt-4o 기호 링크를 거친다.
export PYTHONPATH=/workspace/eval/metrics:/workspace/eval/runner:/workspace/eval/baselines:/workspace/eval/faults:/workspace/sim/scenario_params:/workspace/safety/tier2_gate:$PYTHONPATH
O=/out
R="results/runs/ijcas_r1_fullrun12 results/runs/adr0051_s7_t16"
date -u
for r in ijcas_r1_fullrun12 adr0051_s7_t16; do
  mkdir -p /tmp/v/$r; ln -sfn /workspace/results/runs/$r/gpt-4o /tmp/v/$r/gpt-4o
  echo "== $r"; grep -hE "^git_sha|^git_dirty" results/runs/$r/manifest*.txt 2>/dev/null | sort | uniq -c
done > $O/manifest_sha.txt
nice -n 19 python3 paper/figures/scripts/extract_per_trial.py --runs $R --backbones gpt-4o --out-dir $O > $O/extract_per_trial_log.txt 2>&1; echo "ept rc=$?"
date -u
nice -n 19 python3 paper/figures/scripts/extract_t14.py --runs $R --backbones gpt-4o --out-dir $O > $O/extract_t14_log.txt 2>&1; echo "t14 rc=$?"
date -u
for r in ijcas_r1_fullrun12 adr0051_s7_t16; do
  nice -n 19 python3 /early_z.py /tmp/v/$r > $O/early_z_$r.csv 2>$O/early_z_$r.err; echo "early_z $r rc=$?"
  { head -1 results/runs/$r/_shell_age.csv; grep '^gpt-4o,' results/runs/$r/_shell_age.csv; } > $O/shell_age_$r.csv
done
date -u
for r in ijcas_r1_fullrun12 adr0051_s7_t16; do echo "== $r"; nice -n 19 python3 scripts/scan_silent_nodes.py /tmp/v/$r 2>&1 | grep -v "^\[INFO\]" | tail -5; done > $O/silent_nodes.txt; echo "silent rc=$?"
nice -n 19 python3 scripts/scan_llm_fallback.py /tmp/v/ijcas_r1_fullrun12 /tmp/v/adr0051_s7_t16 > $O/llm_fallback.txt 2>&1; echo "fallback rc=$?"
for r in ijcas_r1_fullrun12 adr0051_s7_t16; do echo "== $r"; nice -n 19 python3 scripts/scan_tier0_activation.py results/runs/$r/gpt-4o --cells 2>&1 | grep -v "INFO"; done > $O/tier0_scan.txt; echo "tier0 rc=$?"
date -u
nice -n 19 python3 /expo_near.py $O/expo_gpt4o.csv /tmp/v/ijcas_r1_fullrun12 /tmp/v/adr0051_s7_t16 2> $O/expo_gpt4o.err | grep -v "^\[INFO\]" | tail -3; echo "expo rc=$?"
date -u
