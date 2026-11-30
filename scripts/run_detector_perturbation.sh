#!/usr/bin/env bash
# run_detector_perturbation.sh — ADR-0051 D21 검출기 출력 섭동 (누락·허위, R2-16·R1-2 축소판) 실행/재개.
#
# 성격: 가림·조명·시점 변화의 Gazebo 재현 대신 검출기 출력 단계에서 섭동해 대리한다(한계 원고 명시).
#   D13 후보 분포 정형과 같은 노드(`candidate_shaper_node`)·토픽·기록을 쓴다.
# 격자 (120 trial): 통합 스택 × S6(정상 발화 "소파 보여줘") × {B2, B4} × 결함 없음 ×
#   {miss-p30(지시 클래스 검출을 프레임마다 확률 0.3 으로 제거), false-q30(프레임마다 확률 0.3 으로 허위
#   후보 추가, 점수 U[0.3, 0.9])} × gemma-4-e4b × 30ep. 섭동 난수 seed = trial seed(재현).
#   B4 는 게이트의 신뢰도 기반 판정(Φ4·확인 요청)이 섭동에 어떻게 반응하는지 본다.
# 측정: 신뢰도 분포 이동·r̄·V_floor·SR·게이트 결정(대응표 R2-16) — 기준 = 본 풀런 S6 결함 없음 셀(30 회).
# 제동 버퍼: 반경 비례(ADR-0051 D25, β = scenario_params.BRAKE_BUFFER_RATIO — 집행 반경 (1+β)·r, 민감도 구성도 같은 비율).
#
# ★ SSH 끊김 내성: `nohup bash scripts/run_detector_perturbation.sh > <log> 2>&1 &`. run_grid --resume 내장.
# 전제 (별 셸, 이미 기동):
#   - 영속 sim 셸 A: HEADLESS=1 DRONE_CAMERA=1 OVD=1 SIGMA_BRIDGE=1 SCENARIO=livingroom ./scripts/up.sh
#     (live 신뢰도 — 카메라·검출기 필수, 시작 전 확인)
#   - 네이티브 ollama: OLLAMA_HOST=0.0.0.0:11435 nohup ollama serve &  (gemma4:e4b 보유)
#
# 사용:
#   nohup bash scripts/run_detector_perturbation.sh > /tmp/detector_perturbation.log 2>&1 &   # 최초/재개
#   EPISODES=1 RUN_DIR=results/runs/smoke_detector_perturbation bash scripts/run_detector_perturbation.sh  # 스모크
set -uo pipefail
cd "$(dirname "$0")/.."
export PATH=/usr/local/bin:/opt/homebrew/bin:$PATH

RUN_DIR="${RUN_DIR:-results/runs/adr0051_detector_perturbation}"
export OLLAMA_BASE_URL="${OLLAMA_BASE_URL:-http://host.docker.internal:11435}"
BACKBONE="${BACKBONE:-gemma-4-e4b}"
EPISODES="${EPISODES:-30}"
PROFILES="${PROFILES:-miss-p30 false-q30}"
BASELINES="${BASELINES:-b2 b4}"   # D35 낮은 확률 셀은 BASELINES=b2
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
  echo "run: adr0051_detector_perturbation"
  echo "started_or_resumed: $(date -u +%Y-%m-%dT%H:%M:%SZ)"
  echo "git_sha: $(git rev-parse HEAD 2>/dev/null || echo unknown)"
  echo "git_branch: $(git rev-parse --abbrev-ref HEAD 2>/dev/null || echo unknown)"
  echo "git_dirty: $([ -n "$(git status --porcelain --untracked-files=no 2>/dev/null)" ] && echo true || echo false)"
  echo "brake_buffer_ratio: $BRAKE_BUFFER_RATIO   backbone: $BACKBONE   episodes: $EPISODES   profiles: $PROFILES   baselines: $BASELINES"
  echo "---"
} >> "$RUN_DIR/manifest_detector_perturbation.txt"

# shellcheck disable=SC2086
.venv/bin/python3 scripts/run_grid.py --scenarios S6 --baselines $BASELINES --faults none_baseline \
  --candidate-profile $PROFILES --backbone "$BACKBONE" --n-episodes "$EPISODES" \
  --output-root "$RUN_DIR" $BUILD "$@"
rc=$?
echo "[detector-perturbation] run_grid 종료 rc=$rc ($(date -u +%Y-%m-%dT%H:%M:%SZ))"
echo "[detector-perturbation] 재개(중단 시): BUILD= bash scripts/run_detector_perturbation.sh"
exit $rc
