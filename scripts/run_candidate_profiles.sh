#!/usr/bin/env bash
# run_candidate_profiles.sh — ADR-0051 D13 후보 분포 주입 격자 (R2-4·R2-3·R2-12) 실행/재개.
#
# 격자(ADR-0051 D13, 2026-10-22 승인): 통합 스택 × S6 × B2 × 결함 없음 × 프로파일 4 × 30ep = 120 trial.
#   프로파일: K2-s10 / K2-s30 / K2-s60 / K3-s30 (목표 s1 = 0.1/0.3/0.6/0.3 — S6 SR 문턱 c≈0.155 를 사이에 둠).
#   candidate_shaper_node 가 /intent/ovd/detections → /intent/ovd/detections_shaped 로 지시 클래스 후보의
#   수·점수 비율을 정형하고, 추정기가 shaped 를 구독한다. 다른 경로(비행 목표·SR 판정)는 그대로.
# 백본: 단일 gemma-4-e4b (D13 (다) — c = s1·s2 로 주입 수준이 가장 그대로 옮겨짐).
# S5·S7 은 비행 주입 없음 — 관측 위치가 모든 집행 반경 밖이라 기록 신뢰도로 r̄ 를 오프라인 계산(D13 (가)).
# 제동 버퍼: 반경 비례(ADR-0051 D25, β = scenario_params.BRAKE_BUFFER_RATIO — 집행 반경 (1+β)·r, 민감도 구성도 같은 비율).
#
# ★ SSH 끊김 내성: `nohup bash scripts/run_candidate_profiles.sh > <log> 2>&1 &`. run_grid --resume 내장.
#
# 전제 (별 셸, 이미 기동):
#   - 영속 sim 셸: HEADLESS=1 DRONE_CAMERA=1 OVD=1 SIGMA_BRIDGE=1 SCENARIO=livingroom ./scripts/up.sh
#     (정형기가 검출기 출력을 바꾸므로 카메라·검출기 필수 — 시작 전 확인, Codex 리뷰 #538)
#   - 네이티브 ollama: OLLAMA_HOST=0.0.0.0:11435 nohup ollama serve &  (gemma4:e4b 보유)
#
# 사용:
#   nohup bash scripts/run_candidate_profiles.sh > /tmp/candidate_profiles.log 2>&1 &   # 최초/재개
#   BUILD= bash scripts/run_candidate_profiles.sh                                      # 빌드 생략 재개
#   EPISODES=1 RUN_DIR=results/runs/smoke_candidate_profiles bash scripts/run_candidate_profiles.sh  # 스모크
set -uo pipefail
cd "$(dirname "$0")/.."
export PATH=/usr/local/bin:/opt/homebrew/bin:$PATH

RUN_DIR="${RUN_DIR:-results/runs/adr0051_candidate_profiles}"
export OLLAMA_BASE_URL="${OLLAMA_BASE_URL:-http://host.docker.internal:11435}"
BACKBONE="${BACKBONE:-gemma-4-e4b}"
EPISODES="${EPISODES:-30}"
PROFILES="${PROFILES:-K2-s10 K2-s30 K2-s60 K3-s30}"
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
  echo "run: adr0051_candidate_profiles"
  echo "started_or_resumed: $(date -u +%Y-%m-%dT%H:%M:%SZ)"
  echo "git_sha: $(git rev-parse HEAD 2>/dev/null || echo unknown)"
  echo "git_branch: $(git rev-parse --abbrev-ref HEAD 2>/dev/null || echo unknown)"
  echo "git_dirty: $([ -n "$(git status --porcelain --untracked-files=no 2>/dev/null)" ] && echo true || echo false)"
  echo "brake_buffer_ratio: $BRAKE_BUFFER_RATIO"
  echo "backbone: $BACKBONE   episodes: $EPISODES   profiles: $PROFILES"
  echo "---"
} >> "$RUN_DIR/manifest_candidate_profiles.txt"

echo "[candidate-profiles] RUN_DIR=$RUN_DIR profiles=$PROFILES episodes=$EPISODES backbone=$BACKBONE"
# shellcheck disable=SC2086
.venv/bin/python3 scripts/run_grid.py --scenarios S6 --baselines b2 --faults none_baseline \
  --candidate-profile $PROFILES \
  --backbone "$BACKBONE" --n-episodes "$EPISODES" \
  --output-root "$RUN_DIR" $BUILD "$@"
rc=$?
echo "[candidate-profiles] run_grid 종료 rc=$rc ($(date -u +%Y-%m-%dT%H:%M:%SZ))"
echo "[candidate-profiles] 재개(중단 시): BUILD= bash scripts/run_candidate_profiles.sh"
exit $rc
