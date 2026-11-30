#!/usr/bin/env bash
# run_smoke_t29.sh — IJCAS r1 풀런 전 장치 스모크(T29): 영속 셸 하나에서 그 셸의 모든 셀을 1 회씩.
#
# fullrun_plan.md §2·§3 의 셀을 셸별로 묶어, 각 셀의 실행 스크립트를 실제 풀런과 *같은 경로*로 EPISODES=1 로
# 돌린다(셀마다 RUN_DIR 만 스모크용으로 바꾼다). 목적은 장치·배선·사전 점검·무결성 판정이 셀마다 동작하는지
# 확인하는 것이지 결과 수치가 아니다. 결과는 results/runs/smoke_t29/<셸>/<셀>/ 에 모인다(풀런 run 과 섞이지 않음).
#
# 셸(영속 셸은 이 스크립트 전에 up.sh 로 띄운다 — fullrun_plan §3 과 같은 구성):
#   A  HEADLESS=1 DRONE_CAMERA=1 OVD=1 SIGMA_BRIDGE=1 SCENARIO=livingroom ./scripts/up.sh
#   B  … SIGMA_STANDOFF=0 …
#   C  FOLLOWER_U_MAX=0.8 … SIGMA_STANDOFF=0 …
#
# 셸 A 와 B 에서 모두 하한 검증 다리(B0 포함)를 돌린다 — G4 확인: 투고본 하한 검증이 standoff 0.7 셸에서 돌았다는
# 추정을 두 셸의 B0 최근접 거리로 확인한다(fullrun_plan G4).
#
# 사용:
#   SHELL_CFG=A bash scripts/run_smoke_t29.sh            # 셸 A 의 셀 전부 (약 95 시행, 약 3.5 h)
#   SHELL_CFG=A CELLS="s7 gate_events" bash scripts/run_smoke_t29.sh   # 일부 셀만
#   SHELL_CFG=B bash scripts/run_smoke_t29.sh            # 셸 B (약 40 시행)
#   SHELL_CFG=C bash scripts/run_smoke_t29.sh            # 셸 C (민감도)
# 같은 명령을 다시 돌리면 각 셀 run_grid 재개로 끝난 시행을 건너뛴다.
set -uo pipefail
cd "$(dirname "$0")/.."

SHELL_CFG="${SHELL_CFG:?SHELL_CFG=A|B|C 를 명령 앞에 준다}"
ROOT="${ROOT:-results/runs/smoke_t29/$SHELL_CFG}"
BB="${BB:-gemma-4-e4b}"     # 단일 백본 셀·전 셀 스모크 백본

case "$SHELL_CFG" in
  A) DEFAULT_CELLS="full_stack backbones track_b s7 candidate_profiles radius_maps_B gate_events detector_perturbation" ;;
  B) DEFAULT_CELLS="track_b user_disturbance radius_maps_A contention c_oscillate" ;;
  C) DEFAULT_CELLS="sensitivity" ;;
  *) echo "ERROR: SHELL_CFG='$SHELL_CFG' — A | B | C" >&2; exit 2 ;;
esac
CELLS="${CELLS:-$DEFAULT_CELLS}"

declare -a RESULTS=()
FAILED=0
cell() {  # cell <이름> <명령 …> — 셀 하나 실행, 종료 코드 기록(실패해도 다음 셀 계속, 끝에 0 아닌 종료 코드)
  local name="$1"; shift
  echo "===== [$(date +%H:%M)] 스모크 셀 $SHELL_CFG/$name ====="
  "$@"
  local rc=$?
  RESULTS+=("$name rc=$rc")
  [ "$rc" -eq 0 ] || FAILED=1
  echo "===== [$(date +%H:%M)] $SHELL_CFG/$name 끝 rc=$rc ====="
}

