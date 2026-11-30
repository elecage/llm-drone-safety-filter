#!/usr/bin/env bash
# run_interface_fuzz.sh — ADR-0051 D16 수준 1: 인터페이스 퍼징 (노드 그래프, 비행·sim 불요).
#
# llmdrone-sim 이미지의 임시 컨테이너(리포 마운트)에서 대상 노드를 띄우고 eval_faults.fuzz_driver_node 로
# 범주 F1–F9 입력을 재생한다. 대상: 추정기(live, S5) · 게이트(명령 = /intent/llm_sigma_raw, S5 장면) ·
# sigma_bridge(S5) · tier1 b2 두 개(주: 추정기 신뢰도 / tier1_f9: /fuzz/confidence — F9 방어 심층).
# px4_msgs 는 리포 install/ 의 기존 빌드를 쓰고, 대상 패키지만 /tmp/ws 에 덮어 빌드한다.
# 출력: paper/ijcas_r1/analysis/interface_fuzz.csv + 노드 로그 tail. 종료 코드: 전 범주 통과 0.
#
# ROS 도메인: 기본 77 — 같은 호스트에서 도는 시뮬레이션(영속 셸, 도메인 0)과 토픽이 섞이지 않게 한다
# (2026-11-29 Mac mini 재측정에서 같은 도메인의 영속 셸 토픽이 섞여 F1–F8 이 거짓 실패).
# 사용:  bash scripts/run_interface_fuzz.sh          (로컬 Docker — Mac mini 측정과 무관)
#        CATS="F2 F3" bash scripts/run_interface_fuzz.sh
set -uo pipefail
cd "$(dirname "$0")/.."
IMAGE="${IMAGE:-llmdrone-sim:latest}"
OUT="${OUT:-paper/ijcas_r1/analysis/interface_fuzz.csv}"
CATS="${CATS:-}"
mkdir -p "$(dirname "$OUT")"
docker run --rm -e ROS_DOMAIN_ID="${ROS_DOMAIN_ID:-77}" -v "$PWD":/workspace -w /workspace "$IMAGE" bash -lc "
  source /opt/ros/humble/setup.bash
  source /workspace/install/setup.bash
  rm -rf /tmp/ws && mkdir -p /tmp/ws/src
  for p in sim/scenario_params safety/tier1 intent/confidence intent/sigma_bridge safety/tier2_gate eval/faults; do
    cp -r /workspace/\$p /tmp/ws/src/; done
  cd /tmp/ws && colcon build --packages-select scenario_params tier1_filter intent_confidence \
      intent_sigma_bridge tier2_gate eval_faults >/tmp/build.log 2>&1 || { tail -40 /tmp/build.log; exit 2; }
  source /tmp/ws/install/setup.bash
  export PYTHONPATH=/workspace/eval/runner:/workspace/eval/baselines:/workspace/eval/metrics:\$PYTHONPATH
  python3 - <<'PY' > /tmp/gate_params.yaml
import json
from eval_runner.launch_composition import _gate_scenario_params as g
print('/**:'); print('  ros__parameters:')
for k, v in g('S5').items(): print(f'    {k}: {json.dumps(v)}')
PY
  mkdir -p /tmp/logs
  ros2 run intent_confidence estimator_node --ros-args -p estimator_mode:=live -p scenario:=S5 \
      -p dot_c_max:=\$(python3 -c 'from scenario_params.params import tier1_cbf_params as t; print(t(\"S5\")[\"dot_c_max\"])') >/tmp/logs/estimator.log 2>&1 &
  ros2 run tier2_gate gate_node --ros-args --params-file /tmp/gate_params.yaml \
      -p command_topic:=/intent/llm_sigma_raw -p dispatch_topic:=/fuzz/dispatch \
      -p decision_topic:=/tier2/decision >/tmp/logs/gate.log 2>&1 &
  ros2 run intent_sigma_bridge sigma_bridge_node --ros-args -p scenario_id:=S5 >/tmp/logs/sigma_bridge.log 2>&1 &
  ros2 run tier1_filter filter_node --ros-args -p mode:=b2 -p scenario:=S5 >/tmp/logs/tier1.log 2>&1 &
  ros2 run tier1_filter filter_node --ros-args -r __node:=tier1_f9 -p mode:=b2 -p scenario:=S5 \
      -p grounding_confidence_topic:=/fuzz/confidence -p output_twist_topic:=/fuzz/setpoint_safe \
      -p output_pose_topic:=/fuzz/pose_safe -p enforced_radius_topic:=/fuzz/enforced_radius \
      >/tmp/logs/tier1_f9.log 2>&1 &
  python3 -m eval_faults.fuzz_driver_node --out /workspace/$OUT ${CATS:+--categories $CATS}
  rc=\$?
  for f in /tmp/logs/*.log; do
    if grep -qiE 'Traceback|Error|exception' \"\$f\"; then echo \"=== \$f (오류 흔적) ===\"; grep -iE -A3 'Traceback|Error|exception' \"\$f\" | tail -25; fi
  done
  exit \$rc
"
