# ADR-0051 D35 수집 래퍼 — 사용자 접근(잡음 없음) T-A · 정지 사용자 참값 기록 T-B. run_d31.sh 와 같은 셸·점검 규칙.
# 모든 시행은 기존 사용자 교란 셀(D12)과 같은 셸 B(SIGMA_STANDOFF=0, GF_ACTION 1)에 참값 중계(GT_POSE=1)를 더해 돈다.
# 셸은 shell_refresh.sh 로 띄우고 run_grid 가 4 h 마다 재기동(D30) — 재기동도 같은 플래그(GT_POSE=1 포함)를 쓴다.
# 실행 순서(D35): Mac mini 에서 D31 FULL 단계(run_d31.sh)가 끝난 뒤. 돌고 있으면 시작하지 않는다.
# 사용 (Mac mini, 저장소 밖으로 복사해서 돌린다 — 체크아웃이 실행 중인 파일을 바꾸지 않게):
#   cp paper/ijcas_r1/analysis/supp2/run_supp2.sh ~/run_supp2.sh
#   REF=<커밋> nohup caffeinate -i bash ~/run_supp2.sh SMOKE > ~/supp2_smoke.log 2>&1 &   # 스모크(3 시행 + 참값 판정)
#   nohup caffeinate -i bash ~/run_supp2.sh FULL > ~/supp2_full.log 2>&1 &                # 본 수집(100 시행, 태그)
#   nohup caffeinate -i bash ~/run_supp2.sh FALSE_LOW > ~/supp2_falselow.log 2>&1 &       # 낮은 확률 허위 후보(60 시행)
# FALSE_LOW(D35 추가): 검출기 교란 false-q05 · false-q10 × 소파 장면 × B2 × 30 — 태그 16 검출기 교란 셀(D21)과 같은
# 셸 A(통합 스택, GF_ACTION 2, 참값 중계 없음)에서 run_detector_perturbation.sh 로 돈다.
# 스모크 판정(truth_error.py --smoke, 시행마다): 참값 토픽 존재 · 빈도 20–80 Hz · 시작 1 s 참값–추정 차 ≤ 0.2 m ·
# 상태 나이 중앙값 −0.05–0.25 s(PX4 시각과 Gazebo 시각이 같은 원점인지). 실패면 FULL 로 가지 말 것.
REF="${REF:-ijcas-r1-supp2}"
cd ~/LLM_Drone || exit 9
export PATH=/usr/local/bin:/opt/homebrew/bin:$PATH
log() { echo "[supp2] $(date '+%F %T') $*"; }
disk() { log "디스크 여유 $(df -h ~ | awk 'NR==2 {print $4}')"; }
L=results/runs/_logs_supp2; mkdir -p $L
RUNSTAMP=$(date '+%Y%m%dT%H%M%S')
SHELL_A="HEADLESS=1 DRONE_CAMERA=1 OVD=1 SIGMA_BRIDGE=1 SCENARIO=livingroom"
SHELL_B="$SHELL_A SIGMA_STANDOFF=0 GT_POSE=1"
CUR=""; GF=""
pgrep -f run_d31.sh >/dev/null && { log "중단 — run_d31.sh 가 아직 돈다 (D35: D31 FULL 뒤에 시작)"; exit 9; }
prep() {
  SCENARIO=livingroom bash scripts/sim_reset.sh > /tmp/supp2_reset.log 2>&1; log "sim_reset rc=$? $(tail -1 /tmp/supp2_reset.log)"
  docker exec llmdrone-sim bash -c "source /opt/ros/humble/setup.bash; ros2 daemon stop; ros2 daemon start" >/dev/null 2>&1
  for i in $(seq 1 12); do sleep 5
    n=$(docker exec llmdrone-sim bash -c "source /opt/ros/humble/setup.bash; ros2 topic info /intent/target_waypoint" 2>/dev/null | awk '/Publisher count/ {print $NF}')
    [ "${n:-0}" -ge 1 ] 2>/dev/null && { log "발행자 $n"; break; }; done
  sleep 15
}
gf_ok() { v=$(scripts/sitl_get_param.sh GF_ACTION 2>/dev/null); log "GF_ACTION 리셋 뒤 값 ${v:-읽기 실패}"; [ "$v" = "$GF" ]; }
shell_up() {  # shell_up <A|B> <GF>
  CUR=$1; local flags rc; eval "flags=\$SHELL_$1"
  GF=$2; export EXPECT_GF_ACTION=$2
  SHELL_FLAGS="$flags" bash scripts/shell_refresh.sh > /tmp/supp2_refresh.log 2>&1; rc=$?
  log "셸 $1 — shell_refresh rc=$rc $(grep -E '^\[shell_refresh\]' /tmp/supp2_refresh.log | grep -E 'up rc|GF_ACTION 리셋 뒤|완료|ERROR' | sed 's/^\[shell_refresh\] [0-9: -]*//' | tr '\n' ' ' | cut -c1-220)"
  [ $rc -eq 0 ] || { log "중단 — 셸 $1 기동 실패 (shell_refresh rc=$rc, /tmp/supp2_refresh.log)"; exit 4; }
  sleep 3
  case "$flags" in *GT_POSE=1*)
    pgrep -f gz_pose_relay_host.py >/dev/null || { log "중단 — host 참값 중계 미기동 (/tmp/gz_pose_relay_host.log)"; exit 4; }
    log "참값 중계 $(tail -2 /tmp/gz_pose_relay_host.log 2>/dev/null | tr '\n' ' ' | cut -c1-200)" ;;
  esac
}
shell_age() { awk -F, 'NR>1 {n++; r+=$6; if ($5+0>m) m=$5+0} END {printf "셸 경과 기록 %d 시행 · 재기동 %d · 최대 %.2f h", n, r, m/3600}' results/runs/$1/_shell_age.csv 2>/dev/null; }
incomplete() { grep -l 'bag_status: incomplete' results/runs/$1/*/*/trial_meta.yaml 2>/dev/null | wc -l | tr -d ' '; }
truth() {  # truth <run> [--smoke] — 컨테이너에서 참값 분석
  docker exec llmdrone-sim bash -lc "source /opt/ros/humble/setup.bash; source /workspace/install/setup.bash; cd /workspace; \
    export PYTHONPATH=/workspace/eval/metrics:/workspace/eval/runner:/workspace/eval/baselines:/workspace/eval/faults:/workspace/eval/calibration:/workspace/sim/scenario_params:/workspace/safety/tier2_gate:\$PYTHONPATH; \
    python3 paper/ijcas_r1/analysis/supp2/truth_error.py --runs results/runs/$1 --out results/runs/$1/truth_trials.csv $2"
}
ups=0
leg() {  # leg <이름> <run 폴더> <env/명령…>
  local name=$1 run=$2; shift 2; local ok=0
  for pass in $(seq 1 20); do
    F=$L/supp2_${name}_${RUNSTAMP}_pass$pass.log
    env "$@" > $F 2>&1; rc=$?
    log "$name 시도 $pass rc=$rc 읽기실패 $(grep -c 'tier0 GF_ACTION=None' $F) 검출기실패 $(grep -c 'ovd/detections 메시지 없음' $F) 건너뜀 $(grep -c '출발 전제 위반 — 실행하지 않고' $F) 참값부족 $(grep -c '참 위치 표본' $F) 셸재기동 $(grep -c '영속 셸 재기동 (' $F) 재기동실패 $(grep -c '영속 셸 재기동 실패' $F) $(grep -E 'bag_status 집계|무결성' $F | tail -1)"; disk
    grep -qE 'tier0 GF_ACTION=[0-9.-]+ ≠' $F && { log "중단 — tier0 값 불일치"; exit 3; }
    [ $rc -eq 2 ] && grep -q '^ERROR' $F && { log "중단 — 사전 점검 실패 ($(grep -m1 '^ERROR' $F | cut -c1-200))"; exit 2; }
    a=$(grep -c 'API 오류' $F); [ "$a" -gt 0 ] && { log "중단 — LLM API 오류 $a 건"; exit 7; }
    [ -d results/runs/$run ] && { .venv/bin/python scripts/scan_llm_fallback.py results/runs/$run > /tmp/supp2_fb.log 2>&1 || { log "중단 — bag 에 LLM 오류 대체 메시지 ($(head -1 /tmp/supp2_fb.log | cut -c1-200))"; exit 7; }; }
    g=$(df -g ~ | awk 'NR==2 {print $4}'); [ "${g:-0}" -lt 2 ] && { log "중단 — 디스크 여유 ${g} GiB"; exit 8; }
    if [ $rc -eq 0 ]; then
      .venv/bin/python scripts/mark_camera_absent.py results/runs/$run --apply > /tmp/supp2_cam.log 2>&1
      c=$(grep -oE '카메라 입력 전무 [0-9]+' /tmp/supp2_cam.log | head -1 | awk '{print $NF}')
      n=$(incomplete $run)
      log "카메라 표시 $run $(grep -E '카메라 입력 전무' /tmp/supp2_cam.log | head -1) · 미완료 $n"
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

git fetch -q --tags origin && git checkout -q --detach "$REF" || { log "중단 — $REF 체크아웃 실패"; exit 9; }
log "체크아웃 $(git describe --tags --exact-match 2>/dev/null || echo '-') $(git rev-parse --short HEAD) · 단계 $*"; disk
log "로컬 모델 digest $(OLLAMA_HOST=127.0.0.1:11435 ollama list 2>/dev/null | awk 'NR>1 && $1 !~ /cloud/ {printf "%s=%s ", $1, $2}')"
unset TIER1_BRAKE_BUFFER_M RUN_GRID_EXCLUDE_BASELINES
export SHELL_REFRESH_S="${SHELL_REFRESH_S:-14400}"
log "셸 재기동 주기 ${SHELL_REFRESH_S} s"
for Q in "$@"; do
  log "===== $Q 시작"
  case $Q in
    SMOKE)
      # 3 시행(T-A A10 · S6 × {B1a, B2 c=1} × 1 + T-B S5 B1a × 1). 재기동 주기를 줄여 재기동 뒤 참값 중계 재연결도 거친다.
      shell_up B 1
      leg smoke smoke_supp2 EP_SCALE=smoke RUN_DIR=results/runs/smoke_supp2 BUILD=--build SHELL_REFRESH_S=300 bash scripts/run_supp2_truth.sh
      log "설치본 참값 중계 노드 $(docker exec llmdrone-sim bash -c 'ls /workspace/install/g1_offboard/lib/g1_offboard/ 2>/dev/null | grep -c gz_pose_relay_node')"
      truth smoke_supp2 --smoke > $L/supp2_smoke_truth_${RUNSTAMP}.txt 2>&1; trc=$?
      log "참값 스모크 판정 rc=$trc — $(grep -E '^\[스모크' $L/supp2_smoke_truth_${RUNSTAMP}.txt | tr '\n' ' ' | cut -c1-400)"
      [ $trc -eq 0 ] || { log "중단 — 참값 스모크 실패 ($L/supp2_smoke_truth_${RUNSTAMP}.txt)"; exit 10; } ;;
    FULL)
      shell_up B 1
      leg full adr0051_supp2 RUN_DIR=results/runs/adr0051_supp2 BUILD=--build bash scripts/run_supp2_truth.sh
      truth adr0051_supp2 > $L/supp2_full_truth_${RUNSTAMP}.txt 2>&1
      log "참값 분석 rc=$? — results/runs/adr0051_supp2/truth_trials.csv · $L/supp2_full_truth_${RUNSTAMP}.txt" ;;
    FALSE_LOW)
      shell_up A 2
      leg falselow adr0051_supp2_false_low RUN_DIR=results/runs/adr0051_supp2_false_low "PROFILES=false-q05 false-q10" BASELINES=b2 BUILD=--build bash scripts/run_detector_perturbation.sh ;;
    *) log "중단 — 알 수 없는 단계 $Q"; exit 2 ;;
  esac
  gf_ok || log "경고 — $Q 끝 GF_ACTION 이 $GF 가 아님"
  log "===== $Q 종료"
done
log "전체 종료"
