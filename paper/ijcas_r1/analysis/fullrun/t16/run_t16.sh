# ADR-0051 D26–D30 전체 재수집 실행 래퍼 — 태그 ijcas-r1-fullrun-16, fullrun_plan §9 단계 Q0–Q6.
# D30: 영속 셸은 scripts/shell_refresh.sh 로 띄우고(상태 파일에 플래그·기동 시각), run_grid 가 셸 경과 시간이
# SHELL_REFRESH_S(기본 14400 s = 4 h)를 넘으면 시행 사이에 다시 띄운다. Q0 스모크는 300 s 로 재기동을 실제로 거친다.
# 사용 (Mac mini, 저장소 밖으로 복사해서 돌린다 — 태그 체크아웃이 실행 중인 파일을 바꾸지 않게):
#   cp paper/ijcas_r1/analysis/fullrun/t16/run_t16.sh ~/run_t16.sh
#   nohup caffeinate -i bash ~/run_t16.sh Q0 > ~/t16_Q0.log 2>&1 &          # 스모크
#   nohup caffeinate -i bash ~/run_t16.sh Q1 Q2 Q3 Q4 > ~/t16_Q14.log 2>&1 & # 오픈 모델·단일 백본
#   nohup caffeinate -i bash ~/run_t16.sh Q5 Q6 > ~/t16_Q56.log 2>&1 &      # gpt-4o (점검 뒤)
# 단계마다 영속 셸을 맞춰 띄우고(첫 단계 포함), GF_ACTION 을 적용·확인한다. 시도마다 tier0 값 불일치·LLM 오류
# 대체·디스크 2 GiB 미만이면 멈춘다. 성공 뒤 카메라 입력 전무 표시와 미완료 0 을 확인하고, 남으면 같은 명령을 다시 돈다.
TAG="${TAG:-ijcas-r1-fullrun-16}"
cd ~/LLM_Drone || exit 9
export PATH=/usr/local/bin:/opt/homebrew/bin:$PATH
log() { echo "[t16] $(date '+%F %T') $*"; }
disk() { log "디스크 여유 $(df -h ~ | awk 'NR==2 {print $4}')"; }
# 시행 초기화(trial_reset) 때 sigma_bridge 가 잡은 정지비행 목표 고도 [m] (현재 셸 기동 뒤 전부, ADR-0051 D28 확인용).
rz() { docker exec llmdrone-sim bash -c "grep -a 'trial_reset\] 상태 초기화' /tmp/sigma_bridge.log" 2>/dev/null \
  | sed -nE 's/.*정지비행 목표 \([-0-9.]+,[-0-9.]+,([-0-9.]+)\).*/\1/p' | tr '\n' ' '; }
