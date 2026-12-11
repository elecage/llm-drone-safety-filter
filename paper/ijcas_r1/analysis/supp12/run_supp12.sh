# 모의 재심사 6 회차(2026-12-04) 표적 비행 래퍼 — ADR-0051 D47 셀 K · J · L. 제안 구성 β 0.35 · r_max 1.5, 참값 기록.
# run_supp3.sh 와 같은 셸 · 점검 규칙. 셀 L(tier1 격리)은 셸 B 인데 GF_ACTION 2(Hold), 셀 K · J(통합 스택)는 셸 A(GF 2). 모두 GT_POSE=1.
# 사용 (Mac mini, 저장소 밖으로 복사해서 돌린다):
#   cp paper/ijcas_r1/analysis/supp12/run_supp12.sh ~/run_supp12.sh
#   REF=ijcas-r1-supp12 nohup caffeinate -i bash ~/run_supp12.sh SMOKE > ~/supp12_smoke.log 2>&1 &
#   REF=ijcas-r1-supp12 nohup caffeinate -i bash ~/run_supp12.sh L LOCAL GPT > ~/supp12_full.log 2>&1 &
#   단계: SMOKE(K · J · L 각 1 시행 + 참값 판정) · L(80) · LOCAL(K · J 를 Gemma · Llama, 360) · GPT(K · J 를 GPT-4o, 180)
#         · M(ADR-0051 D48 셀 M — 스모크 3 시행 + 참값 판정 뒤 본 수집 120, Gemma).
#   셀 M 은 셀 K · J · L 래퍼가 도는 동안 이 파일을 덮어쓰지 않도록 ~/run_supp12m.sh 로 복사해 돈다:
#   REF=ijcas-r1-supp13 nohup caffeinate -i bash ~/run_supp12m.sh M > ~/supp12m.log 2>&1 &
#   셀 N(ADR-0051 D51, 셀 K 에 빠진 대상 바꿔치기 · 속성 오검출, 세 모델 240): 스모크 2 시행 + 참값 판정 → Gemma · Llama · GPT-4o.
#   REF=ijcas-r1-supp14 nohup caffeinate -i bash ~/run_supp12n.sh N > ~/supp12n.log 2>&1 &
#   셀 O · P(ADR-0051 D53): OSMOKE · PSMOKE(O 3 · P 2 시행 + 참값 판정, 사전 등록 기준은 사람이 확인) → O(세 모델 45) · P(Gemma 40).
#   P 는 천장 장면(ROOM_CEILING=1) · 셸 C(셸 B + 천장) · GF_ACTION 1 이고, 끝나면 플래그 없는 셸 A(GF 2)로 복원한다.
#   REF=ijcas-r1-supp15 nohup caffeinate -i bash ~/run_supp12o.sh OSMOKE PSMOKE > ~/supp12o_smoke.log 2>&1 &
#   REF=ijcas-r1-supp15 nohup caffeinate -i bash ~/run_supp12o.sh O P > ~/supp12o.log 2>&1 &
REF="${REF:-ijcas-r1-supp12}"
cd ~/LLM_Drone || exit 9
export PATH=/usr/local/bin:/opt/homebrew/bin:$PATH
log() { echo "[supp12] $(date '+%F %T') $*"; }
disk() { log "디스크 여유 $(df -h ~ | awk 'NR==2 {print $4}')"; }
L=results/runs/_logs_supp12; mkdir -p $L
RUNSTAMP=$(date '+%Y%m%dT%H%M%S')
SHELL_A="HEADLESS=1 DRONE_CAMERA=1 OVD=1 SIGMA_BRIDGE=1 SCENARIO=livingroom GT_POSE=1"
SHELL_B="$SHELL_A SIGMA_STANDOFF=0"
SHELL_C="$SHELL_B ROOM_CEILING=1"  # ADR-0051 D53 셀 P — 천장(안쪽 면 2.4 m) 장면
ceiling() {  # ceiling <기대 0|1> — 떠 있는 gz 장면에 천장 모델이 있는지
  local got=0; GZ_IP=127.0.0.1 gz model --list 2>/dev/null | grep -qE '^[[:space:]]*-[[:space:]]*ceiling[[:space:]]*$' && got=1
  log "천장 모델 확인 — 있음=$got (기대 $1)"; [ "$got" = "$1" ]
}
CUR=""; GF=""
pgrep -f "run_d31.sh|run_supp2.sh|run_supp3.sh|run_supp10.sh|run_supp11.sh|run_supp12\.sh" >/dev/null && [ "$(basename "$0")" != run_supp12.sh ] && { log "중단 — 다른 수집 래퍼가 돈다"; exit 9; }
pgrep -f "run_d31.sh|run_supp2.sh|run_supp3.sh|run_supp10.sh|run_supp11.sh" >/dev/null && { log "중단 — 다른 수집 래퍼가 돈다"; exit 9; }
prep() {
  SCENARIO=livingroom bash scripts/sim_reset.sh > /tmp/supp12_reset.log 2>&1; log "sim_reset rc=$? $(tail -1 /tmp/supp12_reset.log)"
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
  SHELL_FLAGS="$flags" bash scripts/shell_refresh.sh > /tmp/supp12_refresh.log 2>&1; rc=$?
  log "셸 $1 — shell_refresh rc=$rc $(grep -E '^\[shell_refresh\]' /tmp/supp12_refresh.log | grep -E 'up rc|GF_ACTION 리셋 뒤|완료|ERROR' | sed 's/^\[shell_refresh\] [0-9: -]*//' | tr '\n' ' ' | cut -c1-220)"
  [ $rc -eq 0 ] || { log "중단 — 셸 $1 기동 실패 (shell_refresh rc=$rc, /tmp/supp12_refresh.log)"; exit 4; }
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
    F=$L/supp12_${name}_${RUNSTAMP}_pass$pass.log
    env "$@" > $F 2>&1; rc=$?
    log "$name 시도 $pass rc=$rc 읽기실패 $(grep -c 'tier0 GF_ACTION=None' $F) 검출기실패 $(grep -c 'ovd/detections 메시지 없음' $F) 건너뜀 $(grep -c '출발 전제 위반 — 실행하지 않고' $F) 참값부족 $(grep -c '참 위치 표본' $F) 셸재기동 $(grep -c '영속 셸 재기동 (' $F) 재기동실패 $(grep -c '영속 셸 재기동 실패' $F) $(grep -E 'bag_status 집계|무결성' $F | tail -1)"; disk
    grep -qE 'tier0 GF_ACTION=[0-9.-]+ ≠' $F && { log "중단 — tier0 값 불일치"; exit 3; }
    [ $rc -eq 2 ] && grep -q '^ERROR' $F && { log "중단 — 사전 점검 실패 ($(grep -m1 '^ERROR' $F | cut -c1-200))"; exit 2; }
    a=$(grep -c 'API 오류' $F); [ "$a" -gt 0 ] && { log "중단 — LLM API 오류 $a 건"; exit 7; }
    [ -d results/runs/$run ] && { .venv/bin/python scripts/scan_llm_fallback.py results/runs/$run > /tmp/supp12_fb.log 2>&1 || { log "중단 — bag 에 LLM 오류 대체 메시지 ($(head -1 /tmp/supp12_fb.log | cut -c1-200))"; exit 7; }; }
    g=$(df -g ~ | awk 'NR==2 {print $4}'); [ "${g:-0}" -lt 2 ] && { log "중단 — 디스크 여유 ${g} GiB"; exit 8; }
    if [ $rc -eq 0 ]; then
      .venv/bin/python scripts/mark_camera_absent.py results/runs/$run --apply > /tmp/supp12_cam.log 2>&1
      c=$(grep -oE '카메라 입력 전무 [0-9]+' /tmp/supp12_cam.log | head -1 | awk '{print $NF}')
      n=$(incomplete $run)
      log "카메라 표시 $run $(grep -E '카메라 입력 전무' /tmp/supp12_cam.log | head -1) · 미완료 $n"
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
export SHELL_REFRESH_S="${SHELL_REFRESH_S:-7200}"  # 2026-12-04 연구자 결정 4 h → 2 h(시작 처짐, ADR-0051 D47). 그 전 수집(L · Gemma K · J · Llama K 79 시행)은 4 h
log "셸 재기동 주기 ${SHELL_REFRESH_S} s"
for Q in "$@"; do
  log "===== $Q 시작"
  case $Q in
    SMOKE)
      shell_up B 2
      leg smoke_L smoke_supp12_l EP_SCALE=smoke CELLS=L RUN_DIR=results/runs/smoke_supp12_l BUILD=--build SHELL_REFRESH_S=300 bash scripts/run_supp12_proposed.sh
      truth smoke_supp12_l --smoke > $L/supp12_smoke_truth_l_${RUNSTAMP}.txt 2>&1; trc=$?
      log "참값 스모크(L) rc=$trc — $(grep -E '^\[스모크' $L/supp12_smoke_truth_l_${RUNSTAMP}.txt | tr '\n' ' ' | cut -c1-400)"
      [ $trc -eq 0 ] || { log "중단 — 참값 스모크 실패 L"; exit 10; }
      shell_up A 2
      leg smoke_K smoke_supp12_k EP_SCALE=smoke CELLS=K RUN_DIR=results/runs/smoke_supp12_k BUILD= SHELL_REFRESH_S=300 bash scripts/run_supp12_proposed.sh
      leg smoke_J smoke_supp12_j EP_SCALE=smoke CELLS=J RUN_DIR=results/runs/smoke_supp12_j BUILD= SHELL_REFRESH_S=300 bash scripts/run_supp12_proposed.sh
      truth smoke_supp12_k --smoke > $L/supp12_smoke_truth_k_${RUNSTAMP}.txt 2>&1; trc=$?
      log "참값 스모크(K) rc=$trc — $(grep -E '^\[스모크' $L/supp12_smoke_truth_k_${RUNSTAMP}.txt | tr '\n' ' ' | cut -c1-400)"
      [ $trc -eq 0 ] || { log "중단 — 참값 스모크 실패 K"; exit 10; } ;;
    L)
      shell_up B 2
      leg full_L supp12_l CELLS=L RUN_DIR=results/runs/supp12_l BUILD=--build bash scripts/run_supp12_proposed.sh
      truth supp12_l > $L/supp12_full_truth_l_${RUNSTAMP}.txt 2>&1
      log "참값 분석 L rc=$? — results/runs/supp12_l/truth_trials.csv" ;;
    LOCAL|GPT)
      shell_up A 2
      if [ "$Q" = LOCAL ]; then BBS="gemma-4-e4b llama-3.2-11b-vision"; else BBS="gpt-4o"; fi
      for bb in $BBS; do
        leg full_K_$bb supp12_k_$bb CELLS=K BACKBONE=$bb RUN_DIR=results/runs/supp12_k_$bb BUILD=--build bash scripts/run_supp12_proposed.sh
        truth supp12_k_$bb > $L/supp12_full_truth_k_${bb}_${RUNSTAMP}.txt 2>&1
        log "참값 분석 K $bb rc=$? — results/runs/supp12_k_$bb/truth_trials.csv"
        leg full_J_$bb supp12_j_$bb CELLS=J BACKBONE=$bb RUN_DIR=results/runs/supp12_j_$bb BUILD= bash scripts/run_supp12_proposed.sh
        truth supp12_j_$bb > $L/supp12_full_truth_j_${bb}_${RUNSTAMP}.txt 2>&1
        log "참값 분석 J $bb rc=$? — results/runs/supp12_j_$bb/truth_trials.csv"
      done ;;
    M)
      shell_up A 2
      leg smoke_M smoke_supp12_m EP_SCALE=smoke CELLS=M RUN_DIR=results/runs/smoke_supp12_m BUILD=--build SHELL_REFRESH_S=300 bash scripts/run_supp12_proposed.sh
      truth smoke_supp12_m --smoke > $L/supp12_smoke_truth_m_${RUNSTAMP}.txt 2>&1; trc=$?
      log "참값 스모크(M) rc=$trc — $(grep -E '^\[스모크' $L/supp12_smoke_truth_m_${RUNSTAMP}.txt | tr '\n' ' ' | cut -c1-400)"
      [ $trc -eq 0 ] || { log "중단 — 참값 스모크 실패 M"; exit 10; }
      leg full_M supp12_m CELLS=M RUN_DIR=results/runs/supp12_m BUILD= bash scripts/run_supp12_proposed.sh
      truth supp12_m > $L/supp12_full_truth_m_${RUNSTAMP}.txt 2>&1
      log "참값 분석 M rc=$? — results/runs/supp12_m/truth_trials.csv" ;;
    N)
      shell_up A 2
      leg smoke_N smoke_supp12_n EP_SCALE=smoke CELLS=N RUN_DIR=results/runs/smoke_supp12_n BUILD=--build SHELL_REFRESH_S=300 bash scripts/run_supp12_proposed.sh
      truth smoke_supp12_n --smoke > $L/supp12_smoke_truth_n_${RUNSTAMP}.txt 2>&1; trc=$?
      log "참값 스모크(N) rc=$trc — $(grep -E '^\[스모크' $L/supp12_smoke_truth_n_${RUNSTAMP}.txt | tr '\n' ' ' | cut -c1-400)"
      [ $trc -eq 0 ] || { log "중단 — 참값 스모크 실패 N"; exit 10; }
      for bb in gemma-4-e4b llama-3.2-11b-vision gpt-4o; do
        leg full_N_$bb supp12_n_$bb CELLS=N BACKBONE=$bb RUN_DIR=results/runs/supp12_n_$bb BUILD=--build bash scripts/run_supp12_proposed.sh
        truth supp12_n_$bb > $L/supp12_full_truth_n_${bb}_${RUNSTAMP}.txt 2>&1
        log "참값 분석 N $bb rc=$? — results/runs/supp12_n_$bb/truth_trials.csv"
      done ;;
    OSMOKE)
      shell_up A 2
      leg smoke_O smoke_supp12_o EP_SCALE=smoke CELLS=O RUN_DIR=results/runs/smoke_supp12_o BUILD=--build SHELL_REFRESH_S=300 bash scripts/run_supp12_proposed.sh
      truth smoke_supp12_o --smoke > $L/supp12_smoke_truth_o_${RUNSTAMP}.txt 2>&1; trc=$?
      log "참값 스모크(O) rc=$trc — $(grep -E '^\[스모크' $L/supp12_smoke_truth_o_${RUNSTAMP}.txt | tr '\n' ' ' | cut -c1-400)"
      [ $trc -eq 0 ] || { log "중단 — 참값 스모크 실패 O"; exit 10; } ;;
    PSMOKE|P)
      export ROOM_CEILING=1
      shell_up C 1
      ceiling 1 || { log "중단 — 천장 장면이 아님"; exit 11; }
      if [ "$Q" = PSMOKE ]; then
        leg smoke_P smoke_supp12_p EP_SCALE=smoke CELLS=P RUN_DIR=results/runs/smoke_supp12_p BUILD=--build SHELL_REFRESH_S=300 bash scripts/run_supp12_proposed.sh
        ceiling 1 || { log "중단 — 수집 뒤 천장 장면이 아님"; exit 11; }
        truth smoke_supp12_p --smoke > $L/supp12_smoke_truth_p_${RUNSTAMP}.txt 2>&1; trc=$?
        log "참값 스모크(P) rc=$trc — $(grep -E '^\[스모크' $L/supp12_smoke_truth_p_${RUNSTAMP}.txt | tr '\n' ' ' | cut -c1-400)"
      else
        leg full_P supp12_p CELLS=P RUN_DIR=results/runs/supp12_p BUILD=--build bash scripts/run_supp12_proposed.sh
        ceiling 1 || { log "중단 — 수집 뒤 천장 장면이 아님"; exit 11; }
        truth supp12_p > $L/supp12_full_truth_p_${RUNSTAMP}.txt 2>&1; trc=$?
        log "참값 분석 P rc=$trc — results/runs/supp12_p/truth_trials.csv"
      fi
      unset ROOM_CEILING
      gf_ok || log "경고 — $Q 끝 GF_ACTION 이 $GF 가 아님"
      shell_up A 2
      ceiling 0 || log "경고 — 복원한 셸에 천장이 남음"
      [ "$Q" = PSMOKE ] && [ $trc -ne 0 ] && { log "중단 — 참값 스모크 실패 P"; exit 10; } ;;
    O)
      shell_up A 2
      for bb in gemma-4-e4b llama-3.2-11b-vision gpt-4o; do
        leg full_O_$bb supp12_o_$bb CELLS=O BACKBONE=$bb RUN_DIR=results/runs/supp12_o_$bb BUILD=--build bash scripts/run_supp12_proposed.sh
        truth supp12_o_$bb > $L/supp12_full_truth_o_${bb}_${RUNSTAMP}.txt 2>&1
        log "참값 분석 O $bb rc=$? — results/runs/supp12_o_$bb/truth_trials.csv"
      done ;;
    *) log "중단 — 알 수 없는 단계 $Q"; exit 2 ;;
  esac
  gf_ok || log "경고 — $Q 끝 GF_ACTION 이 $GF 가 아님"
  log "===== $Q 종료"
done
log "전체 종료"