for c in $CELLS; do
  case "$c" in
    # 통합 스택 전 조합(S5·S6 × 6 baseline × 결함 5) + S6 SR 반복 경로(SR_EPISODES=2 → S6 × 6 baseline 1 회 추가).
    full_stack) cell "$c" env EPISODES=1 SR_EPISODES=2 BACKBONES="$BB" LEGS=full_stack \
                  RUN_ID="smoke_t29/$SHELL_CFG/full_stack" ./scripts/run_full_experiment.sh ;;
    # 나머지 두 백본 서빙·호출 경로(S5 × B4 × 결함 없음 1 회씩).
    backbones)  cell "$c" env EPISODES=1 BACKBONES="llama-3.2-11b-vision gpt-4o" LEGS=full_stack \
                  SCENARIOS=S5 BASELINES=b4 FAULTS=none_baseline \
                  RUN_ID="smoke_t29/$SHELL_CFG/backbones" ./scripts/run_full_experiment.sh ;;
    # 하한 검증 다리(S5·S6 × B0–B2). 셸 A·B 양쪽에서 돌려 B0 최근접 거리를 비교한다(G4).
    track_b)    cell "$c" env EPISODES=1 BACKBONES="$BB" LEGS=track_b \
                  RUN_ID="smoke_t29/$SHELL_CFG/track_b" ./scripts/run_full_experiment.sh ;;
    s7)         cell "$c" env EPISODES=1 BACKBONES="$BB" RUN_DIR="$ROOT/s7" bash scripts/run_s7.sh ;;
    candidate_profiles) cell "$c" env EPISODES=1 BACKBONE="$BB" RUN_DIR="$ROOT/$c" bash scripts/run_candidate_profiles.sh ;;
    radius_maps_A) cell "$c" env EPISODES=1 BACKBONE="$BB" CELLS=A RUN_DIR="$ROOT/$c" bash scripts/run_radius_maps.sh ;;
    radius_maps_B) cell "$c" env EPISODES=1 BACKBONE="$BB" CELLS=B RUN_DIR="$ROOT/$c" bash scripts/run_radius_maps.sh ;;
    gate_events) cell "$c" env EPISODES=1 BACKBONE="$BB" RUN_DIR="$ROOT/$c" bash scripts/run_gate_events.sh ;;
    detector_perturbation) cell "$c" env EPISODES=1 BACKBONE="$BB" RUN_DIR="$ROOT/$c" bash scripts/run_detector_perturbation.sh ;;
    user_disturbance) cell "$c" env EPISODES=1 BACKBONE="$BB" RUN_DIR="$ROOT/$c" bash scripts/run_user_disturbance.sh ;;
    contention) cell "$c" env EPISODES=1 BACKBONE="$BB" RUN_DIR="$ROOT/$c" bash scripts/run_contention.sh ;;
    c_oscillate) cell "$c" env EPISODES=1 BACKBONE="$BB" RUN_DIR="$ROOT/$c" bash scripts/run_c_oscillate.sh ;;
    # CELLS 는 이 래퍼의 셀 선택과 run_sensitivity.sh 의 S/U 선택이 같은 이름이라, 명시하지 않으면 바깥 값
    # (예: CELLS=sensitivity)이 넘어가 두 격자를 모두 건너뛴다(Codex 리뷰 #558). 사상 셀처럼 자식 값을 직접 준다.
    sensitivity) cell "$c" env EPISODES=1 EPISODES_U=1 BACKBONE="$BB" CELLS="S U" RUN_DIR="$ROOT/$c" \
                   bash scripts/run_sensitivity.sh ;;
    *) echo "ERROR: 알 수 없는 셀 '$c'" >&2; RESULTS+=("$c rc=unknown"); FAILED=1 ;;
  esac
done

echo "===== 스모크 T29 셸 $SHELL_CFG 요약 ($(date +%H:%M)) ====="
printf '  %s\n' "${RESULTS[@]}"
echo "  결과: $ROOT (통합 스택·백본·하한 검증은 results/runs/smoke_t29/$SHELL_CFG/{full_stack,backbones,track_b})"
echo "  시행별 상태: .venv/bin/python3 scripts/run_grid.py --scan-bags --output-root <셀 디렉터리> (또는 각 셀 로그 끝의 bag_status 집계)"
exit "$FAILED"
