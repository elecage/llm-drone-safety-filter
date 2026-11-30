#!/usr/bin/env bash
# run_full_experiment.sh — 실험을 돌리는 *유일한* 진입점 (실행 + 분석 일원화).
#
# ★★ 이 스크립트 하나로만 실험을 돌린다. 새 실행 스크립트를 만들거나, run_grid 를
#    손으로 체이닝하거나, ad-hoc bash 로 격자를 돌리지 말 것. 변형(에피소드·모델·
#    범위)은 전부 *파라미터*로 — 그래야 적은-ep 검증이 본런과 *동일 코드 경로*가 되어
#    검증 의미가 산다. (배경: 실행 스크립트 난립 + 결과 데이터 섞임으로 반복된 헛수고 —
#    [[one-experiment-script-and-run-dirs]]. ADR-0041.)
#
# 무엇을 보장하나:
#   1. 단일 진입점·양 다리 — 통합 스택 격자 + 하한 검증(Track B)을 한 번에(반쪽 실행 불가).
#   2. 격리된 run 디렉터리 — results/runs/<날짜시각>__<tag>/ 하나에 *그 run 의 모든 것*.
#      옛 데이터와 섞일 수 없음(provenance·무결성).
#   3. manifest.yaml 자동 기록 — git SHA·dirty·브랜치·파라미터·시각 → 재현·추적.
#   4. 실행+분석 일원화 — 끝나면 집계(metrics_aggregator)를 *같은 run 디렉터리*에 자동 산출.
#
# 사용 (모든 변형 = 파라미터):
#   ./scripts/run_full_experiment.sh                              # 본 풀런(3백본 × 10ep)
#   EPISODES=2 BACKBONES="gemma-4-e4b llama-3.2-11b-vision" \
#     RUN_TAG=smoke ./scripts/run_full_experiment.sh             # 적은-ep 검증(동일 경로)
#   DRY_RUN=1 ./scripts/run_full_experiment.sh                    # 계획만
#   SCENARIOS="S5 S6" LEGS=full_stack BASELINES=b4 FAULTS=adversarial_geofence \
#     RUN_TAG=adr0049_b4adv ./scripts/run_full_experiment.sh      # 표적 재수집(ADR-0049 D5)
#   BACKBONES=gemma-4-e4b CONFIDENCE_PROFILES="c_constant_1 c_constant_mid c_stall" \
#     RUN_TAG=adr0050_isolation ./scripts/run_full_experiment.sh  # 합성 신뢰도 격리(ADR-0050 D7)
#     # ↳ 하한 검증(Track B) 다리를 프로파일별로 확장. 신뢰도가 합성이라 백본 축 무의미
#     #   → 단일 백본으로 실행(ADR-0050 D1 "단일 구성"). live 통합 스택 다리는 불변.
#
# 분석은 *항상 특정 run 디렉터리*를 가리킨다 (results/ 통째 읽기 금지):
#   결과·집계 = results/runs/<RUN_ID>/  (실행 끝에 경로 출력).
#
# 전제 (1회, 별 터미널) — 영속 셸:
#   HEADLESS=1 DRONE_CAMERA=1 OVD=1 SIGMA_BRIDGE=1 SCENARIO=livingroom ./scripts/up.sh
set -uo pipefail
cd "$(dirname "$0")/.."

BACKBONES="${BACKBONES:-gemma-4-e4b llama-3.2-11b-vision gpt-4o}"
EPISODES="${EPISODES:-10}"
SCENARIOS="${SCENARIOS:-S5 S6}"      # 부분 재수집(예: ADR-0039 D6 셀 무효화) 시 "S5"
BASELINES="${BASELINES:-}"           # 부분 재수집 시 예: "b4" (빈값 = 컨테이너 전체 6종)
FAULTS="${FAULTS:-}"                 # 부분 재수집 시 예: "adversarial_geofence" (빈값 = 전체 5종)
LEGS="${LEGS:-both}"                 # both | full_stack | track_b — 다리마다 영속 셸이 다르면 나눠 돌린다
                                     # (통합 스택 = standoff 기본, 하한 검증 = SIGMA_STANDOFF=0, ADR-0051 G4).
                                     # 나눠 돌릴 때는 RUN_ID 를 같게 줘 한 run 디렉터리에 모은다.
