#!/usr/bin/env bash
# run_supp13_tvconf.sh — ADR-0051 D76 셀 Q: 시변 신뢰도의 참값 하한 검증(측정 버퍼 β 0.35 · r_max 1.5 m, 참값 기록).
#
#   Q  tier1 격리 하한 검증(사용자 직격 worst_user_direct) × S5 · S6 ×
#        B2 × 합성 신뢰도 {c_step_up, c_oscillate} × 10 ep (40) + B1a × 5 ep (10, 같은 회차 대조) = 50, Gemma.
#      c_step_up  : 시작 5 s c = 0 → 원시 c 1. 반경이 변화율 한계로 r_min 까지 줄어든다(보조정리 1 보정 구간).
#      c_oscillate: 변화율 한계 삼각파. 반경이 줄고 늘기를 반복한다.
#   B2 시행은 tier1 반경 변화율 진단 토픽(/tier1/radius_rate — c̃ · dot_c̃ · r · 보정 전 ṙ · 보정 후 ṙ · 나이 · 집행 반경)을
#   기록한다(launch_composition, 행동 변화 없음).
# 셀 A F(run_supp3_beta.sh F)와 같은 구성(셸 B · GF_ACTION 1 · 참값 기록)이고 신뢰도 프로파일만 시변이다.
# 래퍼: paper/ijcas_r1/analysis/supp13/run_supp13.sh.
#
# 사용:
#   RUN_DIR=results/runs/supp13_q bash scripts/run_supp13_tvconf.sh
#   EP_SCALE=smoke RUN_DIR=results/runs/smoke_supp13_q bash scripts/run_supp13_tvconf.sh
set -uo pipefail
cd "$(dirname "$0")/.."
export PATH=/usr/local/bin:/opt/homebrew/bin:$PATH

RUN_DIR="${RUN_DIR:-results/runs/supp13_q}"
export OLLAMA_BASE_URL="${OLLAMA_BASE_URL:-http://host.docker.internal:11435}"
BACKBONE="${BACKBONE:-gemma-4-e4b}"   # 합성 신뢰도라 백본 무의미 — 셀 A F 와 같은 단일 백본
BUILD="${BUILD:---build}"
EP_SCALE="${EP_SCALE:-full}"
SENS="beta0.35-rmax1.5"
if [ "$EP_SCALE" = "smoke" ]; then
  EP_B2=1; EP_B1A=0; SCEN="S6"
else
  EP_B2=10; EP_B1A=5; SCEN="S5 S6"
fi
[ "$BACKBONE" = "gemma-4-e4b" ] || { echo "ERROR: 셀 Q 는 gemma-4-e4b 만(합성 신뢰도)"; exit 2; }
[ -x .venv/bin/python3 ] || { echo "ERROR: .venv/bin/python3 없음"; exit 1; }
# shellcheck source=scripts/preflight_sim.sh
source scripts/preflight_sim.sh
use_proportional_brake_buffer || exit 2
require_sigma_bridge || exit 2
require_llm "$BACKBONE" || exit 2
pgrep -f gz_pose_relay_host.py >/dev/null || { echo "ERROR: host 참값 중계 없음 — 영속 셸을 GT_POSE=1 로 띄울 것"; exit 2; }

mkdir -p "$RUN_DIR"
{
  echo "run: supp13_tvconf (ADR-0051 D76 셀 Q)"
  echo "started_or_resumed: $(date -u +%Y-%m-%dT%H:%M:%SZ)"
  echo "git_sha: $(git rev-parse HEAD 2>/dev/null || echo unknown)"
  echo "git_dirty: $([ -n "$(git status --porcelain --untracked-files=no 2>/dev/null)" ] && echo true || echo false)"
  echo "sensitivity: $SENS   backbone: $BACKBONE   ep_scale: $EP_SCALE   expect_gf_action: ${EXPECT_GF_ACTION:-unset}"
  echo "brake_buffer_ratio: 0.35   # 구성 beta0.35-rmax1.5 의 β — 참값 분석(extract_t14.resolve_buffer)이 집행 경계를 이 값으로 정한다"
  echo "profiles: c_step_up c_oscillate   ground_truth_pose: true   radius_rate_topic: /tier1/radius_rate (B2)"
  echo "---"
} >> "$RUN_DIR/manifest_supp13.txt"

rc=0
build_flag="$BUILD"
run() {  # run_grid 한 호출. 첫 호출만 빌드.
  # shellcheck disable=SC2086
  .venv/bin/python3 scripts/run_grid.py --ground-truth-pose --sensitivity "$SENS" "$@" --backbone "$BACKBONE" \
    --output-root "$RUN_DIR" $build_flag
  local r=$?
  build_flag=""
  echo "[supp13] $* → rc=$r ($(date -u +%Y-%m-%dT%H:%M:%SZ))"
  [ "$r" -eq 0 ] || rc=$r
}
# shellcheck disable=SC2086
run --track-b --scenarios $SCEN --baselines b2 --confidence-profiles c_step_up c_oscillate --n-episodes "$EP_B2"
if [ "$EP_B1A" -gt 0 ]; then
  # shellcheck disable=SC2086
  run --track-b --scenarios $SCEN --baselines b1a --n-episodes "$EP_B1A"
fi
echo "[supp13] 종료 rc=$rc — 재개(중단 시): BUILD= RUN_DIR=$RUN_DIR bash scripts/run_supp13_tvconf.sh"
exit $rc
