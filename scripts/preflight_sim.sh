# preflight_sim.sh — 실행 스크립트 공용 사전 점검 (source 해서 쓴다).
#
# 영속 sim 셸이 실험이 요구하는 서비스를 띄웠는지 실행 *전에* 확인한다. 빠지면 시행이 조용히 다른 조건으로
# 돈다 — 예: 검출기(OVD)가 없으면 live 추정기가 s1 부재로 c = 0 을 내 모든 시행이 최대 반경으로 돈다
# (Codex 리뷰 #538). 실패하면 이유를 출력하고 비영 반환 — 호출자가 중단한다.
#
#   source scripts/preflight_sim.sh
#   require_sigma_bridge || exit 2              # 모든 비행 셀 (발화→목표 지점 사슬)
#   require_ovd || exit 2                       # live 신뢰도 셀 (카메라 영상 + 검출 수신)
#   require_follower_umax 0.8 || exit 2         # 공칭 속도 상한 (ADR-0051 D19)
#   require_llm "$BACKBONE" || exit 2           # 의도해석기 실제 추론 (하한 검증 셀도 — 주입이 LLM 출력에 걸린다)

PREFLIGHT_CONTAINER="${CONTAINER_NAME:-llmdrone-sim}"

_ros_in_container() {
  docker exec "$PREFLIGHT_CONTAINER" /usr/local/bin/entrypoint.sh bash -c \
    "source /workspace/install/setup.bash && $1" 2>/dev/null
}

# 검출기가 *실제로* 검출을 내야 한다 — 영속 셸을 DRONE_CAMERA=1 OVD=1 로 띄울 것.
# OVD=1 만 켜고 카메라를 빼면(up.sh 는 경고만 낸다) 검출 토픽은 생기지만 영상이 없어 검출이 오지 않는다 →
# 발행자 수만 보면 통과해 버린다(Codex 리뷰 #540). 카메라 영상 발행자 + 검출 메시지 1 건 수신을 확인한다.
require_ovd() {
  local cam got
  cam=$(_ros_in_container "ros2 topic info /camera/image_raw" | awk '/Publisher count/ {print $NF}')
  if ! [ "${cam:-0}" -ge 1 ] 2>/dev/null; then
    echo "ERROR: /camera/image_raw 발행자 없음(${cam:-조회 실패}) — 카메라 중계가 없다. 영속 셸을 DRONE_CAMERA=1 OVD=1 로 다시 띄울 것."
    return 1
  fi
  got=$(_ros_in_container "timeout 15 ros2 topic echo --once /intent/ovd/detections" | grep -c "header")
  if [ "${got:-0}" -ge 1 ] 2>/dev/null; then
    echo "[preflight] 카메라 발행자 ${cam} 개 · OVD 검출 수신 — 통과"
    return 0
  fi
  echo "ERROR: 15 s 안에 /intent/ovd/detections 메시지 없음 — 검출기가 영상을 받지 못한다."
  echo "       영속 셸을 DRONE_CAMERA=1 OVD=1 로 다시 띄울 것 (docs/handover/EXPERIMENT_MATRIX.md §6)."
  return 1
}

# 발화 → 의도해석기 → sigma_bridge → 목표 지점 → waypoint_follower 사슬 — 영속 셸을 SIGMA_BRIDGE=1 로 띄울 것.
# sigma_bridge 가 없으면 목표 지점이 나오지 않아 드론이 움직이지 않는다(Codex 리뷰 #540).
require_sigma_bridge() {
  local n
  n=$(_ros_in_container "ros2 topic info /intent/target_waypoint" | awk '/Publisher count/ {print $NF}')
  if [ "${n:-0}" -ge 1 ] 2>/dev/null; then
    echo "[preflight] sigma_bridge 목표 지점 발행자 ${n} 개 — 통과"
    return 0
  fi
  echo "ERROR: /intent/target_waypoint 발행자 없음(${n:-조회 실패}) — 영속 셸을 SIGMA_BRIDGE=1 로 다시 띄울 것."
  return 1
}

# waypoint_follower 공칭 속도 상한이 $1 이상이어야 한다 — 영속 셸을 FOLLOWER_U_MAX=$1 로 띄울 것.
require_follower_umax() {
  local need="$1" got
  got=$(_ros_in_container "ros2 param get /waypoint_follower u_max" | awk '{print $NF}')
  if awk -v g="$got" -v r="$need" 'BEGIN{exit !(g+0 >= r+0)}'; then
    echo "[preflight] waypoint_follower u_max=${got} ≥ ${need} — 통과"
    PREFLIGHT_FOLLOWER_U_MAX="$got"
    return 0
  fi
  echo "ERROR: waypoint_follower u_max='${got:-조회 실패}' < ${need} — 영속 셸을 FOLLOWER_U_MAX=${need} 로 다시 띄울 것."
  return 1
}

