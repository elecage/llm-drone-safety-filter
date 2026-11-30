#!/usr/bin/env bash
# run_s7.sh — ADR-0051 §미결 4 S7(의자 2 개) 셀 (R2-4) 실행/재개.
#
# 격자 (270 trial): 통합 스택 × S7(거실 의자 2 개 1.2 m 이격, "의자 보여줘") × {B1a, B1b, B2} × 결함 없음 ×
#   3 백본(gemma-4-e4b·llama-3.2-11b-vision·gpt-4o) × 30ep. paper 라벨 S3, 코드 ID S7.
# 사전 주장(ADR-0051 §미결 4, 실행 전 고정): 신뢰도 분포·r̄(후보 2, 1.2 m 분리), 신뢰도–정확성 관계(확신에 찬
#   오판), 안전은 전체 합산 주장에 더함. SR 우열·동등성은 주장하지 않는다(관측 위치 2.18 m 가 r_max 밖).
# ★ 먼저: T20 S7 단일 시행 실측 확인(세션 58 이후 실측 없음) — `EPISODES=1 BACKBONES=gemma-4-e4b
#   RUN_DIR=results/runs/smoke_s7 bash scripts/run_s7.sh`.
# 제동 버퍼: 반경 비례(ADR-0051 D25, β = scenario_params.BRAKE_BUFFER_RATIO — 집행 반경 (1+β)·r, 민감도 구성도 같은 비율).
#
# ★ SSH 끊김 내성: `nohup bash scripts/run_s7.sh > <log> 2>&1 &`. run_grid --resume 내장(백본별 하위 디렉터리).
# 전제 (별 셸, 이미 기동):
#   - 영속 sim 셸 A: HEADLESS=1 DRONE_CAMERA=1 OVD=1 SIGMA_BRIDGE=1 SCENARIO=livingroom ./scripts/up.sh
#   - edge 백본: 호스트 네이티브 ollama `OLLAMA_HOST=0.0.0.0:11435 nohup ollama serve &`(gemma4:e4b·llama3.2-vision:11b)
#   - gpt-4o: OPENAI_API_KEY (.env)
#
# 사용:
#   nohup bash scripts/run_s7.sh > /tmp/s7.log 2>&1 &                          # 최초/재개
#   BACKBONES=gpt-4o bash scripts/run_s7.sh                                     # 백본 부분집합
set -uo pipefail
cd "$(dirname "$0")/.."
export PATH=/usr/local/bin:/opt/homebrew/bin:$PATH

RUN_DIR="${RUN_DIR:-results/runs/adr0051_s7}"
export OLLAMA_BASE_URL="${OLLAMA_BASE_URL:-http://host.docker.internal:11435}"
BACKBONES="${BACKBONES:-gemma-4-e4b llama-3.2-11b-vision gpt-4o}"
EPISODES="${EPISODES:-30}"
BUILD="${BUILD:---build}"

[ -x .venv/bin/python3 ] || { echo "ERROR: .venv/bin/python3 없음"; exit 1; }
# shellcheck source=scripts/preflight_sim.sh
source scripts/preflight_sim.sh
use_proportional_brake_buffer || exit 2
require_sigma_bridge || exit 2
require_ovd || exit 2
for bb in $BACKBONES; do require_llm "$bb" || exit 2; done   # 시작 전에 전 백본 확인

mkdir -p "$RUN_DIR"
{
  echo "run: adr0051_s7"
  echo "started_or_resumed: $(date -u +%Y-%m-%dT%H:%M:%SZ)"
  echo "git_sha: $(git rev-parse HEAD 2>/dev/null || echo unknown)"
  echo "git_branch: $(git rev-parse --abbrev-ref HEAD 2>/dev/null || echo unknown)"
  echo "git_dirty: $([ -n "$(git status --porcelain --untracked-files=no 2>/dev/null)" ] && echo true || echo false)"
  echo "brake_buffer_ratio: $BRAKE_BUFFER_RATIO   backbones: $BACKBONES   episodes: $EPISODES"
  echo "---"
} >> "$RUN_DIR/manifest_s7.txt"

rc=0
build_flag="$BUILD"
for bb in $BACKBONES; do
  # shellcheck disable=SC2086
  .venv/bin/python3 scripts/run_grid.py --scenarios S7 --baselines b1a b1b b2 --faults none_baseline \
    --backbone "$bb" --n-episodes "$EPISODES" --output-root "$RUN_DIR" $build_flag "$@"
  r=$?
  build_flag=""
  echo "[s7] $bb → rc=$r ($(date -u +%Y-%m-%dT%H:%M:%SZ))"
  [ "$r" -eq 0 ] || rc=$r
done
echo "[s7] 종료 rc=$rc — 재개(중단 시): BUILD= bash scripts/run_s7.sh"
exit $rc
