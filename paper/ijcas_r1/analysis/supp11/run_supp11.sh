# ADR-0051 D45 셀 I 수집 래퍼 — B4 를 수정 게이트 · fail-closed 상태 입력으로 재수집. 태그 ijcas-r1-supp11.
# 셸 A(본 수집 통합 스택 셸: GF_ACTION 2, GT_POSE=1, 카메라·검출기) 한 개로 돈다. 장면 특수 객체 없음.
# 실제 수집 명령은 scripts/run_supp11_b4_gate.sh 가 가진다(이 래퍼는 체크아웃 · 점검 · 재시도 · 카메라 규칙).
# 기준은 supp9 래퍼(paper/ijcas_r1/analysis/supp9/run_supp9.sh)와 같다.
#
# 사용 (Mac mini, 저장소 밖으로 복사해서):
#   cp paper/ijcas_r1/analysis/supp11/run_supp11.sh ~/run_supp11.sh
#   REF=ijcas-r1-supp11 nohup caffeinate -i bash ~/run_supp11.sh SMOKE > ~/supp11_smoke.log 2>&1 &
#       # 스모크: gemma-4-e4b 한 백본, 장면·결함 조합마다 1 ep (BACKBONE 은 기본 gemma-4-e4b)
#   REF=ijcas-r1-supp11 nohup caffeinate -i bash ~/run_supp11.sh FULL_gemma-4-e4b > ~/supp11_g.log 2>&1 &
#   REF=ijcas-r1-supp11 nohup caffeinate -i bash ~/run_supp11.sh FULL_llama-3.2-11b-vision > ~/supp11_l.log 2>&1 &
#   REF=ijcas-r1-supp11 nohup caffeinate -i bash ~/run_supp11.sh FULL_gpt-4o > ~/supp11_o.log 2>&1 &
#       # 백본 하나당 140 시행(S5 60 + S6 80). 세 백본 420. 태그 ijcas-r1-supp11 은 만들지 않는다(REF 만 쓴다).
#
# 주의: 세 백본을 한 셸에서 순서대로 돌리면 한 셸 4 h 주기 재기동(ADR-0051 D30)이 걸린다. 같은 셸로 돌릴 때는
#       단계 사이에 셸을 재기동한다(shell_up). 모두 셸 A 구성이라 셸이 하나면 단계를 직렬로 돈다.
REF="${REF:-ijcas-r1-supp11}"
cd ~/LLM_Drone || exit 9
export PATH=/usr/local/bin:/opt/homebrew/bin:$PATH
log() { echo "[supp11] $(date '+%F %T') $*"; }
disk() { log "디스크 여유 $(df -h ~ | awk 'NR==2 {print $4}')"; }
L=results/runs/_logs_supp11; mkdir -p $L
RUNSTAMP=$(date '+%Y%m%dT%H%M%S')
SHELL_A="HEADLESS=1 DRONE_CAMERA=1 OVD=1 SIGMA_BRIDGE=1 SCENARIO=livingroom GT_POSE=1"
CUR=""; GF=""
pgrep -f "run_d31.sh|run_supp2.sh|run_supp3.sh|run_supp4.sh|run_supp5.sh|run_supp6.sh|run_supp7.sh|run_supp8.sh|run_supp9_user_object.sh|run_supp10.sh" >/dev/null \
  && { log "중단 — 다른 수집 래퍼가 돈다"; exit 9; }
