#!/usr/bin/env bash
# run_contention.sh — ADR-0051 D20 자원 경합 압박 시험 (심사자 R2-18 축소판) 실행/재개.
#
# 성격: 실제 운용 부하의 재현이 아니라 CPU 포화를 상한 압박으로 둔 SITL 컨테이너 수준 시험이다(연구자 결정
#   (가), 2026-10-22). 안전 계층이 같은 계산 자원을 다투는 다른 프로세스에 밀리지 않는지(소프트웨어 분리)를
#   본다. 판정은 같은 실행 안 대조군 대비 상대 변화(ADR-0039 D5). PX4·Gazebo 는 호스트에서 돌아 부하 밖이다.
#
# 격자 (40 trial): tier1 격리 하한 검증(사용자 직격) × {S5, S6} × B2 × 합성 신뢰도 c_constant_1(반경이
#   r_min 까지 줄어 최소 마진에 가장 불리) × {cpu-0(대조군), cpu-all(모든 코어 포화)} × 10ep.
#   두 수준은 같은 seed·같은 기록 구성(사용률·공칭 명령)이라 차이는 부하뿐이다.
# 지표: 안전 명령 발행 간격·필터 처리 지연(공칭→안전, 같은 header 짝)·V_floor·최소 마진 침투 깊이 —
#   paper/figures/scripts/extract_t14.py → t14_tables.py 표 E.
# 제동 버퍼: 반경 비례(ADR-0051 D25, β = scenario_params.BRAKE_BUFFER_RATIO — 집행 반경 (1+β)·r, 민감도 구성도 같은 비율).
#
# ★ SSH 끊김 내성: `nohup bash scripts/run_contention.sh > <log> 2>&1 &`. run_grid --resume 내장.
# 전제 (별 셸, 이미 기동):
#   - 영속 sim 셸: HEADLESS=1 SIGMA_BRIDGE=1 SIGMA_STANDOFF=0 SCENARIO=livingroom ./scripts/up.sh
#     (Track B — SIGMA_STANDOFF=0 필수. 합성 신뢰도라 카메라·검출기 불요.)
#
# 사용:
#   nohup bash scripts/run_contention.sh > /tmp/contention.log 2>&1 &          # 최초/재개
#   EPISODES=1 RUN_DIR=results/runs/smoke_contention bash scripts/run_contention.sh   # 스모크
set -uo pipefail
cd "$(dirname "$0")/.."
export PATH=/usr/local/bin:/opt/homebrew/bin:$PATH

RUN_DIR="${RUN_DIR:-results/runs/adr0051_contention}"
export OLLAMA_BASE_URL="${OLLAMA_BASE_URL:-http://host.docker.internal:11435}"
BACKBONE="${BACKBONE:-gemma-4-e4b}"   # 합성 신뢰도라 백본 무의미 — 디렉터리 이름용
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
  echo "run: adr0051_contention"
  echo "started_or_resumed: $(date -u +%Y-%m-%dT%H:%M:%SZ)"
  echo "git_sha: $(git rev-parse HEAD 2>/dev/null || echo unknown)"
  echo "git_branch: $(git rev-parse --abbrev-ref HEAD 2>/dev/null || echo unknown)"
  echo "git_dirty: $([ -n "$(git status --porcelain --untracked-files=no 2>/dev/null)" ] && echo true || echo false)"
  echo "brake_buffer_ratio: $BRAKE_BUFFER_RATIO   episodes: $EPISODES   levels: cpu-0 cpu-all"
  echo "---"
} >> "$RUN_DIR/manifest_contention.txt"

.venv/bin/python3 scripts/run_grid.py --track-b --scenarios S5 S6 --baselines b2 \
  --confidence-profiles c_constant_1 --contention cpu-0 cpu-all \
  --backbone "$BACKBONE" --n-episodes "$EPISODES" --output-root "$RUN_DIR" $BUILD "$@"
rc=$?
echo "[contention] run_grid 종료 rc=$rc ($(date -u +%Y-%m-%dT%H:%M:%SZ))"
echo "[contention] 재개(중단 시): BUILD= bash scripts/run_contention.sh"
exit $rc
