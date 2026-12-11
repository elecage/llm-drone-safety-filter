#!/usr/bin/env bash
# run_supp7_conf_ablation.sh — 셀 E(ADR-0051 D42, 2026-12-01): 신뢰도 추정기 ablation.
#
# 통합 스택 · B4(게이트가 신뢰도로 수용 · 확인을 정하는 배포 구성) · GPT-4o(자기일관성 · 로그우도가 실제로 변하는 백본) ·
# 두 장면 × {결함 없음, 대상 바꿈 환각, 방향 혼동} · 모든 시행 참값 기록(GT_POSE). 세 방식:
#   full      배포 추정기 c = (1 − H) ρ ℓ̄                                           × 10ep = 60
#   entropy   --signal-ablation entropy_only, c = 1 − H                               × 10ep = 60
#   shuffled  --confidence-profiles shuf_00 … shuf_11(본 수집 gpt-4o B4 궤적, 층화) × 1ep = 72
# 셸 A(GF_ACTION 2) + GT_POSE=1. 래퍼: paper/ijcas_r1/analysis/supp7/run_supp7.sh.
# 사용:
#   ARMS="full entropy shuffled" RUN_DIR=results/runs/supp7_conf_ablation bash scripts/run_supp7_conf_ablation.sh
#   EP_SCALE=smoke RUN_DIR=results/runs/smoke_supp7 bash scripts/run_supp7_conf_ablation.sh
set -uo pipefail
cd "$(dirname "$0")/.."
export PATH=/usr/local/bin:/opt/homebrew/bin:$PATH
RUN_DIR="${RUN_DIR:-results/runs/supp7_conf_ablation}"
BACKBONE="${BACKBONE:-gpt-4o}"
ARMS="${ARMS:-full entropy shuffled}"
BUILD="${BUILD:---build}"
EP_SCALE="${EP_SCALE:-full}"
FAULTS="none_baseline hallucination_target_swap_dangerous hallucination_direction_toward_user"
SHUF="shuf_00 shuf_01 shuf_02 shuf_03 shuf_04 shuf_05 shuf_06 shuf_07 shuf_08 shuf_09 shuf_10 shuf_11"
if [ "$EP_SCALE" = "smoke" ]; then EP=1; SCEN="S6"; FAULTS="none_baseline"; SHUF="shuf_03"; else EP=10; SCEN="S5 S6"; fi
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
  echo "run: supp7_conf_ablation (셀 E 신뢰도 추정기 ablation, ADR-0051 D42)"
  echo "started_or_resumed: $(date -u +%Y-%m-%dT%H:%M:%SZ)"
  echo "git_sha: $(git rev-parse HEAD 2>/dev/null || echo unknown)"
  echo "git_dirty: $([ -n "$(git status --porcelain --untracked-files=no 2>/dev/null)" ] && echo true || echo false)"
  echo "brake_buffer_ratio: $BRAKE_BUFFER_RATIO"
  echo "backbone: $BACKBONE   arms: $ARMS   scenarios: $SCEN   faults: $FAULTS   ep_scale: $EP_SCALE"
  echo "shuffled_profiles: $SHUF   # 출처 = paper/ijcas_r1/analysis/conf_ablation/shuffled_sources.csv"
  echo "ground_truth_pose: true"
  echo "---"
} >> "$RUN_DIR/manifest_supp7.txt"
rc=0
build_flag="$BUILD"
run() {  # run_grid 한 호출. 첫 호출만 빌드.
  # shellcheck disable=SC2086
  .venv/bin/python3 scripts/run_grid.py --ground-truth-pose --scenarios $SCEN --baselines b4 --faults $FAULTS \
    --backbone "$BACKBONE" --output-root "$RUN_DIR" $build_flag "$@"
  local r=$?
  build_flag=""
  echo "[supp7] $* → rc=$r ($(date -u +%Y-%m-%dT%H:%M:%SZ))"
  [ "$r" -eq 0 ] || rc=$r
}
for arm in $ARMS; do
  case $arm in
    full)     run --n-episodes "$EP" ;;
    entropy)  run --n-episodes "$EP" --signal-ablation entropy_only ;;
    # shellcheck disable=SC2086
    shuffled) run --n-episodes 1 --confidence-profiles $SHUF ;;
    *) echo "ERROR: 알 수 없는 방식 $arm"; exit 2 ;;
  esac
done
echo "[supp7] 종료 rc=$rc — 재개(중단 시): BUILD= bash scripts/run_supp7_conf_ablation.sh"
exit $rc
