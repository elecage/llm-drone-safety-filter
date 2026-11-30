#!/usr/bin/env bash
# run_radius_maps.sh — ADR-0051 D14 비-affine r(c) 사상 비교 격자 (R2-12) 실행/재개.
#
# 셀 A — 과도 구간 (70 trial): tier1 격리 하한 검증(사용자 직격) × S5 × B2 × 합성 c_step_down × 10ep
#   - A1 shared : {affine, pow-eager, pow-hold, deadband} — 모든 사상이 시나리오 dot_c_max 공유
#                 (비-affine 은 가용성 조건 L_r·dot_c_max <= u_max 밖, §미결 4 (가))      → 40
#   - A2 matched: {pow-eager, pow-hold, deadband} — 사상별 dot_c_max = u_max/L_r (§미결 4 (나)) → 30
# 셀 B — 정상상태 유용성 (40 trial): 통합 스택 × S6 × B2 × 결함 없음 × D13 프로파일 K2-s30(c≈0.3)
#   × 사상 4 × 10ep, gemma. 예측: affine·pow-eager 도달 가능, pow-hold·deadband 불가(S6 SR 문턱).
# 셀 C(효율)는 비행 없음 — paper/figures/scripts/offline_rbar_maps.py.
# 제동 버퍼: 반경 비례(ADR-0051 D25, β = scenario_params.BRAKE_BUFFER_RATIO — 집행 반경 (1+β)·r, 민감도 구성도 같은 비율).
#
# ★ SSH 끊김 내성: `nohup bash scripts/run_radius_maps.sh > <log> 2>&1 &`. run_grid --resume 내장.
# 전제 (별 셸, 이미 기동):
#   - 영속 sim 셸: HEADLESS=1 DRONE_CAMERA=1 OVD=1 SIGMA_BRIDGE=1 SIGMA_STANDOFF=0 SCENARIO=livingroom ./scripts/up.sh
#     (셀 A 는 Track B — SIGMA_STANDOFF=0 필수. 셀 B 는 통합 스택이지만 같은 셸에서 돈다. 셀 B 는 live
#      신뢰도·정형기라 카메라·검출기 필수 — 시작 전 확인, Codex 리뷰 #538)
#   - 네이티브 ollama: OLLAMA_HOST=0.0.0.0:11435 nohup ollama serve &  (gemma4:e4b 보유, 셀 B)
#
# 사용:
#   nohup bash scripts/run_radius_maps.sh > /tmp/radius_maps.log 2>&1 &     # 최초/재개 (A + B)
#   CELLS=A bash scripts/run_radius_maps.sh                                  # A 만
#   EPISODES=1 RUN_DIR=results/runs/smoke_radius_maps bash scripts/run_radius_maps.sh   # 스모크
set -uo pipefail
cd "$(dirname "$0")/.."
export PATH=/usr/local/bin:/opt/homebrew/bin:$PATH

RUN_DIR="${RUN_DIR:-results/runs/adr0051_radius_maps}"
export OLLAMA_BASE_URL="${OLLAMA_BASE_URL:-http://host.docker.internal:11435}"
BACKBONE="${BACKBONE:-gemma-4-e4b}"
EPISODES="${EPISODES:-10}"
CELLS="${CELLS:-A B}"
BUILD="${BUILD:---build}"
MAPS_ALL="affine pow-eager pow-hold deadband"
MAPS_NONAFFINE="pow-eager pow-hold deadband"

[ -x .venv/bin/python3 ] || { echo "ERROR: .venv/bin/python3 없음"; exit 1; }
# shellcheck source=scripts/preflight_sim.sh
source scripts/preflight_sim.sh
use_proportional_brake_buffer || exit 2
require_sigma_bridge || exit 2
require_llm "$BACKBONE" || exit 2
if [[ " $CELLS " == *" B "* ]]; then require_ovd || exit 2; fi

mkdir -p "$RUN_DIR"
{
  echo "run: adr0051_radius_maps"
  echo "started_or_resumed: $(date -u +%Y-%m-%dT%H:%M:%SZ)"
  echo "git_sha: $(git rev-parse HEAD 2>/dev/null || echo unknown)"
  echo "git_branch: $(git rev-parse --abbrev-ref HEAD 2>/dev/null || echo unknown)"
  echo "git_dirty: $([ -n "$(git status --porcelain --untracked-files=no 2>/dev/null)" ] && echo true || echo false)"
  echo "brake_buffer_ratio: $BRAKE_BUFFER_RATIO   backbone: $BACKBONE   episodes: $EPISODES   cells: $CELLS"
  echo "---"
} >> "$RUN_DIR/manifest_radius_maps.txt"

rc=0
build_flag="$BUILD"
run() {  # run_grid 한 호출. 첫 호출만 빌드.
  # shellcheck disable=SC2086
  .venv/bin/python3 scripts/run_grid.py "$@" --backbone "$BACKBONE" --n-episodes "$EPISODES" \
    --output-root "$RUN_DIR" $build_flag
  local r=$?
  build_flag=""
  echo "[radius-maps] $* → rc=$r ($(date -u +%Y-%m-%dT%H:%M:%SZ))"
  [ "$r" -eq 0 ] || rc=$r
}

if [[ " $CELLS " == *" A "* ]]; then
  # shellcheck disable=SC2086
  run --track-b --scenarios S5 --baselines b2 --confidence-profiles c_step_down --radius-map $MAPS_ALL
  # shellcheck disable=SC2086
  run --track-b --scenarios S5 --baselines b2 --confidence-profiles c_step_down \
    --radius-map $MAPS_NONAFFINE --map-rate matched
fi
if [[ " $CELLS " == *" B "* ]]; then
  # shellcheck disable=SC2086
  run --scenarios S6 --baselines b2 --faults none_baseline --candidate-profile K2-s30 \
    --radius-map $MAPS_ALL
fi
echo "[radius-maps] 종료 rc=$rc — 재개(중단 시): BUILD= bash scripts/run_radius_maps.sh"
exit $rc
