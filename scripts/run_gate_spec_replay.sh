#!/usr/bin/env bash
# run_gate_spec_replay.sh — ADR-0051 D15 수준 1: 게이트 사양 Φ1–Φ10 시나리오를 실제 gate_node 에 재생.
#
# 비행·sim 불요. llmdrone-sim 이미지의 임시 컨테이너(리포 마운트)에서 tier2_gate 를 colcon build 하고
# tier2_gate.spec_replay_node 를 돌린다. 게이트 파라미터는 본실험 S6 과 같은 값
# (eval_runner.launch_composition._gate_scenario_params('S6')).
# 출력: paper/ijcas_r1/analysis/gate_spec_replay.csv (시나리오 × 명령 단위 결정·위반·디스패치·일치 여부).
# 종료 코드: 전부 기대와 일치하면 0.
#
# 사용:  bash scripts/run_gate_spec_replay.sh            (로컬 Docker — Mac mini 측정과 무관)
#        IMAGE=llmdrone-sim:latest ONLY="phi9_confirm_timeout" bash scripts/run_gate_spec_replay.sh
#        LATENCY_N=1000 bash scripts/run_gate_spec_replay.sh   # 노드 왕복 지연 (ADR-0051 D17, R1-5)
set -euo pipefail
cd "$(dirname "$0")/.."
IMAGE="${IMAGE:-llmdrone-sim:latest}"
OUT="${OUT:-paper/ijcas_r1/analysis/gate_spec_replay.csv}"
ONLY="${ONLY:-}"
mkdir -p "$(dirname "$OUT")"
docker run --rm -e ROS_DOMAIN_ID="${ROS_DOMAIN_ID:-77}" -v "$PWD":/workspace -w /workspace "$IMAGE" bash -lc "
  set -e
  source /opt/ros/humble/setup.bash
  rm -rf /tmp/ws && mkdir -p /tmp/ws/src && cp -r /workspace/safety/tier2_gate /tmp/ws/src/
  cd /tmp/ws && colcon build --packages-select tier2_gate >/tmp/build.log 2>&1 || { tail -30 /tmp/build.log; exit 2; }
  source /tmp/ws/install/setup.bash
  export PYTHONPATH=/workspace/eval/runner:/workspace/eval/baselines:/workspace/eval/faults:/workspace/eval/metrics:/workspace/sim/scenario_params:/workspace/intent/sigma_bridge:\$PYTHONPATH
  PARAMS=\$(python3 -c 'import json; from eval_runner.launch_composition import _gate_scenario_params as g; print(json.dumps(g(\"S6\")))')
  if [ \"${LATENCY_N:-0}\" -gt 0 ]; then
    python3 -m tier2_gate.spec_replay_node --gate-params \"\$PARAMS\" --latency-n ${LATENCY_N:-0} \\
      --latency-out /workspace/${LATENCY_OUT:-paper/ijcas_r1/analysis/gate_node_latency.csv}
  else
    python3 -m tier2_gate.spec_replay_node --gate-params \"\$PARAMS\" --out /workspace/$OUT ${ONLY:+--only $ONLY}
  fi
"
