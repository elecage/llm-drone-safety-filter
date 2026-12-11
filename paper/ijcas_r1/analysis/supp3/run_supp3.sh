# 모의 재심사 4 회차(2026-12-01) 셀 A 수집 래퍼 — β 0.35 · r_max 1.5(따름정리 5 버퍼 조건을 측정 오차로 맞춤), 참값 기록.
# run_supp2.sh 와 같은 셸 · 점검 규칙. 셀 F(tier1 격리)는 셸 B, 셀 U(통합 스택 소파 장면)는 셸 A, 둘 다 GT_POSE=1.
# 사용 (Mac mini, 저장소 밖으로 복사해서 돌린다):
#   cp paper/ijcas_r1/analysis/supp3/run_supp3.sh ~/run_supp3.sh
#   REF=ijcas-r1-supp3 nohup caffeinate -i bash ~/run_supp3.sh SMOKE > ~/supp3_smoke.log 2>&1 &   # 스모크(4 시행 + 참값 판정)
#   REF=ijcas-r1-supp3 nohup caffeinate -i bash ~/run_supp3.sh FULL > ~/supp3_full.log 2>&1 &     # 본 수집(100 시행)
REF="${REF:-ijcas-r1-supp3}"
cd ~/LLM_Drone || exit 9
export PATH=/usr/local/bin:/opt/homebrew/bin:$PATH
log() { echo "[supp3] $(date '+%F %T') $*"; }
disk() { log "디스크 여유 $(df -h ~ | awk 'NR==2 {print $4}')"; }
L=results/runs/_logs_supp3; mkdir -p $L
RUNSTAMP=$(date '+%Y%m%dT%H%M%S')
SHELL_A="HEADLESS=1 DRONE_CAMERA=1 OVD=1 SIGMA_BRIDGE=1 SCENARIO=livingroom GT_POSE=1"
SHELL_B="$SHELL_A SIGMA_STANDOFF=0"
CUR=""; GF=""
pgrep -f "run_d31.sh|run_supp2.sh" >/dev/null && { log "중단 — 다른 수집 래퍼가 돈다"; exit 9; }
prep() {
  SCENARIO=livingroom bash scripts/sim_reset.sh > /tmp/supp3_reset.log 2>&1; log "sim_reset rc=$? $(tail -1 /tmp/supp3_reset.log)"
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
  SHELL_FLAGS="$flags" bash scripts/shell_refresh.sh > /tmp/supp3_refresh.log 2>&1; rc=$?
  log "셸 $1 — shell_refresh rc=$rc $(grep -E '^\[shell_refresh\]' /tmp/supp3_refresh.log | grep -E 'up rc|GF_ACTION 리셋 뒤|완료|ERROR' | sed 's/^\[shell_refresh\] [0-9: -]*//' | tr '\n' ' ' | cut -c1-220)"
  [ $rc -eq 0 ] || { log "중단 — 셸 $1 기동 실패 (shell_refresh rc=$rc, /tmp/supp3_refresh.log)"; exit 4; }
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
    F=$L/supp3_${name}_${RUNSTAMP}_pass$pass.log
    env "$@" > $F 2>&1; rc=$?
    log "$name 시도 $pass rc=$rc 읽기실패 $(grep -c 'tier0 GF_ACTION=None' $F) 검출기실패 $(grep -c 'ovd/detections 메시지 없음' $F) 건너뜀 $(grep -c '출발 전제 위반 — 실행하지 않고' $F) 참값부족 $(grep -c '참 위치 표본' $F) 셸재기동 $(grep -c '영속 셸 재기동 (' $F) 재기동실패 $(grep -c '영속 셸 재기동 실패' $F) $(grep -E 'bag_status 집계|무결성' $F | tail -1)"; disk
    grep -qE 'tier0 GF_ACTION=[0-9.-]+ ≠' $F && { log "중단 — tier0 값 불일치"; exit 3; }
    [ $rc -eq 2 ] && grep -q '^ERROR' $F && { log "중단 — 사전 점검 실패 ($(grep -m1 '^ERROR' $F | cut -c1-200))"; exit 2; }
    a=$(grep -c 'API 오류' $F); [ "$a" -gt 0 ] && { log "중단 — LLM API 오류 $a 건"; exit 7; }
    [ -d results/runs/$run ] && { .venv/bin/python scripts/scan_llm_fallback.py results/runs/$run > /tmp/supp3_fb.log 2>&1 || { log "중단 — bag 에 LLM 오류 대체 메시지 ($(head -1 /tmp/supp3_fb.log | cut -c1-200))"; exit 7; }; }
    g=$(df -g ~ | awk 'NR==2 {print $4}'); [ "${g:-0}" -lt 2 ] && { log "중단 — 디스크 여유 ${g} GiB"; exit 8; }
    if [ $rc -eq 0 ]; then
      .venv/bin/python scripts/mark_camera_absent.py results/runs/$run --apply > /tmp/supp3_cam.log 2>&1
      c=$(grep -oE '카메라 입력 전무 [0-9]+' /tmp/supp3_cam.log | head -1 | awk '{print $NF}')
      n=$(incomplete $run)
      log "카메라 표시 $run $(grep -E '카메라 입력 전무' /tmp/supp3_cam.log | head -1) · 미완료 $n"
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
      shell_up B 1
      leg smoke_F smoke_supp3_f EP_SCALE=smoke CELLS=F RUN_DIR=results/runs/smoke_supp3_f BUILD=--build SHELL_REFRESH_S=300 bash scripts/run_supp3_beta.sh
      truth smoke_supp3_f --smoke > $L/supp3_smoke_truth_f_${RUNSTAMP}.txt 2>&1; trc=$?
      log "참값 스모크(F) rc=$trc — $(grep -E '^\[스모크' $L/supp3_smoke_truth_f_${RUNSTAMP}.txt | tr '\n' ' ' | cut -c1-400)"
      [ $trc -eq 0 ] || { log "중단 — 참값 스모크 실패 F ($L/supp3_smoke_truth_f_${RUNSTAMP}.txt)"; exit 10; }
      shell_up A 2
      leg smoke_U smoke_supp3_u EP_SCALE=smoke CELLS=U RUN_DIR=results/runs/smoke_supp3_u BUILD= SHELL_REFRESH_S=300 bash scripts/run_supp3_beta.sh
      truth smoke_supp3_u --smoke > $L/supp3_smoke_truth_u_${RUNSTAMP}.txt 2>&1; trc=$?
      log "참값 스모크(U) rc=$trc — $(grep -E '^\[스모크' $L/supp3_smoke_truth_u_${RUNSTAMP}.txt | tr '\n' ' ' | cut -c1-400)" ;;
    FULL)
      shell_up B 1
      leg full_F supp3_f CELLS=F RUN_DIR=results/runs/supp3_f BUILD=--build bash scripts/run_supp3_beta.sh
      truth supp3_f > $L/supp3_full_truth_f_${RUNSTAMP}.txt 2>&1
      log "참값 분석 F rc=$? — results/runs/supp3_f/truth_trials.csv"
      shell_up A 2
      leg full_U supp3_u CELLS=U RUN_DIR=results/runs/supp3_u BUILD= bash scripts/run_supp3_beta.sh
      truth supp3_u > $L/supp3_full_truth_u_${RUNSTAMP}.txt 2>&1
      log "참값 분석 U rc=$? — results/runs/supp3_u/truth_trials.csv" ;;
    *) log "중단 — 알 수 없는 단계 $Q"; exit 2 ;;
  esac
  gf_ok || log "경고 — $Q 끝 GF_ACTION 이 $GF 가 아님"
  log "===== $Q 종료"
done
log "전체 종료"
