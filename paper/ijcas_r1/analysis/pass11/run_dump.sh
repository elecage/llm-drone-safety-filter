#!/usr/bin/env bash
# Pass 11: per-instant dump for the measured-buffer group. Usage: run_dump.sh [cell ...] (default = all). Same container setup as truthband/run_truthband.sh.
set -uo pipefail
cd "$(dirname "$0")/../../../.."
declare -a CELLS=(
  "cellH:results/runs_local/supp10/supp10_h"
  "cellK_gemma:results/runs_local/supp12/supp12_k_gemma-4-e4b"
  "cellK_llama:results/runs_local/supp12/supp12_k_llama-3.2-11b-vision"
  "cellK_gpt:results/runs_local/supp12/supp12_k_gpt-4o"
  "cellJ_gemma:results/runs_local/supp12/supp12_j_gemma-4-e4b"
  "cellJ_llama:results/runs_local/supp12/supp12_j_llama-3.2-11b-vision"
  "cellJ_gpt:results/runs_local/supp12/supp12_j_gpt-4o"
  "cellM:results/runs_local/supp12/supp12_m"
  "conf_user_b035:results/runs_local/supp4/supp4_conf_user_b035_c1"
  "cellL:results/runs_local/supp12/supp12_l"
  "cellN_gemma:results/runs_local/supp12/supp12_n_gemma-4-e4b"
  "cellN_llama:results/runs_local/supp12/supp12_n_llama-3.2-11b-vision"
  "cellN_gpt:results/runs_local/supp12/supp12_n_gpt-4o"
  "cellO_gemma:results/runs_local/supp12/supp12_o_gemma-4-e4b"
  "cellO_llama:results/runs_local/supp12/supp12_o_llama-3.2-11b-vision"
  "cellO_gpt:results/runs_local/supp12/supp12_o_gpt-4o"
  "cellP:results/runs_local/supp12/supp12_p"
  "cellA_F:results/runs_local/supp3/supp3_f"
  "cellA_U:results/runs_local/supp3/supp3_u"
)
for c in "${CELLS[@]}"; do
  name=${c%%:*}; run=${c#*:}
  if [ $# -gt 0 ] && [[ ! " $* " == *" $name "* ]]; then continue; fi
  echo "== $name $(date '+%T')"
  docker run --rm -v "$PWD":/workspace -w /workspace llmdrone-sim:latest bash -lc "source /opt/ros/humble/setup.bash; source /workspace/install/setup.bash; \
    export PYTHONPATH=/workspace/eval/metrics:/workspace/eval/runner:/workspace/eval/baselines:/workspace/eval/faults:/workspace/eval/calibration:/workspace/sim/scenario_params:/workspace/safety/tier2_gate:\$PYTHONPATH; \
    python3 paper/ijcas_r1/analysis/pass11/instant_dump.py --cell $name --runs $run" 2>&1 | grep -v "INFO\]" | tail -3
done
echo DONE