SR_EPISODES="${SR_EPISODES:-0}"      # >EPISODES 이면 통합 스택 다리 뒤 S6 × 결함 없음 × 전 baseline 을
                                     # 이 에피소드 수까지 이어 돈다(재개가 기존 ep 를 건너뜀 — ADR-0051 G1, R2-5).
CONFIDENCE_PROFILES="${CONFIDENCE_PROFILES:-}"  # 빈값=live(현행). 지정 시 하한 검증(Track B)
                                     # 다리를 합성 신뢰도 프로파일로 확장(ADR-0050 D7 격리).
RUN_TAG="${RUN_TAG:-}"
CONTAINER="${CONTAINER_NAME:-llmdrone-sim}"
DRY_RUN="${DRY_RUN:-0}"
export OLLAMA_BASE_URL="${OLLAMA_BASE_URL:-http://host.docker.internal:11435}"
# 제동 버퍼 (ADR-0051 D25 반경 비례, 전 baseline 공통 — preflight 의 use_proportional_brake_buffer). 종전 고정 δ 시절 이 진입점만 빠져 풀런 1a
# (2026-10-25)가 δ = 0 으로 돈 적이 있다(점검 1 발견). 이제 버퍼는 tier1 이 scenario_params 에서 직접 읽는다.
export TRIAL_LOG_DIR="${TRIAL_LOG_DIR:-/tmp/llmdrone_trial_log}"

err() { echo "[full-exp] ERROR: $*" >&2; exit 1; }

# 매개변수는 모두 환경변수로 받는다(명령 *앞*). 위치 인자로 주면(`run_full_experiment.sh LEGS=track_b`) 조용히
# 무시되고 기본값으로 돈다 — 다리 분할(ADR-0051 G4)이 깨져 하한 검증이 엉뚱한 셸에서 수행된다(Codex 리뷰 #543).
[ $# -eq 0 ] || err "위치 인자 '$*' 는 받지 않는다 — 환경변수로 명령 앞에: 예) LEGS=track_b RUN_ID=<id> ./scripts/run_full_experiment.sh"

case "$LEGS" in both|full_stack|track_b) ;; *) err "LEGS='$LEGS' 무효 — both | full_stack | track_b";; esac
[ "$SR_EPISODES" -eq 0 ] 2>/dev/null || [ "$SR_EPISODES" -gt "$EPISODES" ] 2>/dev/null \
  || err "SR_EPISODES='$SR_EPISODES' — 0(끄기) 또는 EPISODES($EPISODES) 보다 커야 한다"
[ -x .venv/bin/python3 ] || err ".venv/bin/python3 없음 — anaconda python 금지([[ops-anaconda-python-poisons-gz-dlopen]])."

# run 디렉터리 (격리·provenance). 날짜시각 + tag. tag 미지정 시 ep+백본 약식.
_n_bb=$(echo $BACKBONES | wc -w | tr -d ' ')
[ -z "$RUN_TAG" ] && RUN_TAG="${EPISODES}ep_${_n_bb}bb"
RUN_ID="${RUN_ID:-$(date +%Y%m%dT%H%M)__${RUN_TAG}}"   # 지정 시 그 run 에 이어 쓴다(다리 분할 실행)
RUN_DIR="results/runs/${RUN_ID}"

