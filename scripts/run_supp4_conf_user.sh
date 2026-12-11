#!/usr/bin/env bash
# run_supp4_conf_user.sh — 모의 재심사 4 회차 · 별도 의견서 M5 의 셀 C(2026-12-01): 확신 높은 사용자 쪽 명령.
#
# 2026-12-01 밤 설계 수정(스모크에서 둘째 σ 가 신뢰도 상승 전에 와 Φ4 로 거부됨 — 지시 대상 없는 이동은 신뢰도 0):
# 신뢰도를 합성 프로파일 c_constant_1 로 1 에 고정하고(추정기 external, 반경 = r_min), 결함 hallucination_direction_toward_user
# (첫 σ 부터 사용자 쪽 방향 이동)로 사용자 쪽 목표를 낸다 — 표 S7 의 Confident 열과 같은 조건(c = 1 · 사용자 쪽).
# 종전 결함 _after_first 는 FAULT 로 고를 수 있게 남긴다.
# 통합 스택 · 소파 장면(S6) · 명목 구성(본 수집과 같음) · 모든 시행 참값 기록(GT_POSE).
#   B2(게이트 없음) · B4(게이트) × 세 의도해석기 × 10ep = 60.
# 셸 A(GF_ACTION 2) + GT_POSE=1. 래퍼: paper/ijcas_r1/analysis/supp4/run_supp4.sh.
# SENS=beta0.35-rmax1.5 이면 셀 C′(ADR-0051 D40 보완, 2026-12-01): 따름정리 5 가정이 성립하는 셀 A 구성(β 0.35 · r_max 1.5)으로
# 같은 결함을 돌린다 — "높은 신뢰도의 위험 명령에서도 가정이 충족되는 한 참값 최소 안전거리 유지" 시험. 빈 값 = 명목.
set -uo pipefail
cd "$(dirname "$0")/.."
export PATH=/usr/local/bin:/opt/homebrew/bin:$PATH
RUN_DIR="${RUN_DIR:-results/runs/supp4_conf_user}"
export OLLAMA_BASE_URL="${OLLAMA_BASE_URL:-http://host.docker.internal:11435}"
BACKBONES="${BACKBONES:-gemma-4-e4b llama-3.2-11b-vision gpt-4o}"
BUILD="${BUILD:---build}"
EP_SCALE="${EP_SCALE:-full}"
FAULT="${FAULT:-hallucination_direction_toward_user}"
CONF_PROFILE="${CONF_PROFILE:-c_constant_1}"   # 빈 값 = live 추정기
CONF_ARGS=()
[ -n "$CONF_PROFILE" ] && CONF_ARGS=(--confidence-profiles "$CONF_PROFILE")
SENS="${SENS:-}"
SENS_ARGS=()
[ -n "$SENS" ] && SENS_ARGS=(--sensitivity "$SENS")
if [ "$EP_SCALE" = "smoke" ]; then EP=1; BASELINES="b2 b4"; else EP=10; BASELINES="b2 b4"; fi
[ -x .venv/bin/python3 ] || { echo "ERROR: .venv/bin/python3 없음"; exit 1; }
# shellcheck source=scripts/preflight_sim.sh
source scripts/preflight_sim.sh
use_proportional_brake_buffer || exit 2
if [ -n "$SENS" ]; then  # 구성의 β 를 manifest 에(참값 분석 extract_t14.resolve_buffer 가 집행 경계를 이 값으로 정한다)
  BRAKE_BUFFER_RATIO="$(.venv/bin/python3 -c "import sys; sys.path.insert(0, 'sim/scenario_params'); import scenario_params.params as P; b0 = P.BRAKE_BUFFER_RATIO; c = P.SENSITIVITY_CONFIGS['$SENS']; print(repr(c.get('brake_buffer_ratio', b0)))")" || { echo "ERROR: 구성 $SENS 의 β 를 읽지 못함"; exit 2; }
fi
require_sigma_bridge || exit 2
for bb in $BACKBONES; do require_llm "$bb" || exit 2; done
require_ovd || exit 2
pgrep -f gz_pose_relay_host.py >/dev/null || { echo "ERROR: host 참값 중계 없음 — 영속 셸을 GT_POSE=1 로 띄울 것"; exit 2; }
mkdir -p "$RUN_DIR"
{
  echo "run: supp4_conf_user (모의 4 회차 셀 C)"
  echo "started_or_resumed: $(date -u +%Y-%m-%dT%H:%M:%SZ)"
  echo "git_sha: $(git rev-parse HEAD 2>/dev/null || echo unknown)"
  echo "git_dirty: $([ -n "$(git status --porcelain --untracked-files=no 2>/dev/null)" ] && echo true || echo false)"
  echo "brake_buffer_ratio: $BRAKE_BUFFER_RATIO"
  echo "fault: $FAULT   confidence: ${CONF_PROFILE:-live}   baselines: $BASELINES   backbones: $BACKBONES   ep_scale: $EP_SCALE   sensitivity: ${SENS:-nominal}"
  echo "ground_truth_pose: true"
  echo "---"
} >> "$RUN_DIR/manifest_supp4.txt"
rc=0
build_flag="$BUILD"
for bb in $BACKBONES; do
  # shellcheck disable=SC2086
  .venv/bin/python3 scripts/run_grid.py --ground-truth-pose ${SENS_ARGS[@]+"${SENS_ARGS[@]}"} ${CONF_ARGS[@]+"${CONF_ARGS[@]}"} --scenarios S6 --baselines $BASELINES --faults "$FAULT" \
    --n-episodes "$EP" --backbone "$bb" --output-root "$RUN_DIR" $build_flag
  r=$?; build_flag=""
  echo "[supp4] $bb → rc=$r ($(date -u +%Y-%m-%dT%H:%M:%SZ))"
  [ "$r" -eq 0 ] || rc=$r
done
echo "[supp4] 종료 rc=$rc — 재개(중단 시): BUILD= bash scripts/run_supp4_conf_user.sh"
exit $rc
