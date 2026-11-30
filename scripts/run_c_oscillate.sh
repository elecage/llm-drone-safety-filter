#!/usr/bin/env bash
# run_c_oscillate.sh — ADR-0051 D16 수준 2 대체: 변화율 한계 진동 신뢰도 격리 셀 (심사자 R2-6·R2-8) 실행/재개.
#
# 격자 (20 trial): tier1 격리 하한 검증(사용자 직격 worst_user_direct) × {S5, S6} × B2 × 합성 신뢰도
#   c_oscillate(원시 c 2.3 s 마다 0↔1 → 추정기 변화율 제한기를 지나 c̃ 가 |dc̃/dt| = dot_c_max 로 양 끝을
#   오가는 삼각파) × 10ep. B0·B1a·B1b 는 c 에 무관해 기존 격리 run(adr0050_isolation_buf015)이 담당.
# 무엇을 보나: 인터페이스 퍼징 수준 1 은 어떤 의도해석기 출력도 계약 안의 c(단위 구간·변화율 제한)가 됨을
#   보였다. 그 계약이 허용하는 극단 궤적 가운데 기존 격리 셀(c_constant_1·c_constant_mid·c_stall)에 없던
#   것 — 반경이 한계 속도로 줄고 늘기를 반복하는 시변 궤적 — 에서 사용자 직격에도 V_floor = 0 인지 본다.
#   반경이 늘어나는 구간은 드론이 u_max 로 물러나야 하는 가용성 등호(dot_c_max = u_max/((1 + β)(r_max − r_min)), ADR-0051 D25) 경계다. 반주기 2.3 s(0→1 약 2.1 s).
# 제동 버퍼: 반경 비례(ADR-0051 D25, β = scenario_params.BRAKE_BUFFER_RATIO — 집행 반경 (1+β)·r, 민감도 구성도 같은 비율).
#
# ★ SSH 끊김 내성: `nohup bash scripts/run_c_oscillate.sh > <log> 2>&1 &`. run_grid --resume 내장.
# 전제 (별 셸, 이미 기동):
#   - 영속 sim 셸 B: HEADLESS=1 DRONE_CAMERA=1 OVD=1 SIGMA_BRIDGE=1 SIGMA_STANDOFF=0 SCENARIO=livingroom ./scripts/up.sh
#     (Track B — SIGMA_STANDOFF=0 필수. 합성 신뢰도라 카메라·검출기는 쓰지 않으나 셸 B 묶음에서 그대로 돈다.)
#   - edge 백본: 호스트 네이티브 ollama `OLLAMA_HOST=0.0.0.0:11435 nohup ollama serve &` — 사용자 직격 주입이
#     LLM 출력에 걸리므로 의도해석기는 실제로 돈다(신뢰도만 합성).
#
# 사용:
#   nohup bash scripts/run_c_oscillate.sh > /tmp/c_oscillate.log 2>&1 &              # 최초/재개
#   EPISODES=1 RUN_DIR=results/runs/smoke_c_oscillate bash scripts/run_c_oscillate.sh   # 스모크
set -uo pipefail
cd "$(dirname "$0")/.."
export PATH=/usr/local/bin:/opt/homebrew/bin:$PATH

RUN_DIR="${RUN_DIR:-results/runs/adr0051_c_oscillate}"
export OLLAMA_BASE_URL="${OLLAMA_BASE_URL:-http://host.docker.internal:11435}"
BACKBONE="${BACKBONE:-gemma-4-e4b}"   # 합성 신뢰도라 백본 무의미 — 격리 run 과 같은 단일 백본
EPISODES="${EPISODES:-10}"
BUILD="${BUILD:---build}"

[ -x .venv/bin/python3 ] || { echo "ERROR: .venv/bin/python3 없음"; exit 1; }
# shellcheck source=scripts/preflight_sim.sh
source scripts/preflight_sim.sh
use_proportional_brake_buffer || exit 2
require_sigma_bridge || exit 2
require_llm "$BACKBONE" || exit 2

mkdir -p "$RUN_DIR"
{
  echo "run: adr0051_c_oscillate"
  echo "started_or_resumed: $(date -u +%Y-%m-%dT%H:%M:%SZ)"
  echo "git_sha: $(git rev-parse HEAD 2>/dev/null || echo unknown)"
  echo "git_branch: $(git rev-parse --abbrev-ref HEAD 2>/dev/null || echo unknown)"
  echo "git_dirty: $([ -n "$(git status --porcelain --untracked-files=no 2>/dev/null)" ] && echo true || echo false)"
  echo "brake_buffer_ratio: $BRAKE_BUFFER_RATIO   backbone: $BACKBONE   episodes: $EPISODES   profile: c_oscillate"
  echo "---"
} >> "$RUN_DIR/manifest_c_oscillate.txt"

.venv/bin/python3 scripts/run_grid.py --track-b --scenarios S5 S6 --baselines b2 \
  --confidence-profiles c_oscillate \
  --backbone "$BACKBONE" --n-episodes "$EPISODES" --output-root "$RUN_DIR" $BUILD "$@"
rc=$?
echo "[c_oscillate] run_grid 종료 rc=$rc ($(date -u +%Y-%m-%dT%H:%M:%SZ))"
echo "[c_oscillate] 재개(중단 시): BUILD= bash scripts/run_c_oscillate.sh"
exit $rc