# 백본 → ollama 모델 (edge 만).
ollama_model() {
  case "$1" in
    gemma-4-e4b) echo 'gemma4:e4b' ;;
    llama-3.2-11b-vision) echo 'llama3.2-vision:11b' ;;
    *) echo '' ;;
  esac
}
# 저장소 .env 의 LLM 키를 채운다(이미 있으면 유지) — gpt-4o 점검이 run_grid 보다 먼저 돌기 때문(Codex 리뷰 #544).
# shellcheck source=scripts/preflight_sim.sh
source scripts/preflight_sim.sh
use_proportional_brake_buffer || exit 2
load_llm_env
# 백엔드 프리플라이트 — 실제 추론 가능 fail-fast (edge=ollama chat 200, cloud=API 키).
preflight() {
  local bb="$1" model code
  model="$(ollama_model "$bb")"
  if [ -n "$model" ]; then
    code="$(docker exec "$CONTAINER" bash -lc \
      "curl -s -o /dev/null -w '%{http_code}' -X POST '${OLLAMA_BASE_URL%/}/api/chat' \
       -d '{\"model\":\"$model\",\"messages\":[{\"role\":\"user\",\"content\":\"hi\"}],\"stream\":false}'" \
      2>/dev/null)"
    [ "$code" = "200" ] || err "ollama '$model' chat $code (≠200) — host 네이티브 :11435 기동·모델 확인 ([[p5-backbone-serving-setup]])."
    echo "[full-exp] preflight OK: $bb ($model @ $OLLAMA_BASE_URL)"
  elif [ "$bb" = 'gpt-4o' ]; then
    [ -n "${OPENAI_API_KEY:-}" ] || err "gpt-4o 인데 OPENAI_API_KEY 없음 (.env)."
    echo "[full-exp] preflight OK: gpt-4o (cloud)"
  else
    echo "[full-exp] WARN: 알 수 없는 백본 '$bb' — 프리플라이트 생략."
  fi
}

_n_sc=$(echo $SCENARIOS | wc -w | tr -d ' ')
_n_b=6; [ -n "$BASELINES" ] && _n_b=$(echo $BASELINES | wc -w | tr -d ' ')
# 기본 fault 수 = 통합 스택 격자 YAML 수(eval/faults/scenarios/*.yaml, run_grid 의 'all' 과
# 같은 glob). 종전 5 고정 → ADR-0051 결함 채널 정합 점검의 방향 혼동 변형 추가로 6.
_n_f=$(ls "$(dirname "$0")/../eval/faults/scenarios/"*.yaml | wc -l | tr -d ' ')
[ -n "$FAULTS" ] && _n_f=$(echo $FAULTS | wc -w | tr -d ' ')
_n_cp=1; [ -n "$CONFIDENCE_PROFILES" ] && _n_cp=$(echo $CONFIDENCE_PROFILES | wc -w | tr -d ' ')
std_per=$((_n_sc * _n_b * _n_f * EPISODES))  # 시나리오 × baseline × fault
sr_per=0; [ "$SR_EPISODES" -gt 0 ] && sr_per=$((6 * (SR_EPISODES - EPISODES)))  # S6 × 6 baseline × 추가 ep
[ "$LEGS" = "track_b" ] && { std_per=0; sr_per=0; }
trk_per=$((_n_sc * 4 * 1 * EPISODES * _n_cp))  # S5,S6 × 4 baseline × 1 fault × 신뢰도 프로파일(격리)
[ "$LEGS" = "full_stack" ] && trk_per=0  # 표시 버그 수정 — 다리2 생략 시 합산 제외
echo "=================================================================="
echo " ADR-0039 Full Experiment — 단일 파이프라인 (양 다리 + 자동 집계)"
echo "   run 디렉터리: $RUN_DIR"
echo "   백본: $BACKBONES ($_n_bb)   episodes: $EPISODES"
echo "   다리1 통합 스택: ${std_per}/백본 → 합 $((std_per * _n_bb))  (C1·C2-a·C3·RQ3)"
echo "   다리2 하한 검증: ${trk_per}/백본 → 합 $((trk_per * _n_bb))  (C2-b·RQ1)"
echo "   S6 SR 반복(→${SR_EPISODES}ep): ${sr_per}/백본 → 합 $((sr_per * _n_bb))  (R2-5)"
echo "   총 trial: $(((std_per + trk_per + sr_per) * _n_bb))   LEGS=$LEGS"
echo "   OLLAMA_BASE_URL=$OLLAMA_BASE_URL  TRIAL_LOG_DIR=$TRIAL_LOG_DIR  brake_buffer_ratio=$BRAKE_BUFFER_RATIO"
echo "=================================================================="

