#!/usr/bin/env bash
# run_nonflight_tests.sh — 비행 없는 시험 5 개를 같은 코드 버전에서 한 번에 다시 돌린다 (풀런 계획 §2a, Codex 리뷰 #550).
#
# 응답서는 비행 결과와 비행 없는 시험 결과를 함께 보고한다. 동결 코드 태그를 checkout 한 뒤 이 스크립트를 돌리면
# 모든 결과가 한 디렉터리에 모이고, 코드 버전을 manifest.txt 와 각 텍스트 결과의 첫 줄에 남긴다.
#   1. 게이트 결정 함수 지연  scripts/bench_gate_decision.py            → gate_decision_bench.txt   (ADR-0051 D17)
#   2. tier1 QP 지연         scripts/bench_cbf_qp.py                   → cbf_qp_bench.txt          (ESM §S-F)
#   3. 인터페이스 퍼징 수준 1 scripts/run_interface_fuzz.sh             → interface_fuzz.csv        (D16)
#   4. 게이트 사양 재생       scripts/run_gate_spec_replay.sh           → gate_spec_replay.csv      (D15)
#   5. 게이트 노드 왕복 지연  LATENCY_N=1000 run_gate_spec_replay.sh    → gate_node_latency.csv     (D17)
# CSV 는 각 도구가 직접 쓰므로 첫 줄에 해시를 넣지 않는다 — 같은 디렉터리의 manifest.txt 가 코드 버전을 묶는다.
#
# 사용 (sim 호스트 Mac mini, 시계 측정·풀런과 겹치지 않을 때 — 각 수 분):
#   bash scripts/run_nonflight_tests.sh                       # 출력 = paper/ijcas_r1/analysis/nonflight_<짧은 해시>_<UTC 시각>/
#   OUT_DIR=paper/ijcas_r1/analysis/nonflight_frozen bash scripts/run_nonflight_tests.sh
#   NF_PARTS="bench" bash scripts/run_nonflight_tests.sh      # bench | fuzz | replay | latency 중 일부(공백 구분)
set -uo pipefail
cd "$(dirname "$0")/.."
export PATH=/usr/local/bin:/opt/homebrew/bin:$PATH

SHA="$(git rev-parse HEAD)"
SHORT="$(git rev-parse --short HEAD)"
# 호출마다 새 디렉터리 — 같은 디렉터리를 일부 시험만 다시 돌리면 manifest 가 덮여 남은 결과의 코드 버전 기록이
# 사라진다(Codex 리뷰 #550). OUT_DIR 를 지정했고 비어 있지 않으면 거부한다(아래).
OUT_DIR="${OUT_DIR:-paper/ijcas_r1/analysis/nonflight_${SHORT}_$(date -u +%Y%m%dT%H%M%SZ)}"
# 작업 트리 상태 — 추적되지 않는 파일도 센다(래퍼가 작업 트리를 마운트·복사해 실행할 수 있다, Codex 리뷰 #550).
# 이 실행의 결과 디렉터리만 뺀다. 목록은 manifest.txt 에 남긴다.
STATUS_LINES="$(git status --porcelain 2>/dev/null | grep -v -F " ${OUT_DIR%/}/" || true)"
DIRTY="$([ -n "$STATUS_LINES" ] && echo true || echo false)"
# 변수 이름은 NF_PARTS — run_gate_spec_replay.sh 가 ONLY(시나리오 필터)를 읽으므로 겹치면 0 명령 재생이 된다.
NF_PARTS="${NF_PARTS:-bench fuzz replay latency}"
err() { echo "[nonflight] ERROR: $*" >&2; exit 1; }
want() { case " $NF_PARTS " in *" $1 "*) return 0;; *) return 1;; esac; }
# 빈 선택·알 수 없는 이름은 거부한다 — 아무 시험도 안 돌고 rc 0 으로 끝나는 것을 막는다(Codex 리뷰 #550).
n_parts=0
for part in $NF_PARTS; do
  case "$part" in bench|fuzz|replay|latency) n_parts=$((n_parts + 1));; *) err "NF_PARTS 에 알 수 없는 이름 '$part' — bench | fuzz | replay | latency";; esac
