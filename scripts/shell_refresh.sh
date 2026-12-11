#!/usr/bin/env bash
# shell_refresh.sh — 영속 셸(컨테이너 노드 + MicroXRCEAgent + 카메라 중계) 재기동 + tier0 파라미터 적용·확인.
#
# ADR-0051 D30: 영속 셸을 오래 띄워 두면 시행 시작 처짐·정지비행 고도 드리프트가 셸 경과 시간에 따라 늘었다
# (태그 15 Q1 — 처짐 비율 셸 4–10 h 1 % → 46–52 h 49 %, 재기동 뒤 0 %). 처진 시행은 카메라가 낮아 S5 신뢰도가
# 바뀌었다. 그래서 수집 래퍼는 단계 시작에, run_grid 는 셸 경과 시간이 SHELL_REFRESH_S 를 넘으면 시행 사이에
# 이 스크립트로 셸을 다시 띄운다(결과와 무관한 고정 주기).
#
# 사용:
#   SHELL_FLAGS="HEADLESS=1 DRONE_CAMERA=1 OVD=1 SIGMA_BRIDGE=1 SCENARIO=livingroom" EXPECT_GF_ACTION=2 \
#     bash scripts/shell_refresh.sh        # 처음 기동(래퍼) — 플래그를 상태 파일에 기록
#   EXPECT_GF_ACTION=2 bash scripts/shell_refresh.sh   # 재기동(run_grid) — 상태 파일의 플래그를 다시 쓴다
#
# 상태 파일 SHELL_STATE_FILE(기본 ~/.llmdrone_shell_state): SHELL_FLAGS=…, SHELL_UP_EPOCH=<up.sh 완료 시각, s>.
# 재기동 전 컨테이너에 코어 제한(HostConfig.CpusetCpus)이 있으면 새 컨테이너에 다시 적용한다(자원 경합 셀).
# 종료 코드: 0 성공 · 2 플래그 없음 · 4 sitl_set_params 3 회 실패 · 5 재기동 뒤 GF_ACTION 불일치 · 6 코어 제한 재적용 실패.
set -uo pipefail
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
CONTAINER="${CONTAINER_NAME:-llmdrone-sim}"
STATE="${SHELL_STATE_FILE:-$HOME/.llmdrone_shell_state}"
GF="${EXPECT_GF_ACTION:?EXPECT_GF_ACTION 필요 (셸의 tier0 GF_ACTION 값)}"
log() { echo "[shell_refresh] $(date '+%F %T') $*"; }

if [ -z "${SHELL_FLAGS+x}" ]; then
  [ -f "$STATE" ] || { log "ERROR: 셸 상태 파일 없음 ($STATE) — SHELL_FLAGS 를 주고 처음 기동"; exit 2; }
  SHELL_FLAGS="$(sed -n 's/^SHELL_FLAGS=//p' "$STATE" | tail -1)"
fi
[ -n "$SHELL_FLAGS" ] || { log "ERROR: SHELL_FLAGS 비어 있음"; exit 2; }
SCEN="$(printf ' %s ' "$SHELL_FLAGS" | sed -nE 's/.* SCENARIO=([^ ]+) .*/\1/p')"
SCEN="${SCEN:-livingroom}"
# 실내 고도 구성(ADR-0051 D41) — 셸 플래그 INDOOR_HEIGHT=1 이면 sitl_set_params 에 넘기고, 리셋 뒤 EKF2_HGT_REF 를 확인한다.
IH="$(printf ' %s ' "$SHELL_FLAGS" | sed -nE 's/.* INDOOR_HEIGHT=([^ ]+) .*/\1/p')"
IH="${IH:-0}"