for bb in $BACKBONES; do preflight "$bb"; done
[ "$DRY_RUN" = "1" ] && { echo "[full-exp] DRY_RUN — 계획만 출력, 실행 안 함."; exit 0; }
# 영속 셸 사전 점검 — 발화→목표 지점 사슬, 검출기(두 다리 모두 B2+ live 신뢰도). scripts/preflight_sim.sh(위에서 불러옴).
require_sigma_bridge || exit 2
require_ovd || exit 2

mkdir -p "$RUN_DIR"
# manifest — provenance·무결성. git dirty 면 *경고*(미커밋 코드로 실행 = stale install 위험류).
_git_sha="$(git rev-parse HEAD 2>/dev/null || echo unknown)"
_git_branch="$(git rev-parse --abbrev-ref HEAD 2>/dev/null || echo unknown)"
# dirty = *추적 코드* 변경만(미추적 stray 파일 무시 — 재현성과 무관).
_git_dirty="$([ -n "$(git status --porcelain --untracked-files=no 2>/dev/null)" ] && echo true || echo false)"
# 같은 RUN_ID 로 이어 쓰면(다리 분할 실행) 기존 manifest 를 보존하고 실행 블록을 덧붙인다.
[ -f "$RUN_DIR/manifest.yaml" ] && echo "---  # 이어 쓰기 (같은 RUN_ID)" >> "$RUN_DIR/manifest.yaml"
# 다리 표기는 heredoc 밖에서 정한다 — macOS bash 3.2 는 $( ) 안 case 의 `pattern)` 을 치환 끝으로 읽어
# manifest 에 case 문 조각이 그대로 기록됐다(#541 이후 본 풀런 manifest 의 legs 줄).
case "$LEGS" in
  both) _legs_label="full_stack, lower_bound_track_b" ;;
  full_stack) _legs_label="full_stack" ;;
  track_b) _legs_label="lower_bound_track_b" ;;
esac
cat >> "$RUN_DIR/manifest.yaml" <<EOF
run_id: ${RUN_ID}
started: $(date -u +%Y-%m-%dT%H:%M:%SZ)
git:
  sha: ${_git_sha}
  branch: ${_git_branch}
  dirty: ${_git_dirty}      # true = 미커밋 변경으로 실행 (재현성 주의)
params:
  backbones: [$(echo $BACKBONES | sed 's/ /, /g')]
  episodes: ${EPISODES}
  scenarios: [$(echo $SCENARIOS | sed 's/ /, /g')]
  baselines: [$([ -n "$BASELINES" ] && echo $BASELINES | sed 's/ /, /g' || echo all)]
  faults: [$([ -n "$FAULTS" ] && echo $FAULTS | sed 's/ /, /g' || echo all)]
  legs: [${_legs_label}]
  sr_episodes: ${SR_EPISODES}
  sigma_standoff_env: ${SIGMA_STANDOFF:-unset}   # 참고 — 영속 셸 구성은 up.sh 쪽(ADR-0051 G4)
  confidence_profiles: [$([ -n "$CONFIDENCE_PROFILES" ] && echo $CONFIDENCE_PROFILES | sed 's/ /, /g' || echo live)]
  ollama_base_url: ${OLLAMA_BASE_URL}
  brake_buffer_ratio: ${BRAKE_BUFFER_RATIO}   # ADR-0051 D25 — 반경 비례 제동 버퍼 (집행 반경 (1+β)·r)
EOF
[ "$_git_dirty" = "true" ] && echo "[full-exp] ⚠️ git dirty — 미커밋 코드로 실행(manifest 기록). 재현성 주의."
echo "[full-exp] manifest: $RUN_DIR/manifest.yaml (git ${_git_sha:0:8} dirty=$_git_dirty)"

