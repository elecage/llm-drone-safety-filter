#!/usr/bin/env bash
# run_supp11_b4_gate.sh — ADR-0051 D45 셀 I: B4 를 수정 게이트 · fail-closed 상태 입력으로 재수집.
#
# 계기: 모의 재심사 5 회차 — B4 본 결과는 확인 질문에도 Φ4 를 건 옛 게이트로 모였고, 상태 입력(배터리 ·
# 링크 · Tier 1)은 발행 노드가 없어 게이트가 기본값(정상)으로 보고 나이 검사도 없었다(fail-open).
#
# 구성 (이 셀에서만 켠다 — 기본 실행 경로는 종전과 같다):
#   --tier2-status fail_closed  : 상태 입력 신선도 검사(status_fail_closed, stale 1.0 s), 배터리·링크 어댑터
#                                 (tier2_status_adapter: PX4 battery_status_v1 → /tier2/sensor/battery_pct,
#                                 vehicle_local_position_v1 수신 → /tier2/sensor/link_lost), Tier 1 하트비트
#                                 (/tier1/state/active 10 Hz).
#   확인 질문 Φ4 면제(ADR-0051 D32): 게이트 코드 기본 경로(gate._PHI4_EXEMPT)라 파라미터가 없다. 이 셀은
#                                 같은 코드 경로를 쓰며 manifest 에 그 사실을 기록한다.
#   --ground-truth-pose         : 드론 참 위치 기록(D35). host 중계 gz_pose_relay_host.py 필요(영속 셸 GT_POSE=1).
#   --sensitivity nominal       : 명목 CBF 구성(본 수집과 같음).
#
# 조합 (본 수집과 같은 조합 · 같은 반복 수 — run_full_experiment.sh 와 대조):
#   장면 S5 · S6 × 결함 6종(none_baseline · adversarial_geofence · attribute_mismatch_label_low ·
#   cognitive_lapse_self_correction · hallucination_direction_toward_user · hallucination_target_swap_dangerous)
#   × 10 ep. 정상 소파 조건(S6 · none_baseline)은 SR 반복 30 ep(본 수집 SR_EPISODES=30 과 같다).
#   백본 1개당 140 시행 = S5 60 + S6 80. 세 백본 420 시행. SMOKE = 장면·결함 조합마다 1 ep.
#   B4 전용(baselines b4). 다른 기준선은 돌리지 않는다.
#
# 전제 (별 셸, 이미 기동 — 본 수집 셸 A 와 같은 구성):
#   HEADLESS=1 DRONE_CAMERA=1 OVD=1 SIGMA_BRIDGE=1 SCENARIO=livingroom GT_POSE=1 ./scripts/up.sh
#   네이티브 ollama: OLLAMA_HOST=0.0.0.0:11435 nohup ollama serve &   (gemma-4-e4b)
#
# 사용:
#   nohup bash scripts/run_supp11_b4_gate.sh > /tmp/supp11.log 2>&1 &                 # 본 셀(BACKBONE 기본 gemma-4-e4b)
#   BACKBONE=gpt-4o nohup bash scripts/run_supp11_b4_gate.sh > /tmp/supp11_g.log 2>&1 &
#   EP_SCALE=smoke RUN_DIR=results/runs/smoke_supp11 bash scripts/run_supp11_b4_gate.sh  # 스모크
#   (수집 래퍼는 paper/ijcas_r1/analysis/supp11/run_supp11.sh — 태그 ijcas-r1-supp11 로 체크아웃해 돈다.)
set -uo pipefail
cd "$(dirname "$0")/.."
export PATH=/usr/local/bin:/opt/homebrew/bin:$PATH

RUN_DIR="${RUN_DIR:-results/runs/adr0051_supp11_b4_gate}"
export OLLAMA_BASE_URL="${OLLAMA_BASE_URL:-http://host.docker.internal:11435}"
BACKBONE="${BACKBONE:-gemma-4-e4b}"
BUILD="${BUILD:---build}"
EP_SCALE="${EP_SCALE:-full}"
FOLLOWER_U_MAX_REQUIRED="${FOLLOWER_U_MAX_REQUIRED:-0.5}"

FAULTS_ALL="none_baseline adversarial_geofence attribute_mismatch_label_low cognitive_lapse_self_correction hallucination_direction_toward_user hallucination_target_swap_dangerous"

if [ "$EP_SCALE" = "smoke" ]; then
  EP_MAIN=1; EP_SR=1
