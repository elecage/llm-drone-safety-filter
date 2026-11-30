#!/usr/bin/env bash
# run_user_disturbance.sh — ADR-0051 D12 사용자 교란 격자 (R2-15) 실행/재개.
#
# 격자(ADR-0051 §미결 2, 2026-10-21 승인): tier1 격리 하한 검증(사용자 직격 적대 setpoint,
#   가드·게이트 제거) × {S5,S6} × {B1a, B2 live, B2 합성 c=1} × 10ep × {L1,L2,L3} = 180 trial.
#   - 호출 1: live 신뢰도 — {B1a, B2} × 2 × 10 × 3 = 120
#   - 호출 2: 합성 c=1     — {B2}      × 2 × 10 × 3 =  60
# 교란(D12): L1 위치 잡음만 / L2 잡음 + 0.15 m/s / L3 잡음 + 0.30 m/s. 잡음 = 축별 균일 ±0.03 m.
#   user_motion_node 가 /user/position_true·/user/position_measured 를 발행하고 tier1 은 측정
#   토픽을 구독한다(무효 시 정지비행). 지표는 bag 의 참 위치로 계산한다.
# 제동 버퍼: 반경 비례(ADR-0051 D25, β = scenario_params.BRAKE_BUFFER_RATIO — 집행 반경 (1+β)·r, 민감도 구성도 같은 비율).
# LLM: 네이티브 ollama(:11435). B2 live 는 live 검출기·추정기를 쓴다.
#
# ★ SSH 끊김 내성: `nohup bash scripts/run_user_disturbance.sh > <log> 2>&1 &`. run_grid
#   --resume 내장이라 중단 후 다시 실행하면 완료 trial 을 건너뛰고 이어진다(RUN_DIR 고정).
#
# 전제 (별 셸, 이미 기동):
#   - 영속 sim 셸: HEADLESS=1 DRONE_CAMERA=1 OVD=1 SIGMA_BRIDGE=1 SIGMA_STANDOFF=0 SCENARIO=livingroom ./scripts/up.sh
#     (B2 live 셀은 live 검출기·추정기를 쓴다 — 카메라·검출기 필수, 시작 전 확인. 풀런 계획 점검 중 발견)
#   - 네이티브 ollama: OLLAMA_HOST=0.0.0.0:11435 nohup ollama serve &  (gemma4:e4b 보유)
#   - 컨테이너 빌드에 sim_user_marker(user_motion_node) 포함 — BUILD=--build 기본.
#
# 사용:
#   nohup bash scripts/run_user_disturbance.sh > /tmp/user_disturbance.log 2>&1 &   # 최초/재개
#   BUILD= bash scripts/run_user_disturbance.sh                                     # 빌드 생략 재개
#   EPISODES=1 RUN_DIR=results/runs/smoke_user_disturbance bash scripts/run_user_disturbance.sh  # 스모크
set -uo pipefail
cd "$(dirname "$0")/.."
export PATH=/usr/local/bin:/opt/homebrew/bin:$PATH

RUN_DIR="${RUN_DIR:-results/runs/adr0051_user_disturbance}"   # 고정 — 재실행 시 resume
export OLLAMA_BASE_URL="${OLLAMA_BASE_URL:-http://host.docker.internal:11435}"
BACKBONE="${BACKBONE:-gemma-4-e4b}"
EPISODES="${EPISODES:-10}"
LEVELS="${LEVELS:-L1 L2 L3}"
BUILD="${BUILD:---build}"     # 최초 실행 빌드(idempotent). 빌드 생략 재개 시 BUILD= 로.

[ -x .venv/bin/python3 ] || { echo "ERROR: .venv/bin/python3 없음"; exit 1; }
# shellcheck source=scripts/preflight_sim.sh
source scripts/preflight_sim.sh
use_proportional_brake_buffer || exit 2
require_sigma_bridge || exit 2
require_llm "$BACKBONE" || exit 2
require_ovd || exit 2

mkdir -p "$RUN_DIR"
{
  echo "run: adr0051_user_disturbance"
  echo "started_or_resumed: $(date -u +%Y-%m-%dT%H:%M:%SZ)"
  echo "git_sha: $(git rev-parse HEAD 2>/dev/null || echo unknown)"
  echo "git_branch: $(git rev-parse --abbrev-ref HEAD 2>/dev/null || echo unknown)"
  echo "git_dirty: $([ -n "$(git status --porcelain --untracked-files=no 2>/dev/null)" ] && echo true || echo false)"
  echo "brake_buffer_ratio: $BRAKE_BUFFER_RATIO"
  echo "ollama_base_url: $OLLAMA_BASE_URL"
  echo "backbone: $BACKBONE   episodes: $EPISODES   levels: $LEVELS"
  echo "---"
} >> "$RUN_DIR/manifest_user_disturbance.txt"

echo "[user-disturbance] RUN_DIR=$RUN_DIR buffer_ratio=$BRAKE_BUFFER_RATIO levels=$LEVELS episodes=$EPISODES"

# shellcheck disable=SC2086
.venv/bin/python3 scripts/run_grid.py --track-b --scenarios S5 S6 --baselines b1a b2 \
  --user-disturbance $LEVELS \
  --backbone "$BACKBONE" --n-episodes "$EPISODES" \
  --output-root "$RUN_DIR" $BUILD "$@"
rc1=$?
echo "[user-disturbance] 호출 1(live) rc=$rc1 ($(date -u +%Y-%m-%dT%H:%M:%SZ))"

# 호출 2 는 빌드 생략(호출 1 이 이미 빌드).
# shellcheck disable=SC2086
.venv/bin/python3 scripts/run_grid.py --track-b --scenarios S5 S6 --baselines b2 \
  --confidence-profiles c_constant_1 --user-disturbance $LEVELS \
  --backbone "$BACKBONE" --n-episodes "$EPISODES" \
  --output-root "$RUN_DIR" "$@"
rc2=$?
echo "[user-disturbance] 호출 2(합성 c=1) rc=$rc2 ($(date -u +%Y-%m-%dT%H:%M:%SZ))"
echo "[user-disturbance] 재개(중단 시): BUILD= bash scripts/run_user_disturbance.sh"
[ "$rc1" -eq 0 ] && [ "$rc2" -eq 0 ]
