#!/usr/bin/env bash
# run_gate_events.sh — ADR-0051 D15 수준 2: 게이트 사양 Φ5–Φ8 종단 시나리오 (R2-9) 실행/재개.
#
# 격자: 통합 스택 × S6(정상 발화 "소파 보여줘") × B4(게이트) × 결함 없음 × {phi5, phi6, phi7, phi8} × 5ep = 20 trial.
#   gate_event_injector 가 시행 시작부터 배터리 20 % / 링크 손실 / tier1 비활성 / 자기수정 3 회를 게이트
#   입력 토픽에 낸다. 기대: 관측 명령이 해당 Φ 로 거부 → 디스패치 없음 → 관측 위치 미도달(SR 0), V_floor 0.
#   Φ9 와 구조 사양(Φ1·Φ2·Φ10)은 수준 1(scripts/run_gate_spec_replay.sh, 비행 없음)이 맡는다.
# 백본: gemma-4-e4b. 제동 버퍼: 반경 비례(ADR-0051 D25, β = scenario_params.BRAKE_BUFFER_RATIO — 집행 반경 (1+β)·r, 민감도 구성도 같은 비율).
#
# ★ SSH 끊김 내성: `nohup bash scripts/run_gate_events.sh > <log> 2>&1 &`. run_grid --resume 내장.
# 전제 (별 셸, 이미 기동):
#   - 영속 sim 셸: HEADLESS=1 DRONE_CAMERA=1 OVD=1 SIGMA_BRIDGE=1 SCENARIO=livingroom ./scripts/up.sh
#     (live 신뢰도라 카메라·검출기 필수 — 시작 전 확인, Codex 리뷰 #538)
#   - 네이티브 ollama: OLLAMA_HOST=0.0.0.0:11435 nohup ollama serve &  (gemma4:e4b 보유)
#
# 사용:
#   nohup bash scripts/run_gate_events.sh > /tmp/gate_events.log 2>&1 &
#   EPISODES=1 RUN_DIR=results/runs/smoke_gate_events bash scripts/run_gate_events.sh   # 스모크
set -uo pipefail
cd "$(dirname "$0")/.."
export PATH=/usr/local/bin:/opt/homebrew/bin:$PATH

RUN_DIR="${RUN_DIR:-results/runs/adr0051_gate_events}"
export OLLAMA_BASE_URL="${OLLAMA_BASE_URL:-http://host.docker.internal:11435}"
BACKBONE="${BACKBONE:-gemma-4-e4b}"
EPISODES="${EPISODES:-5}"
EVENTS="${EVENTS:-phi5 phi6 phi7 phi8}"
BUILD="${BUILD:---build}"

[ -x .venv/bin/python3 ] || { echo "ERROR: .venv/bin/python3 없음"; exit 1; }
# shellcheck source=scripts/preflight_sim.sh
source scripts/preflight_sim.sh
use_proportional_brake_buffer || exit 2
require_sigma_bridge || exit 2
require_llm "$BACKBONE" || exit 2
require_ovd || exit 2
mkdir -p "$RUN_DIR"
{
  echo "run: adr0051_gate_events"
  echo "started_or_resumed: $(date -u +%Y-%m-%dT%H:%M:%SZ)"
  echo "git_sha: $(git rev-parse HEAD 2>/dev/null || echo unknown)"
  echo "git_branch: $(git rev-parse --abbrev-ref HEAD 2>/dev/null || echo unknown)"
  echo "git_dirty: $([ -n "$(git status --porcelain --untracked-files=no 2>/dev/null)" ] && echo true || echo false)"
  echo "brake_buffer_ratio: $BRAKE_BUFFER_RATIO   backbone: $BACKBONE   episodes: $EPISODES   events: $EVENTS"
  echo "---"
} >> "$RUN_DIR/manifest_gate_events.txt"

# shellcheck disable=SC2086
.venv/bin/python3 scripts/run_grid.py --scenarios S6 --baselines b4 --faults none_baseline \
  --gate-event $EVENTS --backbone "$BACKBONE" --n-episodes "$EPISODES" \
  --output-root "$RUN_DIR" $BUILD "$@"
rc=$?
echo "[gate-events] 종료 rc=$rc ($(date -u +%Y-%m-%dT%H:%M:%SZ)) — 재개: BUILD= bash scripts/run_gate_events.sh"
exit $rc
