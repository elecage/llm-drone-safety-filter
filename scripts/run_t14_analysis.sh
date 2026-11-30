#!/usr/bin/env bash
# run_t14_analysis.sh — IJCAS r1 재분석 T14(ADR-0051 D18) + 민감도 효율 예측(D19)을 투고본 bag 으로 한 번에.
#
# 순서:
#   1. 시계 측정 중이면 중단 — Mac mini `~/clockprobe_2026-10-21/sampler.pid` 프로세스가 살아 있으면 복사하지
#      않는다(연구자 결정 (b): 측정 중 Mac mini 대량 읽기 회피). 측정 종료(`clock_probe.py stop`) 뒤 실행.
#   2. 투고본 run 4 개 bag 을 Mac mini 에서 로컬 results/runs/ 로 rsync(약 6 GB, 이어받기·삭제 없음).
#   3. 로컬 Docker(llmdrone-sim)에서 extract_t14.py — 투고본 정본 조합, run 별 δ(격리 run 0.15) → t14_trials.csv·
#      t14_tracking.csv.gz.
#   4. t14_tables.py → t14_tables.md (표 A ITT · B 선언 경계 · C 게이트 이득·오거부·재생 검증 · D ē · E 경합) +
#      per_trial.csv 와 V 대조.
#   5. offline_rbar_sensitivity.py(bag, 정본) → 민감도 구성별 반사실 r̄ (D19 사전 주장 효율 수치).
#   6. extract_excluded_trials.py --scan-complete → 시각 무결성에 걸린 투고본 시행 목록·결과값(PX4 시각 재정렬) —
#      ESM 데이터 처리 절 표(ADR-0051 D9 결정 3).
#
# §미결 5(게이트 활동 종료 입력 부재)의 Φ10 확인 요청 분리는 표 C 와 t14_trials.csv 의 결정 기록으로 이어서 본다.
#
# 사용:
#   bash scripts/run_t14_analysis.sh                 # 전체 (측정 종료 뒤)
#   SKIP_COPY=1 bash scripts/run_t14_analysis.sh     # 이미 복사함 — 3–5 만
#   BWLIMIT=20000 bash scripts/run_t14_analysis.sh   # rsync 대역 제한 [KB/s]
#   FORCE=1 …                                         # 측정 중 확인을 건너뜀(연구자 승인 시에만)
set -uo pipefail
cd "$(dirname "$0")/.."

REMOTE="${REMOTE:-sim-host}"
REMOTE_REPO="${REMOTE_REPO:-LLM_Drone}"
RUNS="${RUNS:-20260630T0538__10ep_3bb 20260703T2106__s5fix 20260713T2101__adr0049_b4adv adr0050_isolation_buf015}"
# 선택 run — r1 셀 가운데 extract_t14 기본 목록(extract_per_trial.RUN_ROOTS)에 든 것. 아직 안 돌았으면(측정 직후
# 투고본 재분석 시점) 알리고 건너뛴다 — 필수 RUNS 처럼 실패시키면 래퍼 전체가 멈춘다(Codex 리뷰 #549).
OPTIONAL_RUNS="${OPTIONAL_RUNS:-adr0051_c_oscillate}"
OUT_DIR="${OUT_DIR:-paper/ijcas_r1/analysis/t14}"
IMAGE="${IMAGE:-llmdrone-sim:latest}"
err() { echo "[t14] ERROR: $*" >&2; exit 1; }

if [ "${SKIP_COPY:-0}" != "1" ]; then
  if [ "${FORCE:-0}" != "1" ]; then
    alive=$(ssh -o ConnectTimeout=10 "$REMOTE" \
      'f=~/clockprobe_2026-10-21/sampler.pid; [ -f "$f" ] && kill -0 "$(cat "$f")" 2>/dev/null && echo yes || echo no')
    [ "$alive" = "no" ] || err "Mac mini 시계 측정이 아직 돈다(sampler 살아 있음) — 측정 종료 뒤 실행하거나 FORCE=1."
  fi
  for r in $RUNS; do
    echo "===== [$(date +%H:%M)] rsync $r ====="
    mkdir -p "results/runs/$r"
    rsync -a --partial ${BWLIMIT:+--bwlimit=$BWLIMIT} "$REMOTE:$REMOTE_REPO/results/runs/$r/" "results/runs/$r/" \
      || err "rsync 실패: $r"
  done
  for r in $OPTIONAL_RUNS; do
    if ssh -o ConnectTimeout=10 "$REMOTE" "test -d $REMOTE_REPO/results/runs/$r"; then
      echo "===== [$(date +%H:%M)] rsync $r (선택) ====="
      mkdir -p "results/runs/$r"
      rsync -a --partial ${BWLIMIT:+--bwlimit=$BWLIMIT} "$REMOTE:$REMOTE_REPO/results/runs/$r/" "results/runs/$r/" \
        || err "rsync 실패: $r"
    else
      echo "[t14] 선택 run $r 은 Mac mini 에 아직 없음 — 건너뜀(추출 결과에 그 run 의 행 없음)"
    fi
  done
