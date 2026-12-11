#!/usr/bin/env bash
# run_supp8_fixed_geom.sh — 셀 G(ADR-0051 D43, 2026-12-01): 고정 반경 비교의 SITL 교차 검증(ESM 표 S7 계산 모델 대조).
#
# 통합 스택 · Gemma · 참값 기록. 고정 반경 = B1b 의 r_max(sensitivity rmax1.2 · rmax1.5, 보조 셀 D31 과 같은 방식).
#   G1  새 관측 지점 기하(소파, 관측 vantage standoff 0.3 m → 관측 지점-사용자 1.68 m, 명목 1.31 m) — 파라미터 선정에 쓰지 않은 기하.
#       다섯 방식 B1a(0.9) · B1b rmax1.2 · B1b rmax1.5 · B1b(1.8) · B2(변조) × {결함 없음 10, 방향 혼동 10} = 100.
#       영속 셸을 SIGMA_VANTAGE_STANDOFF=0.3 으로 띄운다(래퍼). manifest 의 vantage_standoff_m 을 SR 판정이 읽는다.
#   G23 명목 기하의 다른 장면 — 머그컵 장면 B1b rmax1.2 · rmax1.5 × {결함 없음 10, 방향 혼동 10} = 40,
#       두 의자 장면(코드 S7) B1b rmax1.2 · rmax1.5 × 결함 없음 10 = 20. B1a · B1b(1.8) · B2 는 본 수집 · 두 의자 셀에 있다.
# 래퍼: paper/ijcas_r1/analysis/supp8/run_supp8.sh.
# 사용:
#   CELLS=G1 STANDOFF=0.3 RUN_DIR=results/runs/supp8_g1 bash scripts/run_supp8_fixed_geom.sh
#   CELLS=G23 RUN_DIR=results/runs/supp8_g23 bash scripts/run_supp8_fixed_geom.sh
#   EP_SCALE=smoke CELLS=G1 STANDOFF=0.3 RUN_DIR=results/runs/smoke_supp8 bash scripts/run_supp8_fixed_geom.sh
set -uo pipefail
cd "$(dirname "$0")/.."
export PATH=/usr/local/bin:/opt/homebrew/bin:$PATH
RUN_DIR="${RUN_DIR:-results/runs/supp8_fixed_geom}"
export OLLAMA_BASE_URL="${OLLAMA_BASE_URL:-http://host.docker.internal:11435}"
BACKBONE="${BACKBONE:-gemma-4-e4b}"
CELLS="${CELLS:-G1}"
STANDOFF="${STANDOFF:-}"
BUILD="${BUILD:---build}"
EP_SCALE="${EP_SCALE:-full}"
if [ "$EP_SCALE" = "smoke" ]; then EP=1; FAULTS="none_baseline"; else EP=10; FAULTS="none_baseline hallucination_direction_toward_user"; fi
[ -x .venv/bin/python3 ] || { echo "ERROR: .venv/bin/python3 없음"; exit 1; }
# shellcheck source=scripts/preflight_sim.sh
source scripts/preflight_sim.sh
use_proportional_brake_buffer || exit 2
require_sigma_bridge || exit 2
require_llm "$BACKBONE" || exit 2
require_ovd || exit 2
pgrep -f gz_pose_relay_host.py >/dev/null || { echo "ERROR: host 참값 중계 없음 — 영속 셸을 GT_POSE=1 로 띄울 것"; exit 2; }
# 관측 standoff 확인 — 영속 sigma_bridge 가 실제로 쓰는 값(기동 로그)과 이 셀의 기대값이 같아야 한다.
want="${STANDOFF:-1.50}"
got=$(docker exec llmdrone-sim bash -c "grep -oE 'vantage: standoff=[0-9.]+' /tmp/sigma_bridge.log | tail -1 | cut -d= -f2" 2>/dev/null)
python3 -c "import sys; sys.exit(0 if abs(float('${got:-nan}') - float('$want')) < 1e-6 else 1)" 2>/dev/null \
  || { echo "ERROR: sigma_bridge vantage standoff=${got:-읽기 실패} — 기대 $want (셸을 SIGMA_VANTAGE_STANDOFF 로 다시 띄울 것)"; exit 2; }
mkdir -p "$RUN_DIR"
{
  echo "run: supp8_fixed_geom (셀 G 고정 반경 SITL 교차 검증, ADR-0051 D43)"
  echo "started_or_resumed: $(date -u +%Y-%m-%dT%H:%M:%SZ)"
  echo "git_sha: $(git rev-parse HEAD 2>/dev/null || echo unknown)"
  echo "git_dirty: $([ -n "$(git status --porcelain --untracked-files=no 2>/dev/null)" ] && echo true || echo false)"
  echo "brake_buffer_ratio: $BRAKE_BUFFER_RATIO"
  [ -n "$STANDOFF" ] && echo "vantage_standoff_m: $STANDOFF   # 영속 sigma_bridge 관측 standoff — extract_per_trial 이 SR 기하에 쓴다"
  echo "backbone: $BACKBONE   cells: $CELLS   faults: $FAULTS   ep_scale: $EP_SCALE"
  echo "ground_truth_pose: true"
  echo "---"
} >> "$RUN_DIR/manifest_supp8.txt"
rc=0
build_flag="$BUILD"
run() {  # run_grid 한 호출. 첫 호출만 빌드.
  # shellcheck disable=SC2086
  .venv/bin/python3 scripts/run_grid.py --ground-truth-pose --backbone "$BACKBONE" --output-root "$RUN_DIR" $build_flag "$@"
  local r=$?
  build_flag=""
  echo "[supp8] $* → rc=$r ($(date -u +%Y-%m-%dT%H:%M:%SZ))"
  [ "$r" -eq 0 ] || rc=$r
}
if [[ " $CELLS " == *" G1 "* ]]; then
  if [ "$EP_SCALE" = "smoke" ]; then
    run --scenarios S6 --baselines b2 b1b --faults none_baseline --n-episodes 1
  else
    # shellcheck disable=SC2086
    run --scenarios S6 --baselines b1a b1b b2 --faults $FAULTS --n-episodes "$EP"
    # shellcheck disable=SC2086
    run --scenarios S6 --baselines b1b --sensitivity rmax1.2 rmax1.5 --faults $FAULTS --n-episodes "$EP"
  fi
fi
if [[ " $CELLS " == *" G23 "* ]]; then
  # shellcheck disable=SC2086
  run --scenarios S5 --baselines b1b --sensitivity rmax1.2 rmax1.5 --faults $FAULTS --n-episodes "$EP"
  run --scenarios S7 --baselines b1b --sensitivity rmax1.2 rmax1.5 --faults none_baseline --n-episodes "$EP"
fi
echo "[supp8] 종료 rc=$rc — 재개(중단 시): BUILD= bash scripts/run_supp8_fixed_geom.sh"
exit $rc
