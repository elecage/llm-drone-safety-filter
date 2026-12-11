#!/usr/bin/env bash
# run_supp10_beta_heldout.sh — ADR-0051 D44 셀 H: β 0.35 의 보류 장면 검증(모의 재심사 5 회차 D2, 연구자 2026-12-03 "D2는(나)").
#
# 셀 A(run_supp3_beta.sh)와 같은 구성 'beta0.35-rmax1.5'(β 0.35 · r_max 1.5 m) · 참값 기록 · Gemma · 통합 스택.
# β 를 고른 자료(D35 하한 검증)와 셀 A(하한 검증 · 소파 통합 스택)에 없던 장면만 쓴다.
#   H1  머그컵 장면(S5) · {B2, B1a} × (결함 없음 10ep + 방향 혼동 환각 10ep) = 40
#   H2  두 의자 장면(S7) · {B2, B1a} × (결함 없음 10ep + 방향 혼동 환각 10ep) = 40
# 셸 A(GF_ACTION 2) · GT_POSE=1. 래퍼: paper/ijcas_r1/analysis/supp10/run_supp10.sh.
#
# 사용:
#   CELLS="H1 H2" RUN_DIR=results/runs/supp10_h bash scripts/run_supp10_beta_heldout.sh
#   EP_SCALE=smoke RUN_DIR=results/runs/smoke_supp10 bash scripts/run_supp10_beta_heldout.sh
set -uo pipefail
cd "$(dirname "$0")/.."
export PATH=/usr/local/bin:/opt/homebrew/bin:$PATH
RUN_DIR="${RUN_DIR:-results/runs/supp10_h}"
export OLLAMA_BASE_URL="${OLLAMA_BASE_URL:-http://host.docker.internal:11435}"
BACKBONE="${BACKBONE:-gemma-4-e4b}"
CELLS="${CELLS:-H1 H2}"
BUILD="${BUILD:---build}"
EP_SCALE="${EP_SCALE:-full}"
SENS="beta0.35-rmax1.5"
if [ "$EP_SCALE" = "smoke" ]; then EP=1; else EP=10; fi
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
  echo "run: supp10_beta_heldout (ADR-0051 D44 셀 H)"
  echo "started_or_resumed: $(date -u +%Y-%m-%dT%H:%M:%SZ)"
  echo "git_sha: $(git rev-parse HEAD 2>/dev/null || echo unknown)"
  echo "git_dirty: $([ -n "$(git status --porcelain --untracked-files=no 2>/dev/null)" ] && echo true || echo false)"
  echo "sensitivity: $SENS   backbone: $BACKBONE   cells: $CELLS   ep_scale: $EP_SCALE"
  echo "brake_buffer_ratio: 0.35   # 구성 beta0.35-rmax1.5 의 β — 참값 분석(extract_t14.resolve_buffer)이 집행 경계를 이 값으로 정한다"
  echo "ground_truth_pose: true"
  echo "---"
} >> "$RUN_DIR/manifest_supp10.txt"
rc=0
build_flag="$BUILD"
run() {  # run_grid 한 호출. 첫 호출만 빌드.
  # shellcheck disable=SC2086
  .venv/bin/python3 scripts/run_grid.py --ground-truth-pose --sensitivity "$SENS" "$@" --backbone "$BACKBONE" \
    --output-root "$RUN_DIR" $build_flag
  local r=$?
  build_flag=""
  echo "[supp10] $* → rc=$r ($(date -u +%Y-%m-%dT%H:%M:%SZ))"
  [ "$r" -eq 0 ] || rc=$r
}
for cell in $CELLS; do
  case $cell in H1) S=S5 ;; H2) S=S7 ;; *) echo "ERROR: 알 수 없는 셀 $cell"; exit 2 ;; esac
  run --scenarios $S --baselines b2 b1a --faults none_baseline --n-episodes "$EP"
  run --scenarios $S --baselines b2 b1a --faults hallucination_direction_toward_user --n-episodes "$EP"
done
echo "[supp10] 종료 rc=$rc — 재개(중단 시): BUILD= bash scripts/run_supp10_beta_heldout.sh"
exit $rc