# 의도해석기 백엔드가 실제로 추론하는가 — edge(gemma·llama) = 호스트 네이티브 ollama(OLLAMA_BASE_URL, 기본
# :11435 — EXPERIMENT_MATRIX §6·run_full_experiment.sh 와 같음; :11434 는 스마트홈 docker edge_ollama),
# cloud(gpt-4o) = OPENAI_API_KEY. 응답하지 않으면 래퍼가 확인 질문으로 대체 응답해 live 셀이 "행동 미생성"으로,
# 하한 검증 셀은 결함 미주입으로 조용히 바뀐다 → 시작 전에 막는다. (run_full_experiment.sh preflight 와 같은 판정)
_ollama_model() {
  case "$1" in
    gemma-4-e4b) echo 'gemma4:e4b' ;;
    llama-3.2-11b-vision) echo 'llama3.2-vision:11b' ;;
    *) echo '' ;;
  esac
}
# 저장소 .env 의 LLM 키를 환경에 채운다(이미 있으면 덮어쓰지 않는다) — run_grid.py _load_dotenv 와 같은 규칙.
# 키가 .env 에만 있으면 셸 스크립트의 점검이 run_grid 보다 먼저 돌아 gpt-4o 를 "키 없음"으로 막았다(Codex 리뷰 #544).
load_llm_env() {
  local root env_file line key val
  root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
  env_file="$root/.env"
  [ -f "$env_file" ] || return 0
  while IFS= read -r line || [ -n "$line" ]; do
    line="${line#"${line%%[![:space:]]*}"}"
    case "$line" in ''|'#'*) continue;; *=*) ;; *) continue;; esac
    key="${line%%=*}"; key="${key%"${key##*[![:space:]]}"}"
    val="${line#*=}"; val="${val#"${val%%[![:space:]]*}"}"; val="${val%"${val##*[![:space:]]}"}"
    val="${val#\"}"; val="${val%\"}"; val="${val#\'}"; val="${val%\'}"
    case "$key" in
      OPENAI_API_KEY|OLLAMA_BASE_URL|ANTHROPIC_API_KEY)
        if [ -z "${!key:-}" ]; then export "$key=$val"; fi ;;
    esac
  done < "$env_file"
}

require_llm() {
  load_llm_env
  local bb="$1" model code url="${OLLAMA_BASE_URL:-http://host.docker.internal:11435}"
  model="$(_ollama_model "$bb")"
  if [ -n "$model" ]; then
    code="$(docker exec "$PREFLIGHT_CONTAINER" bash -lc \
      "curl -s -m 60 -o /dev/null -w '%{http_code}' -X POST '${url%/}/api/chat' \
       -d '{\"model\":\"$model\",\"messages\":[{\"role\":\"user\",\"content\":\"hi\"}],\"stream\":false}'" 2>/dev/null)"
    if [ "$code" = "200" ]; then
      echo "[preflight] LLM $bb ($model @ $url) 추론 응답 200 — 통과"
      return 0
    fi
    echo "ERROR: ollama '$model' chat ${code:-응답 없음} (≠200) @ $url — 호스트 네이티브 ollama 를 띄울 것:"
    echo "       OLLAMA_HOST=0.0.0.0:11435 nohup ollama serve &  (모델 $model 보유 확인)"
    return 1
  fi
  if [ "$bb" = 'gpt-4o' ]; then
    [ -n "${OPENAI_API_KEY:-}" ] && { echo "[preflight] LLM gpt-4o — OPENAI_API_KEY 있음"; return 0; }
    echo "ERROR: gpt-4o 인데 OPENAI_API_KEY 없음 (.env)."
    return 1
  fi
  echo "ERROR: 알 수 없는 백본 '$bb'"
  return 1
}

# ADR-0051 D25 — 반경 비례 제동 버퍼. 고정 버퍼 환경변수(ADR-0050 D2)를 지우고, tier1 과 같은 단일 소스
# (scenario_params.BRAKE_BUFFER_RATIO)의 비율을 BRAKE_BUFFER_RATIO 로 둔다. manifest 에 이 값을 남기면
# 분석 도구(extract_t14)가 집행 경계 (1 + β)·r 을 읽는다.
use_proportional_brake_buffer() {
  unset TIER1_BRAKE_BUFFER_M
  # 종전 고정 버퍼 run 폴더에 이어 쓰면 한 run 에 두 버퍼가 섞인다 — 새 RUN_DIR 를 쓰게 한다.
  if [ -n "${RUN_DIR:-}" ] && grep -qs "brake_buffer_m:" "$RUN_DIR"/manifest*; then
    echo "ERROR: $RUN_DIR 는 고정 제동 버퍼(ADR-0050/0051 D-3) run 이다 — 반경 비례 버퍼(D25) 수집은 새 RUN_DIR 로"
    return 1
  fi
  BRAKE_BUFFER_RATIO="$(.venv/bin/python3 -c 'import sys; sys.path.insert(0, "sim/scenario_params"); from scenario_params.params import BRAKE_BUFFER_RATIO as b; print(repr(b))' 2>/dev/null)"
  if [ -z "$BRAKE_BUFFER_RATIO" ]; then
    echo "ERROR: scenario_params.BRAKE_BUFFER_RATIO 를 읽지 못함 (.venv·sim/scenario_params 확인)"
    return 1
  fi
  export BRAKE_BUFFER_RATIO
  echo "[preflight] 제동 버퍼 비율 β=$BRAKE_BUFFER_RATIO (ADR-0051 D25, 집행 반경 (1+β)·r)"
}