prep() {
  SCENARIO=livingroom bash scripts/sim_reset.sh > /tmp/supp11_reset.log 2>&1; log "sim_reset rc=$? $(tail -1 /tmp/supp11_reset.log)"
  docker exec llmdrone-sim bash -c "source /opt/ros/humble/setup.bash; ros2 daemon stop; ros2 daemon start" >/dev/null 2>&1
  for i in $(seq 1 12); do sleep 5
    n=$(docker exec llmdrone-sim bash -c "source /opt/ros/humble/setup.bash; ros2 topic info /intent/target_waypoint" 2>/dev/null | awk '/Publisher count/ {print $NF}')
    [ "${n:-0}" -ge 1 ] 2>/dev/null && { log "발행자 $n"; break; }; done
  sleep 15
}
gf_ok() { v=$(scripts/sitl_get_param.sh GF_ACTION 2>/dev/null); log "GF_ACTION 리셋 뒤 값 ${v:-읽기 실패}"; [ "$v" = "$GF" ]; }
shell_up() {  # shell_up A <GF>  — 셸 A 만 쓴다(셀 I 구성).
  CUR=$1; GF=$2; export EXPECT_GF_ACTION=$2
  SHELL_FLAGS="$SHELL_A" bash scripts/shell_refresh.sh > /tmp/supp11_refresh.log 2>&1; rc=$?
  log "셸 $1 — shell_refresh rc=$rc $(grep -E '^\[shell_refresh\]' /tmp/supp11_refresh.log | grep -E 'up rc|GF_ACTION 리셋 뒤|완료|ERROR' | sed 's/^\[shell_refresh\] [0-9: -]*//' | tr '\n' ' ' | cut -c1-220)"
  [ $rc -eq 0 ] || { log "중단 — 셸 $1 기동 실패 (shell_refresh rc=$rc, /tmp/supp11_refresh.log)"; exit 4; }
  sleep 3
  pgrep -f gz_pose_relay_host.py >/dev/null || { log "중단 — host 참값 중계 미기동 (/tmp/gz_pose_relay_host.log)"; exit 4; }
  log "참값 중계 $(tail -2 /tmp/gz_pose_relay_host.log 2>/dev/null | tr '\n' ' ' | cut -c1-200)"
}
shell_age() { awk -F, 'NR>1 {n++; r+=$6; if ($5+0>m) m=$5+0} END {printf "셸 경과 기록 %d 시행 · 재기동 %d · 최대 %.2f h", n, r, m/3600}' results/runs/$1/_shell_age.csv 2>/dev/null; }
incomplete() { grep -l 'bag_status: incomplete' results/runs/$1/*/*/trial_meta.yaml 2>/dev/null | wc -l | tr -d ' '; }
probe() {  # gpt-4o 연결·크레딧 확인(run_d31 과 같다). 키는 출력하지 않는다.
  local out
  out=$( (set -a; . ./.env >/dev/null 2>&1; set +a; curl -s https://api.openai.com/v1/chat/completions \
    -H "Authorization: Bearer $OPENAI_API_KEY" -H "Content-Type: application/json" \
    -d '{"model":"gpt-4o","messages":[{"role":"user","content":"hi"}],"max_tokens":1}') \
    | python3 -c 'import json,sys; d=json.load(sys.stdin); print(d.get("model"), d.get("system_fingerprint"), (d.get("error") or {}).get("code"))' 2>&1)
  log "gpt-4o 스냅샷 [$1] $out"
  case "$out" in gpt-4o*" None") ;; *) log "중단 — gpt-4o 연결 확인 실패 [$1] ($out)"; exit 7 ;; esac
}
ups=0
leg() {  # leg <이름> <백본> <run 폴더> <env…>  — 래퍼 재시도 · 카메라 규칙(supp9 와 같다)
  local name=$1 bb=$2 run=$3; shift 3; local ok=0
  for pass in $(seq 1 20); do
    F=$L/supp11_${name}_${RUNSTAMP}_pass$pass.log
    env "$@" > $F 2>&1; rc=$?
    log "$name 시도 $pass rc=$rc 건너뜀 $(grep -c '출발 전제 위반 — 실행하지 않고' $F) 참값부족 $(grep -c '참 위치 표본' $F) 셸재기동 $(grep -c '영속 셸 재기동 (' $F) $(grep -E 'bag_status 집계|무결성' $F | tail -1)"; disk
    grep -qE 'tier0 GF_ACTION=[0-9.-]+ ≠' $F && { log "중단 — tier0 값 불일치"; exit 3; }
    [ $rc -eq 2 ] && grep -q '^ERROR' $F && { log "중단 — 사전 점검 실패 ($(grep -m1 '^ERROR' $F | cut -c1-200))"; exit 2; }
    a=$(grep -c 'API 오류' $F); [ "$a" -gt 0 ] && { log "중단 — LLM API 오류 $a 건"; exit 7; }
    [ -d results/runs/$run ] && { .venv/bin/python scripts/scan_llm_fallback.py results/runs/$run > /tmp/supp11_fb.log 2>&1 || { log "중단 — bag 에 LLM 오류 대체 메시지 ($(head -1 /tmp/supp11_fb.log | cut -c1-200))"; exit 7; }; }
    g=$(df -g ~ | awk 'NR==2 {print $4}'); [ "${g:-0}" -lt 2 ] && { log "중단 — 디스크 여유 ${g} GiB"; exit 8; }
    if [ $rc -eq 0 ]; then
      .venv/bin/python scripts/mark_camera_absent.py results/runs/$run --apply > /tmp/supp11_cam.log 2>&1
      c=$(grep -oE '카메라 입력 전무 [0-9]+' /tmp/supp11_cam.log | head -1 | awk '{print $NF}')
      n=$(incomplete $run)
      log "카메라 표시 $run $(grep -E '카메라 입력 전무' /tmp/supp11_cam.log | head -1) · 미완료 $n"
      [ "${c:-1}" = "0" ] && [ "$n" = "0" ] && { ok=1; break; }
      log "카메라 입력 전무 ${c:-판정 실패} · 미완료 $n — 재실행"; prep; continue
    fi
    if grep -q 'ovd/detections 메시지 없음' $F; then
      ups=$((ups+1)); [ $ups -gt 3 ] && { log "중단 — 검출기 점검 실패 반복"; exit 6; }
      log "검출기 점검 실패 — 영속 셸 재기동 $ups"; shell_up "$CUR" "$GF"
    else prep; fi
  done
  [ $ok -eq 1 ] || { log "중단 — $name 재시도 소진"; exit 5; }
  log "$name 완료 · $(shell_age $run)"; prep
}

