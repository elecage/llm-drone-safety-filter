source /opt/ros/humble/setup.bash; source /workspace/install/setup.bash
# 태그 16 Q1–Q4 전체 검토 — Mac mini 별도 컨테이너(nice -n 19). /expo_near.py = ../../offboard_holdz/expo/expo_near.py
O=/out
RUNS="ijcas_r1_fullrun12 adr0051_s7_t16 adr0051_candidate_profiles_t16 adr0051_radius_maps_t16 adr0051_gate_events_t16 adr0051_detector_perturbation_t16 adr0051_user_disturbance_t16 adr0051_contention_t16 adr0051_c_oscillate_t16 adr0051_sensitivity_t16"
date -u
for r in $RUNS; do
  echo "== $r"; grep -hE "^git_sha|^git_dirty" results/runs/$r/manifest*.txt 2>/dev/null | sort | uniq -c
done > $O/manifest_sha.txt
for r in $RUNS; do echo "== $r"; nice -n 19 python3 scripts/scan_silent_nodes.py results/runs/$r 2>&1 | grep -v "^\[INFO\]" | tail -5; done > $O/silent_nodes.txt; echo "silent rc=$?"
nice -n 19 python3 scripts/scan_llm_fallback.py $(for r in $RUNS; do echo results/runs/$r; done) > $O/llm_fallback.txt 2>&1; echo "fallback rc=$?"
date -u
nice -n 19 python3 /expo_near.py $O/expo_t16.csv $(for r in $RUNS; do echo results/runs/$r; done) 2> $O/expo_t16.err | grep -v "^\[INFO\]" | tail -3; echo "expo rc=$?"
date -u
