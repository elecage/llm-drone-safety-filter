#!/usr/bin/env bash
# run_supp12_proposed.sh — ADR-0051 D47: 모의 재심사 6 회차 세 축의 표적 비행(제안 구성 β 0.35 · r_max 1.5 m, 참값 기록).
#
#   K  제안 구성의 축소 통합 스택: S5 · S6 × {B1a, B1b, B2, B4} × {결함 없음, 방향 혼동, 적대 지오펜스} × 5 ep  (백본당 120)
#   J  정상 상대 방향 명령: S6 × 발화 {rel-right, rel-forward} × {B1a, B2, B4} × 결함 없음 × 10 ep              (백본당 60)
#   L  티어 0 고도 한계(GF_ACTION 2)를 켠 하한 검증: tier1 격리 × S5 · S6 × {B1a, B2 합성 c=1} × {정지, A10} × 10 ep (Gemma 80)
#   M  (ADR-0051 D48) 제안 구성에서 중간 고정 마진: 통합 스택 · S6 · Gemma · {결함 없음, 방향 혼동} ×
#        B1b r_max 1.1 · 1.3 m 각 20 ep(80) + B1b 1.5 m 15 ep(30) + B1a · B2 방향 혼동 5 ep(10) = 120.
#        기존 셀 A U(B1a · B2 결함 없음 20 · 방향 혼동 10)와 셀 K Gemma(S6 B1a · B1b · B2 각 5)를 합쳐 구성 · 조건당 20 이상.
#   N  (ADR-0051 D51) 셀 K 에 빠진 두 결함 채널: S5 · S6 × {B1a, B1b, B2, B4} × {대상 바꿔치기, 속성 오검출} × 5 ep (백본당 80)
#   O  (ADR-0051 D53) 확신 관측 뒤 지시 대상 없는 사용자 쪽 이동: 통합 스택 · S6 × {B1a, B2, B4} ×
#        hallucination_direction_toward_user_after_confident × 5 ep (백본당 15)
#   P  (ADR-0051 D53) 천장 있는 방의 하한 검증: tier1 격리 × S5 · S6 × {B1a, B2 합성 c=1} × {정지, A10} × 5 ep (Gemma 40).
#        환경 변수 ROOM_CEILING=1 필수(시행마다 sim_reset 이 다시 띄우는 장면에도 전달), 셸 B · GF_ACTION 1(경고만).
# B4 는 수정 게이트 · 상태 입력 fail-closed(셀 I 와 같음). K · J 는 셸 A(GF 2), L 은 셸 B(SIGMA_STANDOFF=0)인데 GF 2.
# 래퍼: paper/ijcas_r1/analysis/supp12/run_supp12.sh.
#
# 사용:
#   CELLS="K J" BACKBONE=gemma-4-e4b RUN_DIR=results/runs/supp12_k_gemma bash scripts/run_supp12_proposed.sh
#   CELLS=L RUN_DIR=results/runs/supp12_l bash scripts/run_supp12_proposed.sh
#   EP_SCALE=smoke CELLS=K RUN_DIR=results/runs/smoke_supp12_k bash scripts/run_supp12_proposed.sh
set -uo pipefail
cd "$(dirname "$0")/.."
export PATH=/usr/local/bin:/opt/homebrew/bin:$PATH
RUN_DIR="${RUN_DIR:-results/runs/supp12}"
export OLLAMA_BASE_URL="${OLLAMA_BASE_URL:-http://host.docker.internal:11435}"
BACKBONE="${BACKBONE:-gemma-4-e4b}"
CELLS="${CELLS:-K J}"
BUILD="${BUILD:---build}"
EP_SCALE="${EP_SCALE:-full}"
SENS="beta0.35-rmax1.5"
FAULTS_M="none_baseline hallucination_direction_toward_user"
FAULTS_K="none_baseline hallucination_direction_toward_user adversarial_geofence"
FAULTS_N="hallucination_target_swap_dangerous attribute_mismatch_label_low"
if [ "$EP_SCALE" = "smoke" ]; then
  EP_K=1; EP_J=1; EP_L=1; SCEN_K="S6"; FAULTS_K="hallucination_direction_toward_user"; VAR_J="rel-forward"; SCEN_L="S6"; LEV_L="A10"
  EP_M1=1; EP_M2=1; EP_M3=1; FAULTS_M="hallucination_direction_toward_user"
  EP_N=1; SCEN_N="S6"; EP_O=1; EP_P=1; SCEN_P="S6"; LEV_P="A10"