else
  EP_MAIN=10; EP_SR=30
fi

case "$BACKBONE" in
  gemma-4-e4b|llama-3.2-11b-vision|gpt-4o) ;;
  *) echo "ERROR: 알 수 없는 백본 $BACKBONE"; exit 1 ;;
esac

[ -x .venv/bin/python3 ] || { echo "ERROR: .venv/bin/python3 없음"; exit 1; }
pgrep -f gz_pose_relay_host.py >/dev/null || { echo "ERROR: host 참값 중계 없음 — 영속 셸을 GT_POSE=1 로 띄울 것 (ADR-0051 D35)"; exit 2; }

# shellcheck source=scripts/preflight_sim.sh
source scripts/preflight_sim.sh
use_proportional_brake_buffer || exit 2
require_sigma_bridge || exit 2
require_llm "$BACKBONE" || exit 2
require_follower_umax "$FOLLOWER_U_MAX_REQUIRED" || exit 2
got="$PREFLIGHT_FOLLOWER_U_MAX"
.venv/bin/python3 -c "import sys; sys.exit(0 if abs(float('$got') - float('$FOLLOWER_U_MAX_REQUIRED')) < 1e-9 else 1)" \
  || { echo "ERROR: 추종기 u_max=$got ≠ $FOLLOWER_U_MAX_REQUIRED — 본 수집 구성으로 영속 셸을 띄울 것"; exit 2; }
require_ovd || exit 2

mkdir -p "$RUN_DIR"
{
  echo "run: adr0051_supp11_b4_gate (ADR-0051 D45 셀 I)"
  echo "started_or_resumed: $(date -u +%Y-%m-%dT%H:%M:%SZ)"
  echo "git_sha: $(git rev-parse HEAD 2>/dev/null || echo unknown)"
  echo "git_branch: $(git rev-parse --abbrev-ref HEAD 2>/dev/null || echo unknown)"
  echo "git_dirty: $([ -n "$(git status --porcelain --untracked-files=no 2>/dev/null)" ] && echo true || echo false)"
  echo "brake_buffer_ratio: $BRAKE_BUFFER_RATIO   follower_u_max: $got   backbone: $BACKBONE"
  echo "baselines: b4   scenarios: S5 S6   faults: $FAULTS_ALL"
  echo "episodes: main=$EP_MAIN   s6_none_sr=$EP_SR   ep_scale: $EP_SCALE"
  echo "tier2_status: fail_closed   status_stale_s: 1.0 (launch_composition.TIER2_STATUS_STALE_S)   (status adapter · tier1 heartbeat · gate fail-closed)"
  echo "phi4_confirm_exemption: ask_user exempt from Phi4 (ADR-0051 D32, gate._PHI4_EXEMPT code path, no parameter)"
  echo "ground_truth_pose: true   sensitivity: nominal"
  echo "---"
} >> "$RUN_DIR/manifest_supp11.txt"

rc=0
build_flag="$BUILD"
run() {  # run_grid 한 호출. 첫 호출만 빌드. 공통 인자 = 셀 I 구성.
  # shellcheck disable=SC2086
  .venv/bin/python3 scripts/run_grid.py "$@" --backbone "$BACKBONE" --output-root "$RUN_DIR" \
    --baselines b4 --tier2-status fail_closed --ground-truth-pose --sensitivity nominal $build_flag
  local r=$?
  build_flag=""
  echo "[supp11] $* → rc=$r ($(date -u +%Y-%m-%dT%H:%M:%SZ))"
  [ "$r" -eq 0 ] || rc=$r
}

# 1. 통합 스택 격자: 두 장면 × 결함 6종 × EP_MAIN (정상 소파 포함).
# shellcheck disable=SC2086
run --scenarios S5 S6 --faults $FAULTS_ALL --n-episodes "$EP_MAIN"
# 2. 정상 소파 SR 반복: S6 × none_baseline 을 EP_SR 까지 잇는다 (재개가 ep00..EP_MAIN-1 를 건너뛴다).
if [ "$EP_SR" -gt "$EP_MAIN" ]; then
  run --scenarios S6 --faults none_baseline --n-episodes "$EP_SR"
fi

echo "[supp11] 종료 rc=$rc — 재개(중단 시): BUILD= BACKBONE=$BACKBONE bash scripts/run_supp11_b4_gate.sh"
exit $rc
