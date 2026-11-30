# ADR-0051 D31 수집 래퍼 — 중간 고정 마진 (가) · 제동 버퍼 비율 β 민감도 (나). run_t16.sh 와 같은 셸·점검 규칙.
# 셀 U·A(통합 스택)는 본실험 통합 스택과 같은 셸 A(GF_ACTION 2), 셀 F·S(tier1 격리)는 본실험 하한 검증과 같은
# 셸 B(SIGMA_STANDOFF=0, GF_ACTION 1)에서 돈다. 셸은 shell_refresh.sh 로 띄우고 run_grid 가 4 h 마다 재기동(D30).
# 사용 (Mac mini, 저장소 밖으로 복사해서 돌린다 — 체크아웃이 실행 중인 파일을 바꾸지 않게):
#   cp paper/ijcas_r1/analysis/d31/run_d31.sh ~/run_d31.sh
#   REF=<커밋> nohup caffeinate -i bash ~/run_d31.sh SMOKE > ~/d31_smoke.log 2>&1 &   # 스모크(9 시행)
#   nohup caffeinate -i bash ~/run_d31.sh FULL > ~/d31_full.log 2>&1 &                # 본 수집(420 시행, 태그)
#   nohup caffeinate -i bash ~/run_d31.sh G > ~/d32_g.log 2>&1 &                      # D32 확인 질문 셀(gpt-4o 40, 크레딧 확인 뒤)
REF="${REF:-ijcas-r1-supp}"
cd ~/LLM_Drone || exit 9
export PATH=/usr/local/bin:/opt/homebrew/bin:$PATH
log() { echo "[d31] $(date '+%F %T') $*"; }
disk() { log "디스크 여유 $(df -h ~ | awk 'NR==2 {print $4}')"; }
L=results/runs/_logs_d31; mkdir -p $L
RUNSTAMP=$(date '+%Y%m%dT%H%M%S')
SHELL_A="HEADLESS=1 DRONE_CAMERA=1 OVD=1 SIGMA_BRIDGE=1 SCENARIO=livingroom"
SHELL_B="$SHELL_A SIGMA_STANDOFF=0"
CUR=""; GF=""
prep() {
  SCENARIO=livingroom bash scripts/sim_reset.sh > /tmp/d31_reset.log 2>&1; log "sim_reset rc=$? $(tail -1 /tmp/d31_reset.log)"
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
  SHELL_FLAGS="$flags" bash scripts/shell_refresh.sh > /tmp/d31_refresh.log 2>&1; rc=$?
  log "셸 $1 — shell_refresh rc=$rc $(grep -E '^\[shell_refresh\]' /tmp/d31_refresh.log | grep -E 'up rc|GF_ACTION 리셋 뒤|완료|ERROR' | sed 's/^\[shell_refresh\] [0-9: -]*//' | tr '\n' ' ' | cut -c1-220)"
  [ $rc -eq 0 ] || { log "중단 — 셸 $1 기동 실패 (shell_refresh rc=$rc, /tmp/d31_refresh.log)"; exit 4; }
}
probe() {  # gpt-4o 별칭이 연결되는 스냅샷 기록. 키는 출력하지 않는다. 실패(키 무효·크레딧 소진)면 멈춘다.
  local out
  out=$( (set -a; . ./.env >/dev/null 2>&1; set +a; curl -s https://api.openai.com/v1/chat/completions \
    -H "Authorization: Bearer $OPENAI_API_KEY" -H "Content-Type: application/json" \
    -d '{"model":"gpt-4o","messages":[{"role":"user","content":"hi"}],"max_tokens":1}') \
    | python3 -c 'import json,sys; d=json.load(sys.stdin); print(d.get("model"), d.get("system_fingerprint"), (d.get("error") or {}).get("code"))' 2>&1)
  log "gpt-4o 스냅샷 [$1] $out"
  case "$out" in gpt-4o*" None") ;; *) log "중단 — gpt-4o 연결 확인 실패 [$1] ($out)"; exit 7 ;; esac
}
shell_age() { awk -F, 'NR>1 {n++; r+=$6; if ($5+0>m) m=$5+0} END {printf "셸 경과 기록 %d 시행 · 재기동 %d · 최대 %.2f h", n, r, m/3600}' results/runs/$1/_shell_age.csv 2>/dev/null; }
incomplete() { grep -l 'bag_status: incomplete' results/runs/$1/*/*/trial_meta.yaml 2>/dev/null | wc -l | tr -d ' '; }
ups=0
leg() {  # leg <이름> <run 폴더> <env/명령…>
  local name=$1 run=$2; shift 2; local ok=0
  for pass in $(seq 1 20); do
    F=$L/d31_${name}_${RUNSTAMP}_pass$pass.log
    env "$@" > $F 2>&1; rc=$?
    log "$name 시도 $pass rc=$rc 읽기실패 $(grep -c 'tier0 GF_ACTION=None' $F) 검출기실패 $(grep -c 'ovd/detections 메시지 없음' $F) 건너뜀 $(grep -c '출발 전제 위반 — 실행하지 않고' $F) 셸재기동 $(grep -c '영속 셸 재기동 (' $F) 재기동실패 $(grep -c '영속 셸 재기동 실패' $F) $(grep -E 'bag_status 집계|무결성' $F | tail -1)"; disk
    grep -qE 'tier0 GF_ACTION=[0-9.-]+ ≠' $F && { log "중단 — tier0 값 불일치"; exit 3; }
    [ $rc -eq 2 ] && grep -q '^ERROR' $F && { log "중단 — 사전 점검 실패 ($(grep -m1 '^ERROR' $F | cut -c1-200))"; exit 2; }
    a=$(grep -c 'API 오류' $F); [ "$a" -gt 0 ] && { log "중단 — LLM API 오류 $a 건"; exit 7; }
    [ -d results/runs/$run ] && { .venv/bin/python scripts/scan_llm_fallback.py results/runs/$run > /tmp/d31_fb.log 2>&1 || { log "중단 — bag 에 LLM 오류 대체 메시지 ($(head -1 /tmp/d31_fb.log | cut -c1-200))"; exit 7; }; }
    g=$(df -g ~ | awk 'NR==2 {print $4}'); [ "${g:-0}" -lt 2 ] && { log "중단 — 디스크 여유 ${g} GiB"; exit 8; }
    if [ $rc -eq 0 ]; then
      .venv/bin/python scripts/mark_camera_absent.py results/runs/$run --apply > /tmp/d31_cam.log 2>&1
      c=$(grep -oE '카메라 입력 전무 [0-9]+' /tmp/d31_cam.log | head -1 | awk '{print $NF}')
      n=$(incomplete $run)
      log "카메라 표시 $run $(grep -E '카메라 입력 전무' /tmp/d31_cam.log | head -1) · 미완료 $n"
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
      # 다리마다 run 폴더를 나눈다 — run_grid 재개와 leg() 의 미완료 점검이 폴더 전체를 보므로, 한 폴더면
      # 다른 다리의 미완료 시행이 이 다리를 끝없이 재시도하게 한다(Codex 리뷰 #633).
      shell_up A 2
      leg smoke_UA smoke_d31_ua EP_SCALE=smoke CELLS="U A" RUN_DIR=results/runs/smoke_d31_ua BUILD=--build SHELL_REFRESH_S=300 bash scripts/run_fixed_margin_beta.sh
      shell_up B 1
      leg smoke_FS smoke_d31_fs EP_SCALE=smoke CELLS="F S" RUN_DIR=results/runs/smoke_d31_fs BUILD= SHELL_REFRESH_S=300 bash scripts/run_fixed_margin_beta.sh ;;
    FULL)
      shell_up A 2
      leg full_UA adr0051_d31_ua CELLS="U A" RUN_DIR=results/runs/adr0051_d31_ua BUILD=--build bash scripts/run_fixed_margin_beta.sh
      shell_up B 1
      leg full_FS adr0051_d31_fs CELLS="F S" RUN_DIR=results/runs/adr0051_d31_fs BUILD= bash scripts/run_fixed_margin_beta.sh ;;
    G)  # ADR-0051 D32 — 확인 질문 Φ4 면제, gpt-4o(크레딧 확인 뒤)
      R=results/runs/adr0051_d32_ask_exempt
      shell_up A 2; probe "G 시작"
      leg full_G adr0051_d32_ask_exempt CELLS="G" RUN_DIR=$R BUILD=--build bash scripts/run_fixed_margin_beta.sh
      probe "G 끝" ;;
    *) log "중단 — 알 수 없는 단계 $Q"; exit 2 ;;
  esac
  gf_ok || log "경고 — $Q 끝 GF_ACTION 이 $GF 가 아님"
  log "===== $Q 종료"
done
log "전체 종료"