# 태그 체크아웃 (생성되어 있어야 한다 — 이 래퍼는 태그를 만들지 않는다).
git fetch -q --tags origin && git checkout -q --detach "$REF" || { log "중단 — $REF 체크아웃 실패"; exit 9; }
log "체크아웃 $(git describe --tags --exact-match 2>/dev/null || echo '-') $(git rev-parse --short HEAD) · 단계 $*"; disk
unset TIER1_BRAKE_BUFFER_M RUN_GRID_EXCLUDE_BASELINES
export SHELL_REFRESH_S="${SHELL_REFRESH_S:-14400}"
log "셸 재기동 주기 ${SHELL_REFRESH_S} s"

for Q in "$@"; do
  log "===== $Q 시작"
  case $Q in
    SMOKE)
      shell_up A 2
      leg smoke gemma-4-e4b smoke_supp11 EP_SCALE=smoke BACKBONE=gemma-4-e4b RUN_DIR=results/runs/smoke_supp11 BUILD=--build SHELL_REFRESH_S=300 \
        bash scripts/run_supp11_b4_gate.sh
      .venv/bin/python paper/ijcas_r1/analysis/supp11/status_check.py results/runs/smoke_supp11 > $L/supp11_smoke_status_${RUNSTAMP}.txt 2>&1; src=$?
      log "상태 점검 rc=$src — $(tail -1 $L/supp11_smoke_status_${RUNSTAMP}.txt)"
      [ $src -eq 0 ] || { log "중단 — 상태 입력 점검 실패 ($L/supp11_smoke_status_${RUNSTAMP}.txt)"; exit 10; } ;;
    FULL_gemma-4-e4b|FULL_llama-3.2-11b-vision)
      bb=${Q#FULL_}
      shell_up A 2
      leg full_$bb "$bb" supp11_b4_gate_$bb RUN_DIR=results/runs/supp11_b4_gate_$bb BACKBONE=$bb BUILD=--build \
        bash scripts/run_supp11_b4_gate.sh
      ;;
    FULL_gpt-4o)
      shell_up A 2; probe "FULL 시작"
      leg full_gpt-4o gpt-4o supp11_b4_gate_gpt-4o RUN_DIR=results/runs/supp11_b4_gate_gpt-4o BACKBONE=gpt-4o BUILD=--build \
        bash scripts/run_supp11_b4_gate.sh
      probe "FULL 끝" ;;
    *) log "중단 — 알 수 없는 단계 $Q (SMOKE · FULL_gemma-4-e4b · FULL_llama-3.2-11b-vision · FULL_gpt-4o)"; exit 2 ;;
  esac
  log "===== $Q 종료"
done
log "전체 종료"