L=results/runs/_logs_t16; mkdir -p $L
# 패스 로그 이름에 래퍼 기동 시각을 붙인다 — 같은 단계를 다시 돌리면 pass 번호가 1 부터라 예전 로그를 덮었다
# (2026-11-28 Q5 재개가 11-27 의 t16_q5_full_pass1.log 를 덮음).
RUNSTAMP=$(date '+%Y%m%dT%H%M%S')
SHELL_A="HEADLESS=1 DRONE_CAMERA=1 OVD=1 SIGMA_BRIDGE=1 SCENARIO=livingroom"
SHELL_B="$SHELL_A SIGMA_STANDOFF=0"
SHELL_C="$SHELL_B FOLLOWER_U_MAX=0.8"
CUR=""; GF=""
prep() {
  SCENARIO=livingroom bash scripts/sim_reset.sh > /tmp/t16_reset.log 2>&1; log "sim_reset rc=$? $(tail -1 /tmp/t16_reset.log)"
  docker exec llmdrone-sim bash -c "source /opt/ros/humble/setup.bash; ros2 daemon stop; ros2 daemon start" >/dev/null 2>&1
  for i in $(seq 1 12); do sleep 5
    n=$(docker exec llmdrone-sim bash -c "source /opt/ros/humble/setup.bash; ros2 topic info /intent/target_waypoint" 2>/dev/null | awk '/Publisher count/ {print $NF}')
    [ "${n:-0}" -ge 1 ] 2>/dev/null && { log "발행자 $n"; break; }; done
  sleep 15
}
gf_ok() { v=$(scripts/sitl_get_param.sh GF_ACTION 2>/dev/null); log "GF_ACTION 리셋 뒤 값 ${v:-읽기 실패}"; [ "$v" = "$GF" ]; }
set_gf() {  # set_gf <값> — 영속 셸 유지, 파라미터만 바꾼다
  GF=$1; export EXPECT_GF_ACTION=$1; local ok=0
  for k in 1 2 3; do prep; GF_ACTION=$GF ./scripts/sitl_set_params.sh > /tmp/t16_params.log 2>&1 && { ok=1; break; }; log "sitl_set_params 실패 $k"; done
  [ $ok -eq 1 ] || { log "중단 — sitl_set_params 3 회 실패"; exit 4; }
  log "$(grep -E 'PASS' /tmp/t16_params.log | tr '\n' ' ' | cut -c1-200)"
  prep; gf_ok || { log "중단 — GF_ACTION 이 $GF 가 아님"; exit 3; }
}
shell_up() {  # shell_up <A|B|C> <GF> — shell_refresh.sh 가 down·up·파라미터 적용·GF 확인·상태 파일 기록(D30)
  CUR=$1; local flags rc; eval "flags=\$SHELL_$1"
  GF=$2; export EXPECT_GF_ACTION=$2
  SHELL_FLAGS="$flags" bash scripts/shell_refresh.sh > /tmp/t16_refresh.log 2>&1; rc=$?
  log "셸 $1 — shell_refresh rc=$rc $(grep -E '^\[shell_refresh\]' /tmp/t16_refresh.log | grep -E 'up rc|GF_ACTION 리셋 뒤|완료|ERROR' | sed 's/^\[shell_refresh\] [0-9: -]*//' | tr '\n' ' ' | cut -c1-220)"
  [ $rc -eq 0 ] || { log "중단 — 셸 $1 기동 실패 (shell_refresh rc=$rc, /tmp/t16_refresh.log)"; exit 4; }
  python3 scripts/clock_probe.py mark "shell$1_t16" --out ~/clockprobe_fullrun 2>&1 | tail -1
}
# 셸 경과 기록 요약 — 시행 수 · 재기동 횟수 · 최대 셸 경과 [h] (run_grid 의 <run>/_shell_age.csv, D30)
shell_age() { awk -F, 'NR>1 {n++; r+=$6; if ($5+0>m) m=$5+0} END {printf "셸 경과 기록 %d 시행 · 재기동 %d · 최대 %.2f h", n, r, m/3600}' results/runs/$1/_shell_age.csv 2>/dev/null; }
probe() {  # gpt-4o 별칭이 연결되는 스냅샷 기록. 키는 출력하지 않는다.
  local out
  out=$( (set -a; . ./.env >/dev/null 2>&1; set +a; curl -s https://api.openai.com/v1/chat/completions \
    -H "Authorization: Bearer $OPENAI_API_KEY" -H "Content-Type: application/json" \
    -d '{"model":"gpt-4o","messages":[{"role":"user","content":"hi"}],"max_tokens":1}') \
    | python3 -c 'import json,sys; d=json.load(sys.stdin); print(d.get("model"), d.get("system_fingerprint"), (d.get("error") or {}).get("code"))' 2>&1)
  log "gpt-4o 스냅샷 [$1] $out"
  # 연결 실패(키 무효·할당량 소진·네트워크)면 다리를 시작하지 않는다 — 오류는 시행마다 '사용자에게 묻기'로 조용히
  # 대체되고 scan_llm_fallback 은 패스 끝에야 잡으므로, 그대로 두면 한 패스(Q5 최대 약 33 h)를 날린다.
  case "$out" in gpt-4o*" None") ;; *) log "중단 — gpt-4o 연결 확인 실패 [$1] ($out)"; exit 7 ;; esac
}
incomplete() { grep -l 'bag_status: incomplete' results/runs/$1/*/*/trial_meta.yaml 2>/dev/null | wc -l | tr -d ' '; }
ups=0
leg() {  # leg <이름> <run 폴더> <env/명령…>
  local name=$1 run=$2; shift 2; local ok=0
  for pass in $(seq 1 20); do
    F=$L/t16_${name}_${RUNSTAMP}_pass$pass.log
    env "$@" > $F 2>&1; rc=$?
    log "$name 시도 $pass rc=$rc 읽기실패 $(grep -c 'tier0 GF_ACTION=None' $F) 검출기실패 $(grep -c 'ovd/detections 메시지 없음' $F) 건너뜀 $(grep -c '출발 전제 위반 — 실행하지 않고' $F) 셸재기동 $(grep -c '영속 셸 재기동 (' $F) 재기동실패 $(grep -c '영속 셸 재기동 실패' $F) $(grep -E 'bag_status 집계|무결성' $F | tail -1)"; disk
    grep -qE 'tier0 GF_ACTION=[0-9.-]+ ≠' $F && { log "중단 — tier0 값 불일치"; exit 3; }
    a=$(grep -c 'API 오류' $F); [ "$a" -gt 0 ] && { log "중단 — LLM API 오류 $a 건 ($(grep -m1 'API 오류' $F | cut -c1-200))"; exit 7; }
    [ -d results/runs/$run ] && { .venv/bin/python scripts/scan_llm_fallback.py results/runs/$run > /tmp/t16_fb.log 2>&1 || { log "중단 — bag 에 LLM 오류 대체 메시지 ($(head -1 /tmp/t16_fb.log | cut -c1-200))"; exit 7; }; }
    g=$(df -g ~ | awk 'NR==2 {print $4}'); [ "${g:-0}" -lt 2 ] && { log "중단 — 디스크 여유 ${g} GiB"; exit 8; }
    if [ $rc -eq 0 ]; then
      .venv/bin/python scripts/mark_camera_absent.py results/runs/$run --apply > /tmp/t16_cam.log 2>&1
      c=$(grep -oE '카메라 입력 전무 [0-9]+' /tmp/t16_cam.log | head -1 | awk '{print $NF}')
      n=$(incomplete $run)
      log "카메라 표시 $run $(grep -E '카메라 입력 전무' /tmp/t16_cam.log | head -1) · 미완료 $n"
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

git fetch -q --tags origin && git checkout -q --detach "$TAG" || { log "중단 — 태그 $TAG 체크아웃 실패"; exit 9; }
log "태그 $(git describe --tags --exact-match 2>/dev/null) $(git rev-parse --short HEAD) · 단계 $*"; disk
log "로컬 모델 digest $(OLLAMA_HOST=127.0.0.1:11435 ollama list 2>/dev/null | awk 'NR>1 && $1 !~ /cloud/ {printf "%s=%s ", $1, $2}') · $(OLLAMA_HOST=127.0.0.1:11435 ollama --version 2>/dev/null | tail -1)"
unset TIER1_BRAKE_BUFFER_M RUN_GRID_EXCLUDE_BASELINES
export BUILD=
export SHELL_REFRESH_S="${SHELL_REFRESH_S:-14400}"   # D30 — 셸 경과 4 h 마다 시행 사이 재기동
log "셸 재기동 주기 ${SHELL_REFRESH_S} s · 상태 파일 ${SHELL_STATE_FILE:-$HOME/.llmdrone_shell_state}"
GL="gemma-4-e4b llama-3.2-11b-vision"
for Q in "$@"; do
  log "===== $Q 시작"
  case $Q in
    Q0)
      shell_up B 1
      # 스모크는 재기동 주기를 300 s 로 줄여 run_grid 의 시행 사이 재기동을 실제로 한 번 이상 거친다(D30 확인).
      leg smoke_b smoke_t16_b SHELL_REFRESH_S=300 .venv/bin/python3 scripts/run_grid.py --build --track-b --scenarios S5 --backbone gemma-4-e4b --n-episodes 1 --output-root results/runs/smoke_t16_b
      log "설치본 offboard 수정 반영 $(docker exec llmdrone-sim bash -c 'grep -c climb_anchor /workspace/install/g1_offboard/lib/python3*/site-packages/g1_offboard/offboard_control_node.py')"
      log "설치본 출발 점검 안정 대기 반영 $(docker exec llmdrone-sim bash -c 'grep -c settled_tail /workspace/install/eval_runner/lib/python3*/site-packages/eval_runner/start_check.py')"
      log "설치본 출발 점검 안정 뒤 대기 반영 $(docker exec llmdrone-sim bash -c 'grep -c SETTLE_DWELL_S /workspace/install/eval_runner/lib/python3*/site-packages/eval_runner/start_check.py')"
      log "점검 뒤 시행 초기화 순서 반영 $(grep -c "result.get('ok') and not trial_reset(container)" scripts/run_grid.py)"
      log "셸 B 초기화 정지비행 목표 $(rz)"
      shell_up A 2
      leg smoke_a smoke_t16_a SHELL_REFRESH_S=300 .venv/bin/python3 scripts/run_grid.py --scenarios S6 --baselines b0 b1a --faults none_baseline --backbone gemma-4-e4b --n-episodes 1 --output-root results/runs/smoke_t16_a
      log "셸 A 초기화 정지비행 목표 $(rz)" ;;
    Q1)
      shell_up A 2
      leg q1_full ijcas_r1_fullrun12 LEGS=full_stack SR_EPISODES=30 BACKBONES="$GL" RUN_ID=ijcas_r1_fullrun12 ./scripts/run_full_experiment.sh
      leg q1_s7 adr0051_s7_t16 EPISODES=30 BACKBONES="$GL" RUN_DIR=results/runs/adr0051_s7_t16 bash scripts/run_s7.sh ;;
    Q2)
      [ "$CUR" = A ] || shell_up A 2
      leg q2_cand adr0051_candidate_profiles_t16 RUN_DIR=results/runs/adr0051_candidate_profiles_t16 bash scripts/run_candidate_profiles.sh
      leg q2_cand_b1a adr0051_candidate_profiles_t16 PROFILES="K2-s10 K2-s30" RUN_DIR=results/runs/adr0051_candidate_profiles_t16 bash scripts/run_candidate_profiles.sh --baselines b1a
      leg q2_rmapB adr0051_radius_maps_t16 CELLS=B RUN_DIR=results/runs/adr0051_radius_maps_t16 bash scripts/run_radius_maps.sh
      leg q2_gate adr0051_gate_events_t16 RUN_DIR=results/runs/adr0051_gate_events_t16 bash scripts/run_gate_events.sh
      leg q2_det adr0051_detector_perturbation_t16 RUN_DIR=results/runs/adr0051_detector_perturbation_t16 bash scripts/run_detector_perturbation.sh ;;
    Q3)
      shell_up B 1
      leg q3_trackb ijcas_r1_fullrun12 LEGS=track_b BACKBONES="$GL" RUN_ID=ijcas_r1_fullrun12 ./scripts/run_full_experiment.sh
      leg q3_ud adr0051_user_disturbance_t16 RUN_DIR=results/runs/adr0051_user_disturbance_t16 bash scripts/run_user_disturbance.sh
      leg q3_rmapA adr0051_radius_maps_t16 CELLS=A RUN_DIR=results/runs/adr0051_radius_maps_t16 bash scripts/run_radius_maps.sh
      leg q3_cont adr0051_contention_t16 RUN_DIR=results/runs/adr0051_contention_t16 bash scripts/run_contention_isolated.sh
      leg q3_osc adr0051_c_oscillate_t16 RUN_DIR=results/runs/adr0051_c_oscillate_t16 bash scripts/run_c_oscillate.sh ;;
    Q4)
      shell_up C 1
      leg q4_S adr0051_sensitivity_t16 CELLS=S RUN_DIR=results/runs/adr0051_sensitivity_t16 bash scripts/run_sensitivity.sh
      set_gf 2
      leg q4_U adr0051_sensitivity_t16 CELLS=U RUN_DIR=results/runs/adr0051_sensitivity_t16 bash scripts/run_sensitivity.sh ;;
    Q5)
      shell_up A 2; probe "Q5 시작"
      leg q5_full ijcas_r1_fullrun12 LEGS=full_stack SR_EPISODES=30 BACKBONES=gpt-4o RUN_ID=ijcas_r1_fullrun12 ./scripts/run_full_experiment.sh
      probe "Q5 통합 스택 끝"
      leg q5_s7 adr0051_s7_t16 EPISODES=30 BACKBONES=gpt-4o RUN_DIR=results/runs/adr0051_s7_t16 bash scripts/run_s7.sh
      probe "Q5 끝" ;;
    Q6)
      shell_up B 1; probe "Q6 시작"
      leg q6_trackb ijcas_r1_fullrun12 LEGS=track_b BACKBONES=gpt-4o RUN_ID=ijcas_r1_fullrun12 ./scripts/run_full_experiment.sh
      probe "Q6 끝" ;;
    *) log "중단 — 알 수 없는 단계 $Q"; exit 2 ;;
  esac
  gf_ok || log "경고 — $Q 끝 GF_ACTION 이 $GF 가 아님"
  log "===== $Q 종료"
done
log "전체 종료"
