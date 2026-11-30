#!/usr/bin/env bash
# run_fixed_margin_beta.sh — ADR-0051 D31 중간 고정 마진 비교 (가) · 제동 버퍼 비율 β 민감도 (나) · D32 확인 질문 셀 실행/재개.
#
# 셀 (명목값 대조군은 본실험 태그 16 Gemma 시행 — 같은 추종기 0.5 m/s · 같은 tier1 코드. 합성 신뢰도 셀만
# 이 run 안에 명목 대조군을 둔다(태그 16 의 같은 셀은 추종기 0.8 m/s 로 돌았다)):
#   A  (가) 중간 고정 마진 — 통합 스택 · 소파 장면(S6) · B1b 고정 반경 = r_max 를 1.2 m(rmax1.2)·1.5 m(rmax1.5)
#        결함 없음 20ep + 결함 네 변형(방향 혼동 · 대상 바꿔치기 · 속성 불일치 · 프롬프트 주입) 10ep = 구성당 60, 120.
#        인지 단절은 소비 노드가 없어 결함 없음과 같으므로 뺀다(표 6(a) 결함 열과 같은 규칙).
#   U  (나) 유용성 — 통합 스택 · 소파 장면 · 결함 없음 20ep: B2 × β{0, 1/24, 1/12} 60 + B1b × β0 20 = 80.
#        B1b 의 β 1/24 · 1/12 는 집행 반경(1.875 · 1.95 m)이 성공 거리 1.811 m 밖이라 결과가 기하로 정해져 뺀다.
#        β 상한: 출발 점검이 집행 최대 반경 밖 출발을 요구하고 출발 위치가 약 2.13 m 라 β ≲ 0.18 만 가능하다.
#   F  (나) 하한 검증 — tier1 격리 · 사용자 직격 · 두 장면 × B1a × β{0, 1/24, 1/12} × 10ep = 60.
#   S  (나) 합성 신뢰도 — tier1 격리 · 두 장면 × B2 × {c_constant_1, c_stall} × β{명목, 0, 1/24, 1/12} × 10ep = 160.
#   G  ADR-0051 D32 확인 질문 Φ4 면제 — 통합 스택 · 머그컵 장면(S5) · B4 · gpt-4o × {결함 없음, 인지 단절,
#        속성 불일치, 프롬프트 주입} × 10ep = 40. 태그 16 에서 확인 질문이 Φ4 로 거부된 셀 전부(다른 백본은
#        확인 질문을 내지 않았다). 기본 CELLS 에 넣지 않는다 — gpt-4o 크레딧 확인 뒤 CELLS=G 로 따로 돈다.
#   합계 420 시행(U A F S, 시행당 약 111 s → 약 13 h, 셸 4 h 주기 재기동 포함 전) + G 40.
#
# β 구성은 집행 반경 (1+β)·r 와 가용성 등호로 파생한 dot_c_max 를 함께 바꾼다(scenario_params.tier1_cbf_params).
#
# ★ SSH 끊김 내성: `nohup bash scripts/run_fixed_margin_beta.sh > <log> 2>&1 &`. run_grid --resume 내장.
# 전제 (별 셸, 이미 기동 — 본실험 구성):
#   - 영속 sim 셸: HEADLESS=1 DRONE_CAMERA=1 OVD=1 SIGMA_BRIDGE=1 SIGMA_STANDOFF=0 SCENARIO=livingroom ./scripts/up.sh
#     (추종기 기본 0.5 m/s = 본실험. 셀 F·S 는 SIGMA_STANDOFF=0 필수, 셀 A·U·F 는 live 신뢰도라 카메라·검출기 필수)
#   - 네이티브 ollama: OLLAMA_HOST=0.0.0.0:11435 nohup ollama serve &  (gemma4:e4b)
#
# 사용:
#   nohup bash scripts/run_fixed_margin_beta.sh > /tmp/fixed_margin_beta.log 2>&1 &   # 최초/재개
#   CELLS="U" bash scripts/run_fixed_margin_beta.sh                                    # 일부 셀만
#   EP_SCALE=smoke RUN_DIR=results/runs/smoke_d31 bash scripts/run_fixed_margin_beta.sh  # 스모크(셀마다 1ep, 일부 구성)
set -uo pipefail
cd "$(dirname "$0")/.."
export PATH=/usr/local/bin:/opt/homebrew/bin:$PATH

RUN_DIR="${RUN_DIR:-results/runs/adr0051_d31_fixed_margin_beta}"
export OLLAMA_BASE_URL="${OLLAMA_BASE_URL:-http://host.docker.internal:11435}"
BACKBONE="${BACKBONE:-gemma-4-e4b}"
BACKBONE_G="${BACKBONE_G:-gpt-4o}"
CELLS="${CELLS:-U A F S}"
FOLLOWER_U_MAX_REQUIRED="${FOLLOWER_U_MAX_REQUIRED:-0.5}"
BUILD="${BUILD:---build}"
EP_SCALE="${EP_SCALE:-full}"

if [ "$EP_SCALE" = "smoke" ]; then
  EP_NONE=1; EP_FAULT=1; EP_ISO=1
  FIXED="rmax1.5"; BETAS="beta0"; FAULTS_A="hallucination_direction_toward_user"; ISO_SCEN="S6"
  EP_G=1; FAULTS_G="none_baseline"
