#!/usr/bin/env bash
# run_contention_isolated.sh — 자원 경합 셀(ADR-0051 D20)을 호스트와 분리된 부하로 돌린다 (D20 보완, 2026-11-07).
#
# 왜: Mac mini 의 Docker VM 은 호스트 코어 10 개를 모두 가진다. cpu-all 이 컨테이너 코어를 모두 포화시키면
#   호스트도 포화(유휴 0 %)돼 호스트의 PX4 SITL 이 센서를 제때 처리하지 못한다 — 가속도계 시간 초과 →
#   자세 실패 → 추락(태그 6 2 단계 cpu-all 20/20, 재현 확인). D20 의 전제 "PX4·Gazebo 는 부하 밖"이 깨진다.
# 무엇을: 셀 동안만 컨테이너를 코어 CONTENTION_CPUSET(기본 0-4, 5 개)로 제한하고 끝나면 되돌린다. 컨테이너
#   안은 여전히 포화(작업 프로세스 = 가용 코어 수)되고 호스트에는 5 코어가 남는다. 처음 기본값 0-5(6 개)는
#   본 수집에서 호스트 유휴가 4 % 까지 내려가 가속도계 시간 초과 2 회가 났다(2026-11-07, ADR-0051 D20 보완).
#   cpu-0 대조군도 같은 제한 아래 돈다(짝지은 비교의 조건을 같게).
# 기록: PX4 콘솔(시행마다 sim_reset 이 덮어쓰는 /tmp/sim_reset_sitl.log 를 시각과 함께 이어 받음) ·
#   호스트 CPU(5 s 간격) → $LOG_DIR. 판정: PX4 "Accel ... TIMEOUT" 0 회여야 시험이 성립한다.
#
# 사용 (Mac mini, 영속 셸 B — run_contention.sh 와 같은 전제):
#   nohup bash scripts/run_contention_isolated.sh > /tmp/contention_iso.log 2>&1 &
#   EPISODES=1 RUN_DIR=results/runs/smoke_contention_iso bash scripts/run_contention_isolated.sh   # 스모크
# 나머지 환경변수(RUN_DIR·EPISODES·BUILD)는 run_contention.sh 로 그대로 넘어간다.
set -uo pipefail
REPO="${REPO:-$HOME/LLM_Drone}"
cd "$REPO" || exit 1
export PATH=/usr/local/bin:/opt/homebrew/bin:$PATH
# preflight_sim.sh·run_grid.py·sim_reset.sh 와 같은 선택자 — 다르면 제한 없이 실험이 돈다(Codex 리뷰 #581).
CONTAINER="${CONTAINER_NAME:-llmdrone-sim}"
CONTENTION_CPUSET="${CONTENTION_CPUSET:-0-4}"
LOG_DIR="${LOG_DIR:-/tmp/contention_iso_logs}"
mkdir -p "$LOG_DIR"

orig=$(docker inspect -f '{{.HostConfig.CpusetCpus}}' "$CONTAINER") || exit 1
# 빈 값 = 제한 없음. docker update 는 빈 값을 못 받으므로 VM 의 전체 코어 범위로 되돌린다.
restore="${orig:-0-$(( $(docker info --format '{{.NCPU}}') - 1 ))}"
cleanup() {
  [ -n "${RESTORED:-}" ] && return
  RESTORED=1
  docker update --cpuset-cpus "$restore" "$CONTAINER" >/dev/null \
    && echo "[contention-iso] cpuset 복원 → $restore"
  kill "${TAILP:-}" "${TOPP:-}" 2>/dev/null
  pkill -f 'tail -n 0 -F /tmp/sim_reset_sitl.log' 2>/dev/null
}
# 종료 신호는 실험에 넘기고, 실험이 멈춘 뒤에야 코어 제한을 푼다 — 전경 명령이면 bash 가 신호 처리를
# 그 명령이 끝날 때까지 미뤄 실험이 계속 돌았다(Codex 리뷰 #581). 실험은 배경으로 띄우고 wait 한다.
on_signal() {
  local sig=$1
  echo "[contention-iso] $sig 수신 — 실험(pid ${RUNP:-없음}) 종료 대기"
  if [ -n "${RUNP:-}" ]; then
    pkill -"$sig" -P "$RUNP" 2>/dev/null; kill -"$sig" "$RUNP" 2>/dev/null
    wait "$RUNP" 2>/dev/null
  fi
  cleanup
  [ "$sig" = INT ] && exit 130 || exit 143
}
trap cleanup EXIT
trap 'on_signal INT' INT
trap 'on_signal TERM' TERM

docker update --cpuset-cpus "$CONTENTION_CPUSET" "$CONTAINER" >/dev/null || exit 1
n_aff=$(docker exec "$CONTAINER" nproc)
echo "[contention-iso] cpuset $CONTENTION_CPUSET 적용 (컨테이너 가용 코어 $n_aff, 호스트 $(sysctl -n hw.ncpu))"

# PX4 콘솔 — sim_reset 이 파일을 새로 만들어도 tail -F 가 따라간다.
( tail -n 0 -F /tmp/sim_reset_sitl.log 2>/dev/null | while IFS= read -r l; do echo "$(date '+%F %T') $l"; done \
    >> "$LOG_DIR/px4_console.log" ) &
TAILP=$!
( while true; do echo "== $(date '+%F %T')"; top -l 2 -s 1 -o cpu -n 5 -stats pid,command,cpu | tail -6
    top -l 1 | grep 'CPU usage'; sleep 4; done >> "$LOG_DIR/host_cpu.log" ) &
TOPP=$!

bash scripts/run_contention.sh "$@" &
RUNP=$!
wait "$RUNP"
rc=$?
n_to=$(grep -c 'Accel.*TIMEOUT' "$LOG_DIR/px4_console.log" 2>/dev/null || true)
echo "[contention-iso] run_contention rc=$rc · PX4 가속도계 시간 초과 ${n_to:-0} 회 (0 이어야 성립)"
exit $rc
