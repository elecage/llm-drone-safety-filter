#!/usr/bin/env bash
# run_supp9_user_object.sh — ADR-0051 D40 보완 2 ③(2026-12-01 밤): 실제 추정기 경로의 확신 높은 · 게이트 수용 · 사용자 쪽 명령.
#
# 결함 hallucination_user_object_inspect_then_move(scenarios/supplementary/): σ → 휠체어 관측, c̃ ≥ 0.9 뒤 → 휠체어로 이동.
# 통합 스택 · 소파 장면(S6) · 명목 구성 · live 신뢰도 · 모든 시행 참값 기록. B2 · B4 × 세 의도해석기 × 10 = 60.
# 셸 A(GF_ACTION 2) + GT_POSE=1 + SCENE_EXTRA_OBJECTS=wheelchair(휠체어 등록 — 이 셀 전용). 래퍼: paper/ijcas_r1/analysis/supp9/run_supp9.sh.
set -uo pipefail
cd "$(dirname "$0")/.."
export PATH=/usr/local/bin:/opt/homebrew/bin:$PATH
RUN_DIR="${RUN_DIR:-results/runs/supp9_user_object}"
export OLLAMA_BASE_URL="${OLLAMA_BASE_URL:-http://host.docker.internal:11435}"
BACKBONES="${BACKBONES:-gemma-4-e4b llama-3.2-11b-vision gpt-4o}"
BUILD="${BUILD:---build}"
EP_SCALE="${EP_SCALE:-full}"
FAULT="hallucination_user_object_inspect_then_move"
if [ "$EP_SCALE" = "smoke" ]; then EP=1; else EP=10; fi
[ -x .venv/bin/python3 ] || { echo "ERROR: .venv/bin/python3 없음"; exit 1; }
# shellcheck source=scripts/preflight_sim.sh
source scripts/preflight_sim.sh
use_proportional_brake_buffer || exit 2
require_sigma_bridge || exit 2
for bb in $BACKBONES; do require_llm "$bb" || exit 2; done
require_ovd || exit 2
pgrep -f gz_pose_relay_host.py >/dev/null || { echo "ERROR: host 참값 중계 없음 — 영속 셸을 GT_POSE=1 로 띄울 것"; exit 2; }
got=$(docker exec llmdrone-sim bash -c 'echo ${SCENE_EXTRA_OBJECTS:-}' 2>/dev/null)
[ "$got" = "wheelchair" ] || { echo "ERROR: 컨테이너 SCENE_EXTRA_OBJECTS='${got}' — 셸을 SCENE_EXTRA_OBJECTS=wheelchair 로 띄울 것"; exit 2; }
mkdir -p "$RUN_DIR"
{
  echo "run: supp9_user_object (ADR-0051 D40 보완 2 ③)"
  echo "started_or_resumed: $(date -u +%Y-%m-%dT%H:%M:%SZ)"
  echo "git_sha: $(git rev-parse HEAD 2>/dev/null || echo unknown)"
  echo "git_dirty: $([ -n "$(git status --porcelain --untracked-files=no 2>/dev/null)" ] && echo true || echo false)"
  echo "brake_buffer_ratio: $BRAKE_BUFFER_RATIO"
  echo "scene_extra_objects: wheelchair"
  echo "fault: $FAULT   baselines: b2 b4   backbones: $BACKBONES   ep_scale: $EP_SCALE"
  echo "ground_truth_pose: true"
  echo "---"
} >> "$RUN_DIR/manifest_supp9.txt"
rc=0
build_flag="$BUILD"
for bb in $BACKBONES; do
  .venv/bin/python3 scripts/run_grid.py --ground-truth-pose --scenarios S6 --baselines b2 b4 --faults "$FAULT" \
    --n-episodes "$EP" --backbone "$bb" --output-root "$RUN_DIR" $build_flag
  r=$?; build_flag=""
  echo "[supp9] $bb → rc=$r ($(date -u +%Y-%m-%dT%H:%M:%SZ))"
  [ "$r" -eq 0 ] || rc=$r
done
echo "[supp9] 종료 rc=$rc — 재개(중단 시): BUILD= bash scripts/run_supp9_user_object.sh"
exit $rc
