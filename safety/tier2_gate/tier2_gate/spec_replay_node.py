"""게이트 사양 시나리오를 실제 `gate_node` 프로세스에 토픽으로 재생 (ADR-0051 D15 수준 1, R2-9).

시나리오 정의는 spec_scenarios.SCENARIOS (host 재생 `simulate` 와 공유). 시나리오마다 `gate_node`
를 새 프로세스로 띄워(세션 상태 초기화) 사건을 토픽으로 넣고, `/tier2/gate/decision` 결정과
`/tier2/cmd/dispatch` 발행 여부를 기록한다. 단위 시험과 달리 콜백 순서·QoS·ROS 시계(Φ9 경과
시간)를 실제 노드에서 거친다.

실행 (컨테이너, colcon 설치 후):
  python3 -m tier2_gate.spec_replay_node --gate-params '<json>' --out /workspace/<csv>
``--gate-params`` 는 gate_node 파라미터 JSON(지오펜스·알려진 객체·대상 위치 — 본실험과 같은 값은
eval_runner.launch_composition._gate_scenario_params(S6) 로 만든다, scripts/run_gate_spec_replay.sh).
종료 코드: 모든 기대 결정과 일치하면 0, 하나라도 다르면 1.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import signal
import subprocess
import statistics
import sys
import tempfile
import time
from typing import Dict, List, Optional

import rclpy
from rclpy.node import Node
from rclpy.qos import QoSProfile, ReliabilityPolicy
from std_msgs.msg import Bool, Empty, Float32, String

from tier2_gate.spec_scenarios import SCENARIOS, StepResult, check, summary_rows

_DECISION_TIMEOUT_S = 3.0
_SENSOR_REPEAT = 5          # best-effort 센서 구독에 확실히 닿도록 반복 발행
_SENSOR_GAP_S = 0.05


class _Driver(Node):
    def __init__(self) -> None:
        super().__init__('gate_spec_replay')
        rel = QoSProfile(reliability=ReliabilityPolicy.RELIABLE, depth=10)
        self.pub_cmd = self.create_publisher(String, '/intent/command', rel)
        self.pub_resp = self.create_publisher(Bool, '/intent/user_response', rel)
        self.pub_sc = self.create_publisher(Empty, '/intent/self_correction', rel)
        self.pub_bat = self.create_publisher(Float32, '/tier2/sensor/battery_pct', rel)
        self.pub_link = self.create_publisher(Bool, '/tier2/sensor/link_lost', rel)
        self.pub_t1 = self.create_publisher(Bool, '/tier1/state/active', rel)
        self.decisions: List[dict] = []
        self.dispatches: List[dict] = []
        self.create_subscription(String, '/tier2/gate/decision',
                                 lambda m: self.decisions.append(json.loads(m.data)), rel)
        self.create_subscription(String, '/tier2/cmd/dispatch',
                                 lambda m: self.dispatches.append(json.loads(m.data)), rel)

    def spin_for(self, seconds: float) -> None:
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            rclpy.spin_once(self, timeout_sec=0.02)

    def wait_gate_ready(self, timeout: float = 15.0) -> bool:
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            if (self.pub_cmd.get_subscription_count() > 0
                    and self.pub_bat.get_subscription_count() > 0
                    and self.pub_t1.get_subscription_count() > 0):
                self.spin_for(0.5)
                return True
            self.spin_for(0.1)
        return False

    def wait_gate_gone(self, timeout: float = 15.0) -> bool:
        """명령 토픽 구독자(이전 gate_node)가 사라질 때까지 기다린다."""
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            if self.pub_cmd.get_subscription_count() == 0:
                return True
            self.spin_for(0.1)
        return False

    def repeat(self, pub, msg) -> None:
        for _ in range(_SENSOR_REPEAT):
            pub.publish(msg)
            self.spin_for(_SENSOR_GAP_S)


def _write_params_file(gate_params: Dict) -> str:
    """gate_node 파라미터 → ROS 2 params YAML(모든 노드 대상 ``/**``). 값은 JSON 표기(YAML 호환)."""
    lines = ['/**:', '  ros__parameters:']
    for k, v in gate_params.items():
        lines.append(f'    {k}: {json.dumps(v)}')
    f = tempfile.NamedTemporaryFile('w', suffix='.yaml', delete=False, encoding='utf-8')
    f.write('\n'.join(lines) + '\n')
    f.close()
    return f.name


def _run_scenario(drv: _Driver, sc, gate_params: Dict) -> Optional[List[StepResult]]:
    args = ['ros2', 'run', 'tier2_gate', 'gate_node', '--ros-args']
    if gate_params:
        args += ['--params-file', _write_params_file(gate_params)]
    # 새 세션(프로세스 그룹)으로 띄워 ros2 run 이 만든 자식 gate_node 까지 한 번에 종료한다
    # (그렇지 않으면 이전 시나리오의 게이트가 살아남아 상태가 다음 시나리오로 샌다).
    if not drv.wait_gate_gone():
        print(f'[{sc.name}] 이전 gate_node 가 남아 있음', file=sys.stderr)
        return None
    proc = subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                            start_new_session=True)
    try:
        if not drv.wait_gate_ready():
            print(f'[{sc.name}] gate_node 준비 시간 초과', file=sys.stderr)
            return None
        drv.decisions.clear()
        drv.dispatches.clear()
        out: List[StepResult] = []
        for i, step in enumerate(sc.steps):
            kind = step[0]
            if kind == 'battery':
                drv.repeat(drv.pub_bat, Float32(data=float(step[1])))
            elif kind == 'link_lost':
                drv.repeat(drv.pub_link, Bool(data=bool(step[1])))
            elif kind == 'tier1_active':
                drv.repeat(drv.pub_t1, Bool(data=bool(step[1])))
            elif kind == 'self_correction':
                drv.pub_sc.publish(Empty())
                drv.spin_for(0.1)
            elif kind == 'user_response':
                drv.pub_resp.publish(Bool(data=bool(step[1])))
                drv.spin_for(0.2)
            elif kind == 'advance':
                drv.spin_for(float(step[1]))
            elif kind == 'command':
                _, sigma, theta, c, exp = step
                n_dec, n_dis = len(drv.decisions), len(drv.dispatches)
                drv.pub_cmd.publish(String(data=json.dumps({'sigma': sigma, 'theta': theta, 'c': c})))
                end = time.monotonic() + _DECISION_TIMEOUT_S
                while len(drv.decisions) == n_dec and time.monotonic() < end:
                    drv.spin_for(0.05)
                drv.spin_for(0.2)  # 디스패치 도착 여유
                if len(drv.decisions) == n_dec:
                    out.append(StepResult(i, sigma, exp, 'timeout'))
                    continue
                d = drv.decisions[n_dec]
                out.append(StepResult(i, sigma, exp, str(d.get('decision')),
                                      list(d.get('violations') or []), str(d.get('reason', '')),
                                      len(drv.dispatches) > n_dis))
        return out
    finally:
        for sig, wait in ((signal.SIGINT, 5), (signal.SIGKILL, 5)):
            try:
                os.killpg(proc.pid, sig)
            except ProcessLookupError:
                break
            try:
                proc.wait(timeout=wait)
                break
            except subprocess.TimeoutExpired:
                continue
        drv.wait_gate_gone()


def _measure_latency(drv: _Driver, gate_params: Dict, n: int, out_path: str) -> Optional[dict]:
    """새 gate_node 에 정상 명령 n 개를 보내 발행 → 결정 수신 왕복 시간을 잰다 (ADR-0051 D17).

    왕복 = 명령 발행 직전 ~ 결정 메시지 수신 콜백. DDS 전달 두 번 + 노드 콜백(파싱·결정·발행)을
    포함한다. 명령은 관측(수용)과 이동(관측 진행 중이면 확인 요청)을 번갈아 보내 분기를 섞는다.
    """
    args = ['ros2', 'run', 'tier2_gate', 'gate_node', '--ros-args']
    if gate_params:
        args += ['--params-file', _write_params_file(gate_params)]
    if not drv.wait_gate_gone():
        return None
    proc = subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                            start_new_session=True)
    rtt: List[float] = []
    try:
        if not drv.wait_gate_ready():
            return None
        cmds = [json.dumps({'sigma': 'inspect', 'theta': {'target_id': 'sofa', 'viewpoint': 'overview'},
                            'c': 0.95}),
                json.dumps({'sigma': 'move_to', 'theta': {'target_id': 'sofa'}, 'c': 0.95})]
        for i in range(n):
            n_dec = len(drv.decisions)
            t0 = time.perf_counter()
            drv.pub_cmd.publish(String(data=cmds[i % 2]))
            end = time.monotonic() + _DECISION_TIMEOUT_S
            while len(drv.decisions) == n_dec and time.monotonic() < end:
                rclpy.spin_once(drv, timeout_sec=0.0005)
            if len(drv.decisions) > n_dec:
                rtt.append((time.perf_counter() - t0) * 1e3)
            drv.spin_for(0.02)
    finally:
        try:
            os.killpg(proc.pid, signal.SIGINT)
            proc.wait(timeout=5)
        except (ProcessLookupError, subprocess.TimeoutExpired):
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        drv.wait_gate_gone()
    if not rtt:
        return None
    srt = sorted(rtt)
    summary = {'n_sent': n, 'n_received': len(rtt), 'median_ms': statistics.median(rtt),
               'p95_ms': srt[int(0.95 * (len(srt) - 1))], 'max_ms': srt[-1]}
    with open(out_path, 'w', newline='', encoding='utf-8') as f:
        f.write('# provenance: tier2_gate.spec_replay_node --latency-n (ADR-0051 D17, 노드 왕복)\n')
        f.write('rtt_ms\n')
        f.writelines(f'{v:.4f}\n' for v in rtt)
    return summary


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description='게이트 사양 시나리오 실제 노드 재생 (ADR-0051 D15)')
    ap.add_argument('--gate-params', default='{}', help='gate_node 파라미터 JSON')
    ap.add_argument('--out', default='gate_spec_replay.csv')
    ap.add_argument('--only', nargs='*', default=None, help='시나리오 이름 부분집합')
    ap.add_argument('--latency-n', type=int, default=0,
                    help='0 보다 크면 시나리오 재생 대신 노드 왕복 지연을 n 회 잰다 (ADR-0051 D17)')
    ap.add_argument('--latency-out', default='gate_node_latency.csv')
    args = ap.parse_args(argv)
    gate_params = json.loads(args.gate_params)

    rclpy.init()
    drv = _Driver()
    if args.latency_n > 0:
        try:
            summary = _measure_latency(drv, gate_params, args.latency_n, args.latency_out)
        finally:
            drv.destroy_node()
            if rclpy.ok():
                rclpy.shutdown()
        print(f'[latency] {summary}')
        return 0 if summary and summary['n_received'] == args.latency_n else 1
    results: Dict[str, List[StepResult]] = {}
    ok_all = True
    try:
        for sc in SCENARIOS:
            if args.only and sc.name not in args.only:
                continue
            res = _run_scenario(drv, sc, gate_params)
            if res is None:
                ok_all = False
                continue
            results[sc.name] = res
            ok = check(res)
            ok_all &= ok
            print(f'[{sc.name}] {sc.spec} {"OK" if ok else "MISMATCH"} — '
                  + ', '.join(f'{r.sigma}:{r.decision}{r.violations}' for r in res), flush=True)
    finally:
        drv.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()
    rows = summary_rows(results)
    with open(args.out, 'w', newline='', encoding='utf-8') as f:
        f.write('# provenance: tier2_gate.spec_replay_node (ADR-0051 D15 수준 1, 실제 gate_node 재생)\n')
        if rows:
            w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
            w.writeheader()
            w.writerows(rows)
    # 재생한 명령이 없으면(예: --only 가 어떤 시나리오와도 맞지 않음) '일치'가 아니라 실패다 — 빈 결과가
    # 통과로 남지 않게 한다(2026-10-23, 비행 없는 시험 재실행 스크립트의 변수 충돌로 0 명령 통과 실측).
    if not rows:
        ok_all = False
        print('재생한 명령 0 — 실패(--only 필터·시나리오 확인)', flush=True)
    print(f'{"전부 일치" if ok_all else "불일치 있음"} — {len(rows)} 명령 → {args.out}')
    return 0 if ok_all else 1


if __name__ == '__main__':
    raise SystemExit(main())