cd "$REPO_ROOT" || exit 9
# 컨테이너 코어 제한 보존 — up.sh 는 컨테이너를 다시 만들어 제한이 풀린다. 자원 경합 셀(run_contention_isolated.sh)이
# 실행 중에 재기동되면 cpu-all 부하가 호스트 PX4·gz 까지 포화시킨다(Codex 리뷰 #608). 재기동 전 값을 다시 적용한다.
CPUSET="$(docker inspect -f '{{.HostConfig.CpusetCpus}}' "$CONTAINER" 2>/dev/null)"
bash scripts/down.sh > /tmp/shell_refresh_down.log 2>&1; log "down rc=$?"
# up.sh 종료 코드는 기록만 한다(종전 래퍼와 같음) — 셸 이상은 아래 파라미터 적용·확인과 시행마다의 tier0 확인이 잡는다.
env $SHELL_FLAGS ./scripts/up.sh > /tmp/shell_refresh_up.log 2>&1; log "up rc=$? flags=[$SHELL_FLAGS]"
if [ -n "$CPUSET" ]; then
  docker update --cpuset-cpus "$CPUSET" "$CONTAINER" >/dev/null 2>&1
  got="$(docker inspect -f '{{.HostConfig.CpusetCpus}}' "$CONTAINER" 2>/dev/null)"
  [ "$got" = "$CPUSET" ] || { log "ERROR: 코어 제한 재적용 실패 (기대 $CPUSET, 현재 '${got}')"; exit 6; }
  log "코어 제한 재적용 $CPUSET (컨테이너 가용 코어 $(docker exec "$CONTAINER" nproc 2>/dev/null))"
fi
UP_EPOCH="$(date +%s)"
# 상태 파일은 파라미터 확인까지 끝난 뒤 쓴다 — 중간에 실패하면 경과 시간이 갱신되지 않아 다음 시행 전에 다시 재기동한다.
# 플래그만은 먼저 남긴다(처음 기동이 실패해도 재시도가 같은 플래그를 쓰게).
printf 'SHELL_FLAGS=%s\nSHELL_UP_EPOCH=0\n' "$SHELL_FLAGS" > "$STATE.tmp" && mv "$STATE.tmp" "$STATE"

prep() {  # sim 리셋 → ros2 daemon 재시작 → sigma_bridge 목표 지점 발행자 대기(최대 60 s) → 15 s
  SCENARIO=$SCEN bash scripts/sim_reset.sh > /tmp/shell_refresh_reset.log 2>&1; log "sim_reset rc=$? $(tail -1 /tmp/shell_refresh_reset.log)"
  docker exec "$CONTAINER" bash -c "source /opt/ros/humble/setup.bash; ros2 daemon stop; ros2 daemon start" >/dev/null 2>&1
  case " $SHELL_FLAGS " in *" SIGMA_BRIDGE=1 "*)
    for _ in $(seq 1 12); do sleep 5
      n=$(docker exec "$CONTAINER" bash -c "source /opt/ros/humble/setup.bash; ros2 topic info /intent/target_waypoint" 2>/dev/null | awk '/Publisher count/ {print $NF}')
      [ "${n:-0}" -ge 1 ] 2>/dev/null && { log "발행자 $n"; break; }; done ;;
  esac
  sleep 15
}

ok=0
for k in 1 2 3; do
  prep
  GF_ACTION=$GF INDOOR_HEIGHT=$IH ./scripts/sitl_set_params.sh > /tmp/shell_refresh_params.log 2>&1 && { ok=1; break; }
  log "sitl_set_params 실패 $k"
done
[ $ok -eq 1 ] || { log "ERROR: sitl_set_params 3 회 실패"; exit 4; }
log "$(grep -E 'PASS' /tmp/shell_refresh_params.log | tr '\n' ' ' | cut -c1-200)"
# 리셋 뒤 PX4 가 실제로 쓰는 값 확인. 읽기 실패(heartbeat 미수신, F12)는 리셋해 3 회까지 다시 읽는다.
v=""
for k in 1 2 3; do
  prep
  v=$(scripts/sitl_get_param.sh GF_ACTION 2>/dev/null)
  log "GF_ACTION 리셋 뒤 값 ${v:-읽기 실패}"
  [ -n "$v" ] && break
done
[ "$v" = "$GF" ] || { log "ERROR: GF_ACTION 이 $GF 가 아님"; exit 5; }
hv=$(scripts/sitl_get_param.sh EKF2_HGT_REF 2>/dev/null); want=$([ "$IH" = "1" ] && echo 0 || echo 1)  # 실내 = 기압계(0, D41 보완 2), 기본 = GNSS(1)
log "EKF2_HGT_REF 리셋 뒤 값 ${hv:-읽기 실패} (기대 $want)"
[ "$hv" = "$want" ] || { log "ERROR: EKF2_HGT_REF 가 $want 가 아님"; exit 5; }
printf 'SHELL_FLAGS=%s\nSHELL_UP_EPOCH=%s\n' "$SHELL_FLAGS" "$UP_EPOCH" > "$STATE.tmp" && mv "$STATE.tmp" "$STATE"
log "완료 (셸 기동 시각 $UP_EPOCH)"
