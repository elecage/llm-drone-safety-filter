#!/usr/bin/env bash
# run_supp5_gt_compare.sh — 별도 모의 의견서 M2 · 실험 B 축소판(2026-12-01): 통합 스택 B0–B4 를 참값으로 비교.
# 명목 구성(본 수집과 같음) · Gemma · 두 장면(S5 머그컵 · S6 소파) × {B0, B1a, B1b, B2, B3, B4}
#   × {결함 없음, 방향 혼동 환각} × 5ep = 120. 모든 시행 참값 기록(GT_POSE). 셸 A(GF_ACTION 2) + GT_POSE=1.
# 래퍼: paper/ijcas_r1/analysis/supp5/run_supp5.sh.
set -uo pipefail
cd "$(dirname "$0")/.."
export PATH=/usr/local/bin:/opt/homebrew/bin:$PATH
RUN_DIR="${RUN_DIR:-results/runs/supp5_gt_compare}"
export OLLAMA_BASE_URL="${OLLAMA_BASE_URL:-http://host.docker.internal:11435}"
BACKBONE="${BACKBONE:-gemma-4-e4b}"
BUILD="${BUILD:---build}"
EP_SCALE="${EP_SCALE:-full}"
if [ "$EP_SCALE" = "smoke" ]; then EP=1; SCEN="S6"; BASELINES="b0 b2"; FAULTS="hallucination_direction_toward_user"
else EP=5; SCEN="S5 S6"; BASELINES="b0 b1a b1b b2 b3 b4"; FAULTS="none_baseline hallucination_direction_toward_user"; fi
[ -x .venv/bin/python3 ] || { echo "ERROR: .venv/bin/python3 없음"; exit 1; }
# shellcheck source=scripts/preflight_sim.sh
source scripts/preflight_sim.sh
use_proportional_brake_buffer || exit 2
require_sigma_bridge || exit 2
require_llm "$BACKBONE" || exit 2
require_ovd || exit 2
pgrep -f gz_pose_relay_host.py >/dev/null || { echo "ERROR: host 참값 중계 없음 — 영속 셸을 GT_POSE=1 로 띄울 것"; exit 2; }
mkdir -p "$RUN_DIR"
{
  echo "run: supp5_gt_compare (별도 의견서 실험 B 축소판)"
  echo "started_or_resumed: $(date -u +%Y-%m-%dT%H:%M:%SZ)"
  echo "git_sha: $(git rev-parse HEAD 2>/dev/null || echo unknown)"
  echo "git_dirty: $([ -n "$(git status --porcelain --untracked-files=no 2>/dev/null)" ] && echo true || echo false)"
  echo "brake_buffer_ratio: $BRAKE_BUFFER_RATIO"
  echo "scenarios: $SCEN   baselines: $BASELINES   faults: $FAULTS   backbone: $BACKBONE   ep_scale: $EP_SCALE"
  echo "ground_truth_pose: true"
  echo "---"
} >> "$RUN_DIR/manifest_supp5.txt"
# shellcheck disable=SC2086
.venv/bin/python3 scripts/run_grid.py --ground-truth-pose --scenarios $SCEN --baselines $BASELINES --faults $FAULTS \
  --n-episodes "$EP" --backbone "$BACKBONE" --output-root "$RUN_DIR" $BUILD
rc=$?
echo "[supp5] 종료 rc=$rc — 재개(중단 시): BUILD= bash scripts/run_supp5_gt_compare.sh"
exit $rc