first_build='--build'   # 첫 run_grid 만 grid 패키지 HEAD 빌드.
fail=0
for bb in $BACKBONES; do
  if [ "$LEGS" != "track_b" ]; then
    echo "===== [$(date +%H:%M)] $bb — 다리1 통합 스택 격자 (S5 S6, ${EPISODES}ep) → $RUN_DIR ====="
    .venv/bin/python3 scripts/run_grid.py $first_build --scenarios $SCENARIOS \
      ${BASELINES:+--baselines $BASELINES} ${FAULTS:+--faults $FAULTS} \
      --backbone "$bb" --n-episodes "$EPISODES" --output-root "$RUN_DIR" \
      || { echo "[full-exp] WARN: $bb 통합 스택 비정상(incomplete 가능) — 계속"; fail=1; }
    first_build=''
    # ADR-0051 G1 (R2-5) — S6 정상 명령 SR 반복. 같은 run 에 SR_EPISODES 까지 이어 돈다: 계획은 ep00..(SR-1)
    # 이고 run_grid 재개가 이미 끝난 ep00..(EPISODES-1) 를 건너뛰어 추가분만 실행한다(seed 규칙 동일).
    if [ "$SR_EPISODES" -gt 0 ]; then
      echo "===== [$(date +%H:%M)] $bb — S6 정상 명령 SR 반복 (→ ${SR_EPISODES}ep, 6 baseline) → $RUN_DIR ====="
      .venv/bin/python3 scripts/run_grid.py --scenarios S6 --faults none_baseline \
        --backbone "$bb" --n-episodes "$SR_EPISODES" --output-root "$RUN_DIR" \
        || { echo "[full-exp] WARN: $bb SR 반복 비정상 — 계속"; fail=1; }
    fi
  fi
  if [ "$LEGS" != "full_stack" ]; then
    echo "===== [$(date +%H:%M)] $bb — 다리2 하한 검증 격자 (Track B, ${EPISODES}ep) → $RUN_DIR ====="
    .venv/bin/python3 scripts/run_grid.py $first_build --track-b \
      ${CONFIDENCE_PROFILES:+--confidence-profiles $CONFIDENCE_PROFILES} \
      --backbone "$bb" --n-episodes "$EPISODES" --output-root "$RUN_DIR" \
      || { echo "[full-exp] WARN: $bb Track B 비정상 — 계속"; fail=1; }
    first_build=''
  else
    echo "===== $bb — 다리2 생략 (LEGS=$LEGS)"
  fi
done

# 실행+분석 일원화 — 집계를 *같은 run 디렉터리*에 자동 산출 (컨테이너: rosbag/px4_msgs 필요).
echo "===== [$(date +%H:%M)] 자동 집계 → $RUN_DIR/aggregate_<bb>.{json,md} ====="
for bb in $BACKBONES; do
  docker exec "$CONTAINER" bash -lc "
    source /opt/ros/humble/setup.bash; source /workspace/install/setup.bash 2>/dev/null
    cd /workspace
    PYTHONPATH=/workspace/eval/metrics:\$PYTHONPATH python3 -m eval_runner.metrics_aggregator \
      --output-root ${RUN_DIR} --backbone ${bb} \
      --md-out ${RUN_DIR}/aggregate_${bb}.md --json-out ${RUN_DIR}/aggregate_${bb}.json" \
    2>&1 | grep -E '작성|총.*trial|ERROR' || echo "[full-exp] WARN: $bb 집계 실패(데이터 확인)"
done

# manifest 종료 시각 + bag 수 기록.
{
  echo "finished: $(date -u +%Y-%m-%dT%H:%M:%SZ)"
  echo "completed_trials: $(find "$RUN_DIR" -name metadata.yaml 2>/dev/null | wc -l | tr -d ' ')"
  echo "fail_flag: ${fail}      # 1 = 일부 leg incomplete (run_grid --resume 대상)"
} >> "$RUN_DIR/manifest.yaml"

echo "===== [$(date +%H:%M)] 풀런 완료 — run 디렉터리: $RUN_DIR (fail=$fail) ====="
echo "[full-exp] 결과·집계·manifest 전부 → $RUN_DIR (분석은 이 디렉터리만 읽을 것)"
echo "[full-exp] incomplete 있으면: run_grid.py --resume … --output-root $RUN_DIR"
exit $fail
