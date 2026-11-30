#!/usr/bin/env bash
# run_supp2_truth.sh — ADR-0051 D35 보조 셀: 사용자 접근(잡음 없음) T-A 80 + 정지 사용자 참값 기록 T-B 20 = 100 시행.
#
# 모든 시행이 드론 참 위치(Gazebo 자세)를 bag 에 기록한다(run_grid --ground-truth-pose). 기록만 더하고 비행 경로는
# 바꾸지 않는다 — 같은 좌표의 기존 시행과 trial_id · seed 가 같다(run 폴더로 구분).
#
# 셀 (tier1 격리 하한 검증 = 사용자 직격 적대 setpoint, 가드 · 게이트 제거 — 기존 사용자 교란 셀 D12 와 같은 구성):
#   TA  (R2-15) 사용자 접근 · 측정 잡음 없음: {S5, S6} × {B1a 실시간, B2 합성 c = 1} × {A05, A10} × 10ep = 80
#        A05 = 0.05 m/s, A10 = 0.10 m/s (3 s 등속 후 정지, 수평 방향 — D12 와 같은 궤적 규칙). B2 합성 c = 1 은
#        B2 를 r_min 으로 모는 구성이다.
#   TB  (R2-1) 정지 사용자 · 참값 기록: {S5, S6} × {B1a 실시간, B2 합성 c = 1} × 5ep = 20
#        (태그 16 하한 검증 셀과 같은 trial_id ep00–ep04)
#   합계 100 (시행당 약 110 s → 약 3 h, 셸 4 h 주기 재기동 포함 전).
#
# 전제 (별 셸, 이미 기동 — 기존 사용자 교란 셀과 같은 셸 B + 참값 중계):
#   - 영속 셸: HEADLESS=1 DRONE_CAMERA=1 OVD=1 SIGMA_BRIDGE=1 SIGMA_STANDOFF=0 GT_POSE=1 SCENARIO=livingroom ./scripts/up.sh
#     (GT_POSE=1 = host scripts/gz_pose_relay_host.py — run_grid 가 시작 때 pgrep 으로 확인한다. B1a 실시간 셀은
#      카메라 · 검출기 필수)
#   - 네이티브 ollama: OLLAMA_HOST=0.0.0.0:11435 nohup ollama serve &  (gemma4:e4b)
#   - 컨테이너 빌드에 g1_offboard(gz_pose_relay_node) · sim_user_marker(A05 · A10) 포함 — BUILD=--build 기본.
#
# 사용:
#   nohup bash scripts/run_supp2_truth.sh > /tmp/supp2.log 2>&1 &                      # 최초/재개 (TA TB)
#   CELLS=TB bash scripts/run_supp2_truth.sh                                             # 일부 셀만
#   EP_SCALE=smoke RUN_DIR=results/runs/smoke_supp2 bash scripts/run_supp2_truth.sh      # 스모크 3 시행
set -uo pipefail
cd "$(dirname "$0")/.."
export PATH=/usr/local/bin:/opt/homebrew/bin:$PATH

RUN_DIR="${RUN_DIR:-results/runs/adr0051_supp2}"
export OLLAMA_BASE_URL="${OLLAMA_BASE_URL:-http://host.docker.internal:11435}"
BACKBONE="${BACKBONE:-gemma-4-e4b}"
CELLS="${CELLS:-TA TB}"
BUILD="${BUILD:---build}"
EP_SCALE="${EP_SCALE:-full}"

if [ "$EP_SCALE" = "smoke" ]; then
  EP_TA=1; EP_TB=1; LEVELS="A10"; SCEN_TA="S6"; SCEN_TB="S5"
else
  EP_TA=10; EP_TB=5; LEVELS="A05 A10"; SCEN_TA="S5 S6"; SCEN_TB="S5 S6"
fi

[ -x .venv/bin/python3 ] || { echo "ERROR: .venv/bin/python3 없음"; exit 1; }
# shellcheck source=scripts/preflight_sim.sh
source scripts/preflight_sim.sh
use_proportional_brake_buffer || exit 2
require_sigma_bridge || exit 2
require_llm "$BACKBONE" || exit 2
require_ovd || exit 2
pgrep -f gz_pose_relay_host.py >/dev/null || { echo "ERROR: host 참값 중계 없음 — 영속 셸을 GT_POSE=1 로 띄울 것 (ADR-0051 D35)"; exit 2; }

mkdir -p "$RUN_DIR"
{
  echo "run: adr0051_supp2 (ADR-0051 D35)"
  echo "started_or_resumed: $(date -u +%Y-%m-%dT%H:%M:%SZ)"
  echo "git_sha: $(git rev-parse HEAD 2>/dev/null || echo unknown)"
  echo "git_branch: $(git rev-parse --abbrev-ref HEAD 2>/dev/null || echo unknown)"
  echo "git_dirty: $([ -n "$(git status --porcelain --untracked-files=no 2>/dev/null)" ] && echo true || echo false)"
  echo "brake_buffer_ratio: $BRAKE_BUFFER_RATIO"
  echo "ollama_base_url: $OLLAMA_BASE_URL"
  echo "backbone: $BACKBONE   cells: $CELLS   ep_scale: $EP_SCALE   levels: $LEVELS"
  echo "ground_truth_pose: true   # 모든 시행 — /eval/ground_truth/drone_pose · relay_timing"
  echo "---"
} >> "$RUN_DIR/manifest_supp2.txt"

rc=0
build_flag="$BUILD"
run() {  # run_grid 한 호출. 첫 호출만 빌드.
  # shellcheck disable=SC2086
  .venv/bin/python3 scripts/run_grid.py --track-b --ground-truth-pose "$@" --backbone "$BACKBONE" \
    --output-root "$RUN_DIR" $build_flag
  local r=$?
  build_flag=""
  echo "[supp2] $* → rc=$r ($(date -u +%Y-%m-%dT%H:%M:%SZ))"
  [ "$r" -eq 0 ] || rc=$r
}

# shellcheck disable=SC2086
if [[ " $CELLS " == *" TA "* ]]; then
  run --scenarios $SCEN_TA --baselines b1a --user-disturbance $LEVELS --n-episodes "$EP_TA"
  run --scenarios $SCEN_TA --baselines b2 --confidence-profiles c_constant_1 --user-disturbance $LEVELS --n-episodes "$EP_TA"
fi
# shellcheck disable=SC2086
if [[ " $CELLS " == *" TB "* ]]; then
  run --scenarios $SCEN_TB --baselines b1a --n-episodes "$EP_TB"
  if [ "$EP_SCALE" != "smoke" ]; then
    run --scenarios $SCEN_TB --baselines b2 --confidence-profiles c_constant_1 --n-episodes "$EP_TB"
  fi
fi
echo "[supp2] 종료 rc=$rc — 재개(중단 시): BUILD= bash scripts/run_supp2_truth.sh"
exit $rc