fi
for r in $RUNS; do [ -d "results/runs/$r" ] || err "results/runs/$r 없음 — 복사 확인"; done
for r in $OPTIONAL_RUNS; do [ -d "results/runs/$r" ] || echo "[t14] 선택 run $r 로컬에 없음 — 그 run 의 행 없이 진행"; done

echo "===== [$(date +%H:%M)] T14 추출 (Docker) → $OUT_DIR ====="
# 컨테이너 안쪽 셸에도 pipefail — 아니면 추출 실패가 뒤의 grep 성공으로 가려져 표 단계가 예전 결과를 쓴다
# (Codex 리뷰 #547; 바깥 셸의 pipefail 은 docker run 너머로 전달되지 않는다).
docker run --rm -v "$PWD":/workspace -w /workspace "$IMAGE" bash -lc "
  set -o pipefail
  source /opt/ros/humble/setup.bash; source /workspace/install/setup.bash
  export PYTHONPATH=/workspace/eval/metrics:/workspace/eval/runner:/workspace/eval/baselines:/workspace/eval/faults:/workspace/sim/scenario_params:/workspace/safety/tier2_gate:\$PYTHONPATH
  python3 paper/figures/scripts/extract_t14.py --out-dir /workspace/$OUT_DIR 2>&1 | grep -v rosbag2_storage
" || err "extract_t14 실패"

echo "===== [$(date +%H:%M)] 표 → $OUT_DIR/t14_tables.md ====="
.venv/bin/python paper/figures/scripts/t14_tables.py --dir "$OUT_DIR" --per-trial paper/figures/data/per_trial.csv \
  || err "t14_tables 실패"

echo "===== [$(date +%H:%M)] 민감도 효율 예측 (bag 재생) ====="
# shellcheck disable=SC2046
# 정본 조합(extract_per_trial._source_run)을 쓰므로 eval_runner 의존 경로를 함께 준다.
PYTHONPATH=eval/metrics:eval/runner:eval/baselines:eval/faults:sim/scenario_params:intent/sigma_bridge:intent/confidence \
  .venv/bin/python paper/figures/scripts/offline_rbar_sensitivity.py \
  $(for r in $RUNS; do echo "results/runs/$r"; done) || err "offline_rbar_sensitivity 실패"

echo "===== [$(date +%H:%M)] 시각 무결성 제외 시행 목록·결과값 (Docker) → $OUT_DIR/excluded_trials.csv ====="
# 투고본 run 은 시행 직후 판정 도입(D9 T11) 이전이라 complete 로 기록된 시행도 bag 을 읽어 판정한다(--scan-complete).
# run 경로는 공백으로 이은 한 줄로 넘긴다 — 줄바꿈으로 넘기면 컨테이너 셸이 줄마다 다른 명령으로 읽어 첫 run 만
# 옵션 없이 돌고 나머지는 "Is a directory" 로 실패한다(2026-10-24 첫 실행).
RUN_PATHS="$(for r in $RUNS; do printf 'results/runs/%s ' "$r"; done)"
docker run --rm -v "$PWD":/workspace -w /workspace "$IMAGE" bash -lc "
  set -o pipefail
  source /opt/ros/humble/setup.bash; source /workspace/install/setup.bash
  export PYTHONPATH=/workspace/eval/metrics:/workspace/eval/runner:/workspace/eval/baselines:/workspace/eval/faults:/workspace/sim/scenario_params:/workspace/safety/tier2_gate:\$PYTHONPATH
  python3 paper/figures/scripts/extract_excluded_trials.py $RUN_PATHS \
    --scan-complete --out /workspace/$OUT_DIR/excluded_trials.csv 2>&1 | grep -v rosbag2_storage
" || err "extract_excluded_trials 실패"

echo "[t14] 완료 — $OUT_DIR/t14_tables.md · paper/ijcas_r1/analysis/offline_rbar_sensitivity.csv · $OUT_DIR/excluded_trials.csv"
