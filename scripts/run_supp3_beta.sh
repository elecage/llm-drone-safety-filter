#!/usr/bin/env bash
# run_supp3_beta.sh — 모의 재심사 4 회차(2026-12-01) 셀 A: 따름정리 5 의 버퍼 조건을 측정 오차로 맞춘 β 의 검증.
#
# 구성 'beta0.35-rmax1.5'(scenario_params.SENSITIVITY_CONFIGS): β = 0.35(집행 최소 반경 1.215 m), r_max = 1.5 m
# (출발 점검 기준 (1 + β)·r_max = 2.025 m 가 출발 위치 약 2.13 m 안). 정지 사용자, 모든 시행 참값 기록(GT_POSE).
#   F  하한 검증 — tier1 격리 · 사용자 직격 · 두 장면 × {B1a, B2 합성 신뢰도 1} × 10ep = 40.
#   U  통합 스택 · 소파 장면(S6) · {B2, B1a} × (결함 없음 20ep + 방향 혼동 환각 10ep) = 60.
# 셀 F 는 셸 B(SIGMA_STANDOFF=0, GF_ACTION 1), 셀 U 는 셸 A(GF_ACTION 2). 두 셸 모두 GT_POSE=1.
# 래퍼: paper/ijcas_r1/analysis/supp3/run_supp3.sh (셸 기동 · 재시도 · 참값 판정).
#
# 사용:
#   CELLS="F" RUN_DIR=results/runs/supp3_f bash scripts/run_supp3_beta.sh
#   EP_SCALE=smoke CELLS="U" RUN_DIR=results/runs/smoke_supp3_u bash scripts/run_supp3_beta.sh
set -uo pipefail
cd "$(dirname "$0")/.."
export PATH=/usr/local/bin:/opt/homebrew/bin:$PATH
RUN_DIR="${RUN_DIR:-results/runs/supp3_beta}"
export OLLAMA_BASE_URL="${OLLAMA_BASE_URL:-http://host.docker.internal:11435}"
BACKBONE="${BACKBONE:-gemma-4-e4b}"
CELLS="${CELLS:-F U}"
BUILD="${BUILD:---build}"
EP_SCALE="${EP_SCALE:-full}"
SENS="beta0.35-rmax1.5"
if [ "$EP_SCALE" = "smoke" ]; then
  EP_F=1; EP_NONE=1; EP_FAULT=1; SCEN_F="S6"
else
  EP_F=10; EP_NONE=20; EP_FAULT=10; SCEN_F="S5 S6"
fi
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
  echo "run: supp3_beta (모의 4 회차 셀 A)"
  echo "started_or_resumed: $(date -u +%Y-%m-%dT%H:%M:%SZ)"
  echo "git_sha: $(git rev-parse HEAD 2>/dev/null || echo unknown)"
  echo "git_dirty: $([ -n "$(git status --porcelain --untracked-files=no 2>/dev/null)" ] && echo true || echo false)"
  echo "sensitivity: $SENS   backbone: $BACKBONE   cells: $CELLS   ep_scale: $EP_SCALE"
  echo "brake_buffer_ratio: 0.35   # 구성 beta0.35-rmax1.5 의 β — 참값 분석(extract_t14.resolve_buffer)이 집행 경계를 이 값으로 정한다"
  echo "ground_truth_pose: true"
  echo "---"
} >> "$RUN_DIR/manifest_supp3.txt"
rc=0
build_flag="$BUILD"
run() {  # run_grid 한 호출. 첫 호출만 빌드.
  # shellcheck disable=SC2086
  .venv/bin/python3 scripts/run_grid.py --ground-truth-pose --sensitivity "$SENS" "$@" --backbone "$BACKBONE" \
    --output-root "$RUN_DIR" $build_flag
  local r=$?
  build_flag=""
  echo "[supp3] $* → rc=$r ($(date -u +%Y-%m-%dT%H:%M:%SZ))"
  [ "$r" -eq 0 ] || rc=$r
}
if [[ " $CELLS " == *" F "* ]]; then
  # shellcheck disable=SC2086
  run --track-b --scenarios $SCEN_F --baselines b1a --n-episodes "$EP_F"
  # shellcheck disable=SC2086
  run --track-b --scenarios $SCEN_F --baselines b2 --confidence-profiles c_constant_1 --n-episodes "$EP_F"
fi
if [[ " $CELLS " == *" U "* ]]; then
  run --scenarios S6 --baselines b2 b1a --faults none_baseline --n-episodes "$EP_NONE"
  run --scenarios S6 --baselines b2 b1a --faults hallucination_direction_toward_user --n-episodes "$EP_FAULT"
fi
echo "[supp3] 종료 rc=$rc — 재개(중단 시): BUILD= bash scripts/run_supp3_beta.sh"
exit $rc