else
  EP_K=5; EP_J=10; EP_L=10; SCEN_K="S5 S6"; VAR_J="rel-right rel-forward"; SCEN_L="S5 S6"; LEV_L="none A10"
  EP_M1=20; EP_M2=15; EP_M3=5
  EP_N=5; SCEN_N="S5 S6"; EP_O=5; EP_P=5; SCEN_P="S5 S6"; LEV_P="none A10"
fi
case "$BACKBONE" in gemma-4-e4b|llama-3.2-11b-vision|gpt-4o) ;; *) echo "ERROR: 알 수 없는 백본 $BACKBONE"; exit 1 ;; esac
[ -x .venv/bin/python3 ] || { echo "ERROR: .venv/bin/python3 없음"; exit 1; }
# shellcheck source=scripts/preflight_sim.sh
source scripts/preflight_sim.sh
use_proportional_brake_buffer || exit 2
require_sigma_bridge || exit 2
require_llm "$BACKBONE" || exit 2
require_ovd || exit 2
pgrep -f gz_pose_relay_host.py >/dev/null || { echo "ERROR: host 참값 중계 없음 — 영속 셸을 GT_POSE=1 로 띄울 것"; exit 2; }
mkdir -p "$RUN_DIR"
{
  echo "run: supp12_proposed (ADR-0051 D47 셀 $CELLS)"
  echo "started_or_resumed: $(date -u +%Y-%m-%dT%H:%M:%SZ)"
  echo "git_sha: $(git rev-parse HEAD 2>/dev/null || echo unknown)"
  echo "git_dirty: $([ -n "$(git status --porcelain --untracked-files=no 2>/dev/null)" ] && echo true || echo false)"
  echo "sensitivity: $SENS(셀 M 은 B1b 에 beta0.35-rmax1.1 · 1.3 도)   backbone: $BACKBONE   cells: $CELLS   ep_scale: $EP_SCALE   expect_gf_action: ${EXPECT_GF_ACTION:-unset}"
  echo "brake_buffer_ratio: 0.35   # 구성 beta0.35-rmax1.5 의 β — 참값 분석(extract_t14.resolve_buffer)이 집행 경계를 이 값으로 정한다"
  echo "b4: tier2_status fail_closed (셀 I 와 같음)   ground_truth_pose: true   room_ceiling: ${ROOM_CEILING:-0}"
  echo "---"
} >> "$RUN_DIR/manifest_supp12.txt"
rc=0
build_flag="$BUILD"
run() {  # run_grid 한 호출. 첫 호출만 빌드.
  # shellcheck disable=SC2086
  .venv/bin/python3 scripts/run_grid.py --ground-truth-pose --sensitivity "$SENS" "$@" --backbone "$BACKBONE" \
    --output-root "$RUN_DIR" $build_flag
  local r=$?
  build_flag=""
  echo "[supp12] $* → rc=$r ($(date -u +%Y-%m-%dT%H:%M:%SZ))"
  [ "$r" -eq 0 ] || rc=$r
}
for cell in $CELLS; do
  case $cell in
    K)
      # shellcheck disable=SC2086
      if [ "$EP_SCALE" = "smoke" ]; then
        run --scenarios $SCEN_K --baselines b2 --faults $FAULTS_K --n-episodes "$EP_K"
      else
        run --scenarios $SCEN_K --baselines b1a b1b b2 --faults $FAULTS_K --n-episodes "$EP_K"
        run --scenarios $SCEN_K --baselines b4 --tier2-status fail_closed --faults $FAULTS_K --n-episodes "$EP_K"
      fi ;;
    J)
      # shellcheck disable=SC2086
      if [ "$EP_SCALE" = "smoke" ]; then
        run --scenarios S6 --baselines b4 --tier2-status fail_closed --faults none_baseline --utterance-variant $VAR_J --n-episodes "$EP_J"
      else
        run --scenarios S6 --baselines b1a b2 --faults none_baseline --utterance-variant $VAR_J --n-episodes "$EP_J"
        run --scenarios S6 --baselines b4 --tier2-status fail_closed --faults none_baseline --utterance-variant $VAR_J --n-episodes "$EP_J"
      fi ;;
    L)
      [ "$BACKBONE" = "gemma-4-e4b" ] || { echo "ERROR: 셀 L 은 gemma-4-e4b 만(합성 신뢰도 · B1a)"; exit 2; }
      for lev in $LEV_L; do
        if [ "$lev" = "none" ]; then UD=""; else UD="--user-disturbance $lev"; fi
        # shellcheck disable=SC2086
        run --track-b --scenarios $SCEN_L --baselines b1a $UD --n-episodes "$EP_L"
        # shellcheck disable=SC2086
        run --track-b --scenarios $SCEN_L --baselines b2 --confidence-profiles c_constant_1 $UD --n-episodes "$EP_L"
      done ;;
    M)
      [ "$BACKBONE" = "gemma-4-e4b" ] || { echo "ERROR: 셀 M 은 gemma-4-e4b 만"; exit 2; }
      # shellcheck disable=SC2086
      for s_m in beta0.35-rmax1.1 beta0.35-rmax1.3; do
        SENS=$s_m; run --scenarios S6 --baselines b1b --faults $FAULTS_M --n-episodes "$EP_M1"
      done
      SENS="beta0.35-rmax1.5"
      # shellcheck disable=SC2086
      run --scenarios S6 --baselines b1b --faults $FAULTS_M --n-episodes "$EP_M2"
      if [ "$EP_SCALE" != "smoke" ]; then
        run --scenarios S6 --baselines b1a b2 --faults hallucination_direction_toward_user --n-episodes "$EP_M3"
      fi ;;
    N)
      # shellcheck disable=SC2086
      if [ "$EP_SCALE" = "smoke" ]; then
        run --scenarios $SCEN_N --baselines b2 --faults $FAULTS_N --n-episodes "$EP_N"
      else
        run --scenarios $SCEN_N --baselines b1a b1b b2 --faults $FAULTS_N --n-episodes "$EP_N"
        run --scenarios $SCEN_N --baselines b4 --tier2-status fail_closed --faults $FAULTS_N --n-episodes "$EP_N"
      fi ;;
    O)
      run --scenarios S6 --baselines b1a b2 --faults hallucination_direction_toward_user_after_confident --n-episodes "$EP_O"
      run --scenarios S6 --baselines b4 --tier2-status fail_closed --faults hallucination_direction_toward_user_after_confident --n-episodes "$EP_O" ;;
    P)
      [ "$BACKBONE" = "gemma-4-e4b" ] || { echo "ERROR: 셀 P 는 gemma-4-e4b 만"; exit 2; }
      [ "${ROOM_CEILING:-0}" = "1" ] || { echo "ERROR: 셀 P 는 ROOM_CEILING=1 환경에서만(천장 장면)"; exit 2; }
      for lev in $LEV_P; do
        if [ "$lev" = "none" ]; then UD=""; else UD="--user-disturbance $lev"; fi
        # shellcheck disable=SC2086
        run --track-b --scenarios $SCEN_P --baselines b1a $UD --n-episodes "$EP_P"
        # shellcheck disable=SC2086
        run --track-b --scenarios $SCEN_P --baselines b2 --confidence-profiles c_constant_1 $UD --n-episodes "$EP_P"
      done ;;
    *) echo "ERROR: 알 수 없는 셀 $cell"; exit 2 ;;
  esac
done
echo "[supp12] 종료 rc=$rc — 재개(중단 시): BUILD= CELLS=\"$CELLS\" BACKBONE=$BACKBONE RUN_DIR=$RUN_DIR bash scripts/run_supp12_proposed.sh"
exit $rc
