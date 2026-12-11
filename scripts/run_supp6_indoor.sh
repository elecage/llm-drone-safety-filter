#!/usr/bin/env bash
# run_supp6_indoor.sh — 셀 D(ADR-0051 D41, 2026-12-01): 실내 고도 구성(하향 거리 센서를 EKF 고도 기준, GNSS 고도 융합 끔)에서
# 위치 추정 오차와 따름정리 5 조건을 다시 잰다. CBF 구성은 명목(β = 1/6, r_min 0.9, r_max 1.8) 그대로.
#   F  하한 검증 — tier1 격리 · 사용자 직격 · 두 장면 × {B1a, B2 합성 신뢰도 1} × 10ep = 40 (셀 A F 갈래 · 이전 참값 셀과 같은 경로).
# 셸 B(SIGMA_STANDOFF=0, GF_ACTION 1) + GT_POSE=1 + INDOOR_HEIGHT=1. 통합 스택은 넣지 않는다 — 머그컵 관측 경로가 식탁 위를
# 지나 거리 센서 고도가 가구 높이만큼 튄다(실내 고도 구성의 알려진 한계, 원고에 밝힌다).
# 래퍼: paper/ijcas_r1/analysis/supp6/run_supp6.sh (셸 기동 · 재시도 · 참값 판정 · 기본 구성 복원).
#
# 사용:
#   CELLS="F" RUN_DIR=results/runs/supp6_f bash scripts/run_supp6_indoor.sh
#   EP_SCALE=smoke CELLS="F" RUN_DIR=results/runs/smoke_supp6_f bash scripts/run_supp6_indoor.sh
set -uo pipefail
cd "$(dirname "$0")/.."
export PATH=/usr/local/bin:/opt/homebrew/bin:$PATH
RUN_DIR="${RUN_DIR:-results/runs/supp6_indoor}"
export OLLAMA_BASE_URL="${OLLAMA_BASE_URL:-http://host.docker.internal:11435}"
BACKBONE="${BACKBONE:-gemma-4-e4b}"
CELLS="${CELLS:-F}"
BUILD="${BUILD:---build}"
EP_SCALE="${EP_SCALE:-full}"
if [ "$EP_SCALE" = "smoke" ]; then
  EP_F=1; SCEN_F="S6"
else
  EP_F=10; SCEN_F="S5 S6"
fi
[ -x .venv/bin/python3 ] || { echo "ERROR: .venv/bin/python3 없음"; exit 1; }
# shellcheck source=scripts/preflight_sim.sh
source scripts/preflight_sim.sh
use_proportional_brake_buffer || exit 2
require_sigma_bridge || exit 2
require_llm "$BACKBONE" || exit 2
require_ovd || exit 2
pgrep -f gz_pose_relay_host.py >/dev/null || { echo "ERROR: host 참값 중계 없음 — 영속 셸을 GT_POSE=1 로 띄울 것"; exit 2; }
hv=$(scripts/sitl_get_param.sh EKF2_HGT_REF 2>/dev/null)
[ "$hv" = "0" ] || { echo "ERROR: EKF2_HGT_REF=${hv:-읽기 실패} — 실내 고도 구성(0, 기압계) 아님. 셸을 INDOOR_HEIGHT=1 로 띄울 것"; exit 2; }
mkdir -p "$RUN_DIR"
{
  echo "run: supp6_indoor (셀 D 실내 고도 구성, ADR-0051 D41)"
  echo "started_or_resumed: $(date -u +%Y-%m-%dT%H:%M:%SZ)"
  echo "git_sha: $(git rev-parse HEAD 2>/dev/null || echo unknown)"
  echo "git_dirty: $([ -n "$(git status --porcelain --untracked-files=no 2>/dev/null)" ] && echo true || echo false)"
  echo "sensitivity: nominal   backbone: $BACKBONE   cells: $CELLS   ep_scale: $EP_SCALE"
  echo "brake_buffer_ratio: 0.16666666666666666   # 명목 β — 참값 분석(extract_t14.resolve_buffer)이 집행 경계를 이 값으로 정한다"
  echo "indoor_height: 1   # EKF2_HGT_REF 0(기압계) · EKF2_RNG_CTRL 0 · SIM_GZ_EN_LIDAR 0 · EKF2_GPS_CTRL 5(GNSS 고도 끔) (sitl_set_params.sh INDOOR_HEIGHT=1, D41 보완 2)"
  echo "ground_truth_pose: true"
  echo "---"
} >> "$RUN_DIR/manifest_supp6.txt"
rc=0
build_flag="$BUILD"
run() {  # run_grid 한 호출. 첫 호출만 빌드.
  # shellcheck disable=SC2086
  .venv/bin/python3 scripts/run_grid.py --ground-truth-pose "$@" --backbone "$BACKBONE" \
    --output-root "$RUN_DIR" $build_flag
  local r=$?
  build_flag=""
  echo "[supp6] $* → rc=$r ($(date -u +%Y-%m-%dT%H:%M:%SZ))"
  [ "$r" -eq 0 ] || rc=$r
}
if [[ " $CELLS " == *" F "* ]]; then
  # shellcheck disable=SC2086
  run --track-b --scenarios $SCEN_F --baselines b1a --n-episodes "$EP_F"
  # shellcheck disable=SC2086
  run --track-b --scenarios $SCEN_F --baselines b2 --confidence-profiles c_constant_1 --n-episodes "$EP_F"
fi
echo "[supp6] 종료 rc=$rc — 재개(중단 시): BUILD= bash scripts/run_supp6_indoor.sh"
exit $rc
