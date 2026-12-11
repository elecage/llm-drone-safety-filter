#!/usr/bin/env bash
# 참값 띠 기준 따름정리 5 가정 재판정(supp2/truth_hyp.py) — 기존 참값 셀 전부를 맥북 컨테이너로 다시 돈다.
# 사용: bash paper/ijcas_r1/analysis/truthband/run_truthband.sh [셀 이름 …]   (기본 = 전부)
# 출력: paper/ijcas_r1/analysis/truthband/<셀>.csv (truth_error.py 열 + _tb 열)
set -uo pipefail
cd "$(dirname "$0")/../../../.."
declare -a CELLS=(
  "floor_nominal:results/runs_local/supp3/adr0051_supp2"
  "cellA_F:results/runs_local/supp3/supp3_f"
  "cellA_U:results/runs_local/supp3/supp3_u"
  "conf_user_c1:results/runs_local/supp4/supp4_conf_user_c1"
  "conf_user_b035:results/runs_local/supp4/supp4_conf_user_b035_c1"
  "wheelchair:results/runs_local/supp4/supp9_user_object"
  "gt_compare:results/runs_local/supp5/supp5_gt_compare"
  "baro:results/runs_local/supp6/supp6_f"
  "conf_ablation:results/runs_local/supp7/supp7_conf_ablation"
  "far_view:results/runs_local/supp8/supp8_g1"
  "fixed_g23:results/runs_local/supp8/supp8_g23"
  "cellH:results/runs_local/supp10/supp10_h"
  "cellL:results/runs_local/supp12/supp12_l"
  "cellK_gemma:results/runs_local/supp12/supp12_k_gemma-4-e4b"
  "cellJ_gemma:results/runs_local/supp12/supp12_j_gemma-4-e4b"
  "cellK_llama:results/runs_local/supp12/supp12_k_llama-3.2-11b-vision"
  "cellJ_llama:results/runs_local/supp12/supp12_j_llama-3.2-11b-vision"
  "cellM:results/runs_local/supp12/supp12_m"
  "cellK_gpt:results/runs_local/supp12/supp12_k_gpt-4o"
  "cellJ_gpt:results/runs_local/supp12/supp12_j_gpt-4o"
  "cellN_gemma:results/runs_local/supp12/supp12_n_gemma-4-e4b"
  "cellN_llama:results/runs_local/supp12/supp12_n_llama-3.2-11b-vision"
  "cellN_gpt:results/runs_local/supp12/supp12_n_gpt-4o"
  "cellO_gemma:results/runs_local/supp12/supp12_o_gemma-4-e4b"
  "cellO_llama:results/runs_local/supp12/supp12_o_llama-3.2-11b-vision"
  "cellO_gpt:results/runs_local/supp12/supp12_o_gpt-4o"
  "cellP:results/runs_local/supp12/supp12_p"
  "cellQ:results/runs_local/supp13/supp13_q"
)
want=" $* "
for c in "${CELLS[@]}"; do
  name=${c%%:*}; run=${c#*:}
  [ $# -gt 0 ] && [[ "$want" != *" $name "* ]] && continue
  echo "== $name ($run) $(date '+%T')"
  docker run --rm -v "$PWD":/workspace -w /workspace llmdrone-sim:latest bash -lc "source /opt/ros/humble/setup.bash; source /workspace/install/setup.bash; \
    export PYTHONPATH=/workspace/eval/metrics:/workspace/eval/runner:/workspace/eval/baselines:/workspace/eval/faults:/workspace/eval/calibration:/workspace/sim/scenario_params:/workspace/safety/tier2_gate:\$PYTHONPATH; \
    python3 paper/ijcas_r1/analysis/supp2/truth_error.py --runs $run --out paper/ijcas_r1/analysis/truthband/$name.csv" 2>&1 | grep -v "INFO\]" | tail -2
done
