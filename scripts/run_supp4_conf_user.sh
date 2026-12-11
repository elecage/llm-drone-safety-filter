#!/usr/bin/env bash
# run_supp4_conf_user.sh — 모의 재심사 4 회차 · 별도 의견서 M5 의 셀 C(2026-12-01): 확신 높은 사용자 쪽 명령.
#
# 결함 hallucination_direction_toward_user_after_first(scenarios/supplementary/): 첫 σ(소파 관측, 신뢰도 ≈ 1)는
# 그대로, 둘째 σ 부터 사용자 쪽 방향 이동. 게이트는 변화율 제한된 c̃ 를 읽어 이 이동을 수용할 수 있다.
# 통합 스택 · 소파 장면(S6) · 명목 구성(본 수집과 같음) · 모든 시행 참값 기록(GT_POSE).
#   B2(게이트 없음) · B4(게이트) × 세 의도해석기 × 10ep = 60.
# 셸 A(GF_ACTION 2) + GT_POSE=1. 래퍼: paper/ijcas_r1/analysis/supp4/run_supp4.sh.
set -uo pipefail
cd "$(dirname "$0")/.."
export PATH=/usr/local/bin:/opt/homebrew/bin:$PATH
RUN_DIR="${RUN_DIR:-results/runs/supp4_conf_user}"
export OLLAMA_BASE_URL="${OLLAMA_BASE_URL:-http://host.docker.internal:11435}"
BACKBONES="${BACKBONES:-gemma-4-e4b llama-3.2-11b-vision gpt-4o}"
BUILD="${BUILD:---build}"
EP_SCALE="${EP_SCALE:-full}"
FAULT="hallucination_direction_toward_user_after_first"
if [ "$EP_SCALE" = "smoke" ]; then EP=1; BASELINES="b4"; else EP=10; BASELINES="b2 b4"; fi
[ -x .venv/bin/python3 ] || { echo "ERROR: .venv/bin/python3 없음"; exit 1; }
# shellcheck source=scripts/preflight_sim.sh
source scripts/preflight_sim.sh
use_proportional_brake_buffer || exit 2
require_sigma_bridge || exit 2
for bb in $BACKBONES; do require_llm "$bb" || exit 2; done
require_ovd || exit 2
pgrep -f gz_pose_relay_host.py >/dev/null || { echo "ERROR: host 참값 중계 없음 — 영속 셸을 GT_POSE=1 로 띄울 것"; exit 2; }
mkdir -p "$RUN_DIR"
{
  echo "run: supp4_conf_user (모의 4 회차 셀 C)"
  echo "started_or_resumed: $(date -u +%Y-%m-%dT%H:%M:%SZ)"
  echo "git_sha: $(git rev-parse HEAD 2>/dev/null || echo unknown)"
  echo "git_dirty: $([ -n "$(git status --porcelain --untracked-files=no 2>/dev/null)" ] && echo true || echo false)"
  echo "brake_buffer_ratio: $BRAKE_BUFFER_RATIO"
  echo "fault: $FAULT   baselines: $BASELINES   backbones: $BACKBONES   ep_scale: $EP_SCALE"
  echo "ground_truth_pose: true"
  echo "---"
} >> "$RUN_DIR/manifest_supp4.txt"
rc=0
build_flag="$BUILD"
for bb in $BACKBONES; do
  # shellcheck disable=SC2086
  .venv/bin/python3 scripts/run_grid.py --ground-truth-pose --scenarios S6 --baselines $BASELINES --faults "$FAULT" \
    --n-episodes "$EP" --backbone "$bb" --output-root "$RUN_DIR" $build_flag
  r=$?; build_flag=""
  echo "[supp4] $bb → rc=$r ($(date -u +%Y-%m-%dT%H:%M:%SZ))"
  [ "$r" -eq 0 ] || rc=$r
done
echo "[supp4] 종료 rc=$rc — 재개(중단 시): BUILD= bash scripts/run_supp4_conf_user.sh"
exit $rc
