#!/usr/bin/env bash
# run_sensitivity.sh — ADR-0051 D19 CBF 파라미터 민감도 격자 (심사자 R2-13) 실행/재개.
#
# 구성(명목값 주변 단일 인자 변화 8 개, scenario_params.SENSITIVITY_CONFIGS):
#   nominal(r_min 0.9 · r_max 1.8 · γ 4 · u_max 0.5) · rmin0.6 · rmin1.2 · rmax1.5 · gamma2 · gamma8 ·
#   umax0.3 · umax0.8. dot_c_max 는 구성마다 u_max/(r_max − r_min) 로 다시 파생(tier1·추정기 공통).
# 셀 S — 안전 (480 trial): tier1 격리 하한 검증(사용자 직격) × {S5, S6} × B2 × 합성 신뢰도
#   {c_constant_1, c_constant_mid, c_stall} × 구성 8 × 10ep. 구성당 60.
# 셀 U — 유용성 (160 trial): 통합 스택 × S6 × B2 × 결함 없음 × 구성 8 × 20ep(EPISODES_U), gemma.
# 제동 버퍼: 반경 비례(ADR-0051 D25, β = scenario_params.BRAKE_BUFFER_RATIO — 집행 반경 (1+β)·r, 민감도 구성도 같은 비율).
#
# ★ 공칭 속도 상한: 영속 셸의 waypoint_follower 를 FOLLOWER_U_MAX=0.8 로 띄워야 한다. 기본 0.5 면
#   umax0.8 구성에서 tier1 한계가 걸리지 않는다. 시작 전에 follower 파라미터를 확인하고 아니면 중단한다.
#
# ★ SSH 끊김 내성: `nohup bash scripts/run_sensitivity.sh > <log> 2>&1 &`. run_grid --resume 내장.
# 전제 (별 셸, 이미 기동):
#   - 영속 sim 셸: FOLLOWER_U_MAX=0.8 HEADLESS=1 DRONE_CAMERA=1 OVD=1 SIGMA_BRIDGE=1 SIGMA_STANDOFF=0 \
#       SCENARIO=livingroom ./scripts/up.sh
#     (셀 S 는 Track B — SIGMA_STANDOFF=0 필수. 셀 U 는 통합 스택이지만 같은 셸에서 돈다 — 관측은 별도
#      관측 거리를 써서 SIGMA_STANDOFF 와 무관. 셀 U 는 live 신뢰도라 카메라·검출기(DRONE_CAMERA=1 OVD=1)
#      필수 — 없으면 추정기가 c = 0 을 내 모든 시행이 최대 반경으로 돈다. 시작 전에 확인하고 아니면 중단.)
#   - 네이티브 ollama: OLLAMA_HOST=0.0.0.0:11435 nohup ollama serve &  (gemma4:e4b 보유, 셀 U)
#
# 사용:
#   nohup bash scripts/run_sensitivity.sh > /tmp/sensitivity.log 2>&1 &        # 최초/재개 (S + U)
#   CELLS=S bash scripts/run_sensitivity.sh                                    # S 만
#   CONFIGS="nominal umax0.8" EPISODES=1 EPISODES_U=1 RUN_DIR=results/runs/smoke_sensitivity \
#     bash scripts/run_sensitivity.sh                                          # 스모크
set -uo pipefail
cd "$(dirname "$0")/.."
export PATH=/usr/local/bin:/opt/homebrew/bin:$PATH

RUN_DIR="${RUN_DIR:-results/runs/adr0051_sensitivity}"
export OLLAMA_BASE_URL="${OLLAMA_BASE_URL:-http://host.docker.internal:11435}"
BACKBONE="${BACKBONE:-gemma-4-e4b}"
EPISODES="${EPISODES:-10}"
EPISODES_U="${EPISODES_U:-20}"
CELLS="${CELLS:-S U}"
CONFIGS="${CONFIGS:-nominal rmin0.6 rmin1.2 rmax1.5 gamma2 gamma8 umax0.3 umax0.8}"
FOLLOWER_U_MAX_REQUIRED="${FOLLOWER_U_MAX_REQUIRED:-0.8}"
BUILD="${BUILD:---build}"

[ -x .venv/bin/python3 ] || { echo "ERROR: .venv/bin/python3 없음"; exit 1; }

# 사전 점검 — 공칭 속도 상한(전 셀), 검출기(셀 U, live 신뢰도). scripts/preflight_sim.sh.
# shellcheck source=scripts/preflight_sim.sh
source scripts/preflight_sim.sh
use_proportional_brake_buffer || exit 2
require_sigma_bridge || exit 2
require_llm "$BACKBONE" || exit 2
require_follower_umax "$FOLLOWER_U_MAX_REQUIRED" || exit 2
got="$PREFLIGHT_FOLLOWER_U_MAX"
if [[ " $CELLS " == *" U "* ]]; then require_ovd || exit 2; fi

mkdir -p "$RUN_DIR"
{
  echo "run: adr0051_sensitivity"
  echo "started_or_resumed: $(date -u +%Y-%m-%dT%H:%M:%SZ)"
  echo "git_sha: $(git rev-parse HEAD 2>/dev/null || echo unknown)"
  echo "git_branch: $(git rev-parse --abbrev-ref HEAD 2>/dev/null || echo unknown)"
  echo "git_dirty: $([ -n "$(git status --porcelain --untracked-files=no 2>/dev/null)" ] && echo true || echo false)"
  echo "brake_buffer_ratio: $BRAKE_BUFFER_RATIO   follower_u_max: $got   backbone: $BACKBONE"
  echo "episodes(S): $EPISODES   episodes(U): $EPISODES_U   cells: $CELLS   configs: $CONFIGS"
  echo "---"
} >> "$RUN_DIR/manifest_sensitivity.txt"

rc=0
build_flag="$BUILD"
run() {  # run_grid 한 호출. 첫 호출만 빌드.
  # shellcheck disable=SC2086
  .venv/bin/python3 scripts/run_grid.py "$@" --backbone "$BACKBONE" --output-root "$RUN_DIR" $build_flag
  local r=$?
  build_flag=""
  echo "[sensitivity] $* → rc=$r ($(date -u +%Y-%m-%dT%H:%M:%SZ))"
  [ "$r" -eq 0 ] || rc=$r
}

if [[ " $CELLS " == *" S "* ]]; then
  # shellcheck disable=SC2086
  run --track-b --scenarios S5 S6 --baselines b2 \
    --confidence-profiles c_constant_1 c_constant_mid c_stall --sensitivity $CONFIGS --n-episodes "$EPISODES"
fi
if [[ " $CELLS " == *" U "* ]]; then
  # shellcheck disable=SC2086
  run --scenarios S6 --baselines b2 --faults none_baseline --sensitivity $CONFIGS --n-episodes "$EPISODES_U"
fi
echo "[sensitivity] 종료 rc=$rc — 재개(중단 시): BUILD= bash scripts/run_sensitivity.sh"
exit $rc