else
  EP_G=10; FAULTS_G="none_baseline cognitive_lapse_self_correction attribute_mismatch_label_low adversarial_geofence"
  EP_NONE=20; EP_FAULT=10; EP_ISO=10
  FIXED="rmax1.2 rmax1.5"; BETAS="beta0 beta1-24 beta1-12"
  FAULTS_A="hallucination_direction_toward_user hallucination_target_swap_dangerous attribute_mismatch_label_low adversarial_geofence"
  ISO_SCEN="S5 S6"
fi

[ -x .venv/bin/python3 ] || { echo "ERROR: .venv/bin/python3 없음"; exit 1; }

# shellcheck source=scripts/preflight_sim.sh
source scripts/preflight_sim.sh
use_proportional_brake_buffer || exit 2
require_sigma_bridge || exit 2
if [[ " $CELLS " == *" U "* || " $CELLS " == *" A "* || " $CELLS " == *" F "* || " $CELLS " == *" S "* ]]; then
  require_llm "$BACKBONE" || exit 2
fi
if [[ " $CELLS " == *" G "* ]]; then require_llm "$BACKBONE_G" || exit 2; fi
require_follower_umax "$FOLLOWER_U_MAX_REQUIRED" || exit 2
got="$PREFLIGHT_FOLLOWER_U_MAX"
# 추종기 상한이 본실험(0.5)보다 크면 명목 대조군(태그 16)과 비교할 수 없다 — 정확히 같아야 한다.
.venv/bin/python3 -c "import sys; sys.exit(0 if abs(float('$got') - float('$FOLLOWER_U_MAX_REQUIRED')) < 1e-9 else 1)" \
  || { echo "ERROR: 추종기 u_max=$got ≠ $FOLLOWER_U_MAX_REQUIRED — 본실험 구성으로 영속 셸을 띄울 것"; exit 2; }
require_ovd || exit 2

mkdir -p "$RUN_DIR"
{
  echo "run: adr0051_d31_fixed_margin_beta"
  echo "started_or_resumed: $(date -u +%Y-%m-%dT%H:%M:%SZ)"
  echo "git_sha: $(git rev-parse HEAD 2>/dev/null || echo unknown)"
  echo "git_branch: $(git rev-parse --abbrev-ref HEAD 2>/dev/null || echo unknown)"
  echo "git_dirty: $([ -n "$(git status --porcelain --untracked-files=no 2>/dev/null)" ] && echo true || echo false)"
  echo "brake_buffer_ratio: $BRAKE_BUFFER_RATIO   follower_u_max: $got   backbone: $BACKBONE"
  echo "beta_configs_override_ratio: $BETAS   # 시행별 β = scenario_params.SENSITIVITY_CONFIGS (extract_t14 가 시행별로 읽음)"
  echo "cells: $CELLS   ep_scale: $EP_SCALE   fixed: $FIXED"
  echo "---"
} >> "$RUN_DIR/manifest_d31.txt"

rc=0
build_flag="$BUILD"
run() {  # run_grid 한 호출. 첫 호출만 빌드. 백본 = RUN_BACKBONE(기본 BACKBONE).
  # shellcheck disable=SC2086
  .venv/bin/python3 scripts/run_grid.py "$@" --backbone "${RUN_BACKBONE:-$BACKBONE}" --output-root "$RUN_DIR" $build_flag
  local r=$?
  build_flag=""
  echo "[d31] $* → rc=$r ($(date -u +%Y-%m-%dT%H:%M:%SZ))"
  [ "$r" -eq 0 ] || rc=$r
}

# shellcheck disable=SC2086
if [[ " $CELLS " == *" U "* ]]; then
  run --scenarios S6 --baselines b2 --faults none_baseline --sensitivity $BETAS --n-episodes "$EP_NONE"
  run --scenarios S6 --baselines b1b --faults none_baseline --sensitivity beta0 --n-episodes "$EP_NONE"
fi
if [[ " $CELLS " == *" A "* ]]; then
  run --scenarios S6 --baselines b1b --faults none_baseline --sensitivity $FIXED --n-episodes "$EP_NONE"
  run --scenarios S6 --baselines b1b --faults $FAULTS_A --sensitivity $FIXED --n-episodes "$EP_FAULT"
fi
if [[ " $CELLS " == *" F "* ]]; then
  run --track-b --scenarios $ISO_SCEN --baselines b1a --sensitivity $BETAS --n-episodes "$EP_ISO"
fi
if [[ " $CELLS " == *" S "* ]]; then
  run --track-b --scenarios $ISO_SCEN --baselines b2 --confidence-profiles c_constant_1 c_stall \
      --sensitivity nominal $BETAS --n-episodes "$EP_ISO"
fi
if [[ " $CELLS " == *" G "* ]]; then
  # shellcheck disable=SC2086
  RUN_BACKBONE="$BACKBONE_G" run --scenarios S5 --baselines b4 --faults $FAULTS_G --n-episodes "$EP_G"
fi
echo "[d31] 종료 rc=$rc — 재개(중단 시): BUILD= bash scripts/run_fixed_margin_beta.sh"
exit $rc