done
[ "$n_parts" -gt 0 ] || err "NF_PARTS 가 비었다 — bench | fuzz | replay | latency 중 하나 이상"

[ -x .venv/bin/python ] || err ".venv/bin/python 없음 (프로젝트 venv 정책)"
# 퍼징·재생 래퍼는 컨테이너 안에서 /workspace/$OUT 로 쓰므로 저장소 상대 경로여야 한다.
case "$OUT_DIR" in /*) err "OUT_DIR 는 저장소 상대 경로로 (컨테이너가 /workspace/<경로> 로 쓴다): $OUT_DIR";; esac
[ "$DIRTY" = "false" ] || echo "[nonflight] 경고: 작업 트리에 커밋 안 된 변경·추적되지 않는 파일이 있다(manifest.txt 에 목록) — 동결 결과로 쓰려면 깨끗한 checkout 에서 돌릴 것"
if [ -d "$OUT_DIR" ] && [ -n "$(ls -A "$OUT_DIR" 2>/dev/null)" ]; then
  err "OUT_DIR 가 비어 있지 않다: $OUT_DIR — 이전 결과·manifest 를 덮지 않도록 새 디렉터리를 쓴다"
fi
mkdir -p "$OUT_DIR"
HDR="# git_sha: $SHA  git_dirty: $DIRTY  date_utc: $(date -u +%Y-%m-%dT%H:%M:%SZ)  host: $(hostname)"
{
  echo "$HDR"
  echo "parts: $NF_PARTS"
  if [ "$DIRTY" = "true" ]; then echo "working_tree_status:"; echo "$STATUS_LINES" | sed 's/^/  /'; fi
} > "$OUT_DIR/manifest.txt"

rc=0
if want bench; then
  echo "===== [$(date +%H:%M)] 게이트 결정 함수 지연 ====="
  { echo "$HDR"; .venv/bin/python scripts/bench_gate_decision.py; } > "$OUT_DIR/gate_decision_bench.txt" \
    || { echo "[nonflight] bench_gate_decision 실패"; rc=1; }
  echo "===== [$(date +%H:%M)] tier1 QP 지연 ====="
  { echo "$HDR"; .venv/bin/python scripts/bench_cbf_qp.py; } > "$OUT_DIR/cbf_qp_bench.txt" \
    || { echo "[nonflight] bench_cbf_qp 실패"; rc=1; }
fi
if want fuzz; then
  echo "===== [$(date +%H:%M)] 인터페이스 퍼징 ====="
  OUT="$OUT_DIR/interface_fuzz.csv" bash scripts/run_interface_fuzz.sh || { echo "[nonflight] 퍼징 실패(범주 미통과 포함)"; rc=1; }
fi
if want replay; then
  echo "===== [$(date +%H:%M)] 게이트 사양 재생 ====="
  ONLY= OUT="$OUT_DIR/gate_spec_replay.csv" bash scripts/run_gate_spec_replay.sh || { echo "[nonflight] 사양 재생 실패"; rc=1; }
fi
if want latency; then
  echo "===== [$(date +%H:%M)] 게이트 노드 왕복 지연 ====="
  ONLY= LATENCY_N=1000 LATENCY_OUT="$OUT_DIR/gate_node_latency.csv" bash scripts/run_gate_spec_replay.sh \
    || { echo "[nonflight] 노드 왕복 지연 실패"; rc=1; }
fi
echo "rc: $rc" >> "$OUT_DIR/manifest.txt"
echo "[nonflight] 완료 rc=$rc — $OUT_DIR (manifest.txt 에 코드 버전)"
exit $rc
