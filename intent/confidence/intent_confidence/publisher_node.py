"""Mock 의도해석기 — confidence channel publisher.

YAML segment (constant / ramp / step) 기반 시간축 재생으로
/intent/grounding_confidence (std_msgs/Float32, c ∈ [0,1]) publish.

Phase 2b B2 검증 3종을 cover:
  1. c_constant_1.yaml  — 상수 c=1.0 (B1 regression)
  2. c_constant_0.yaml  — 상수 c=0.0 (r=r_max brake)
  3. c_step_down.yaml   — t=5s에서 1→0 step (변화율 제한기 발동)
  4. c_ramp_down.yaml   — 10s 동안 1→0 선형 ramp (변화율 제한기 미발동 vs 발동 경계)

raw c를 그대로 publish; tier1_filter의 변화율 제한기가 $\\tilde c$로 변환.
본 노드는 *의도해석기*-class 인터페이스 reference (ADR-0005 D3) — 향후 LLM/VLA
백본으로 swap 시 본 노드를 대체 (toscho 같은 토픽·QoS·메시지 형식 유지).

YAML 스키마:
    name: <str>
    description: <str>
    publish_rate_hz: <float>     # 기본 10
    finish_hover_s: <float>      # 기본 2
    segments:
      - duration_s: <float>
        type: constant | ramp | step
        # constant:
        value: <float>           # [0, 1]
        # ramp:
        from: <float>            # [0, 1] (segment 시작 값)
        to: <float>              # [0, 1] (segment 끝 값)
        # step (즉시 점프 후 끝까지 hold):
        value: <float>           # [0, 1]
        note: <str>              # 디버깅용 (선택)
"""

from __future__ import annotations

from pathlib import Path
from typing import Optional

import rclpy
from rclpy.node import Node

from std_msgs.msg import Float32

from intent_confidence.c_profile import (  # noqa: F401 — Segment·Scenario 는 기존 import 호환
    Scenario,
    Segment,
    final_value,
    load_scenario,
    playback_ready,
    segment_index_at,
    value_at,
)


class ConfidencePublisherNode(Node):
    def __init__(self) -> None:
        super().__init__('intent_confidence_publisher')

        self.declare_parameter('output_topic', '/intent/grounding_confidence')
        self.declare_parameter('scenario_file', '')
        self.declare_parameter('exit_on_finish', False)
        # 재생 시작 조건 (ADR-0051 "합성 신뢰도 재생 결함"): 이 노드들(쉼표 구분)이 모두 출력 토픽을 구독한 뒤에
        # 재생한다(추정기 = 첫 메시지 유실 방지, bag 기록기 = 전 구간 기록). 빈 문자열이면 기다리지 않는다
        # (시계 유효 조건은 항상 적용).
        self.declare_parameter('wait_for_subscriber_node', '')
        # finish_hover 동안 마지막 segment의 *끝 값*을 hold (구체 값은 시나리오에 따름).

        output_topic = self.get_parameter('output_topic').value
        scenario_path_str = self.get_parameter('scenario_file').value
        self.exit_on_finish = bool(self.get_parameter('exit_on_finish').value)
        self.wait_for_node = str(self.get_parameter('wait_for_subscriber_node').value)
        self._output_topic = output_topic

        if not scenario_path_str:
            raise RuntimeError(
                'scenario_file 파라미터 필수 (YAML 절대경로 또는 share 상대경로)'
            )

        scenario_path = Path(scenario_path_str)
        if not scenario_path.is_absolute():
            from ament_index_python.packages import get_package_share_directory
            share = Path(get_package_share_directory('intent_confidence'))
            scenario_path = share / 'scenarios' / scenario_path_str
            if not scenario_path.suffix:
                scenario_path = scenario_path.with_suffix('.yaml')

        if not scenario_path.exists():
            raise RuntimeError(f'시나리오 파일 미발견: {scenario_path}')

        self.scenario: Scenario = load_scenario(scenario_path)

        self.get_logger().info(
            f'intent_confidence publisher 시작 — scenario="{self.scenario.name}", '
            f'segments={len(self.scenario.segments)}, total≈{self.scenario.session_end_s:.1f}s, '
            f'rate={self.scenario.publish_rate_hz:.1f}Hz, output={output_topic}, '
            f'구독 대기={self.wait_for_node or "없음"}'
        )
        self.get_logger().info(f'    설명: {self.scenario.description}')

        self._pub = self.create_publisher(Float32, output_topic, 10)

        # 재생 기준 시각은 첫 유효 타이머에서 잡는다. 생성 시점의 now() 는 use_sim_time 에서 /clock 수신 전
        # 0 이라, 종전처럼 여기서 잡으면 경과 시간이 시뮬 시각 전체가 되어 시나리오가 통째로 건너뛰어졌다.
        self._start_ns: Optional[int] = None
        self._wait_reason_logged = ''
        self._last_logged_segment: int = -1

        period = 1.0 / self.scenario.publish_rate_hz
        self._timer = self.create_timer(period, self._on_timer)

    def _subscriber_nodes(self):
        try:
            return [i.node_name for i in self.get_subscriptions_info_by_topic(self._output_topic)]
        except Exception:  # noqa: BLE001 — 그래프 조회 실패는 대기로 처리
            return []

    def _eval_at(self, elapsed_s: float) -> Optional[float]:
        """현재 elapsed에서의 c 값 평가 (stall 구간은 None — 발행 억제, ADR-0050 D3)."""
        if elapsed_s < self.scenario.segments_end_s:
            self._log_segment_entry(segment_index_at(self.scenario, elapsed_s), elapsed_s)
        return value_at(self.scenario, elapsed_s)

    def _log_segment_entry(self, idx: int, elapsed_s: float) -> None:
        """새 segment 진입 시 1회 로그."""
        if idx == self._last_logged_segment:
            return
        seg = self.scenario.segments[idx]
        note_str = f' — {seg.note}' if seg.note else ''
        if seg.type == 'ramp':
            desc = f'ramp {seg.val_from:.2f} → {seg.val_to:.2f}'
        elif seg.type == 'stall':
            desc = 'stall (발행 억제)'
        else:
            desc = f'{seg.type} {seg.value:.2f}'
        self.get_logger().info(
            f'[intent_c] segment {idx+1}/{len(self.scenario.segments)} '
            f'(t={elapsed_s:.1f}s, dur={seg.duration_s:.1f}s) {desc}{note_str}'
        )
        self._last_logged_segment = idx

    def _final_value(self) -> float:
        return final_value(self.scenario)

    def _on_timer(self) -> None:
        now_ns = self.get_clock().now().nanoseconds
        if self._start_ns is None:
            ready, why = playback_ready(now_ns, self._subscriber_nodes(), self.wait_for_node)
            if not ready:
                if why != self._wait_reason_logged:
                    self.get_logger().info(
                        f'[intent_c] 재생 대기 — '
                        f'{"시계(/clock) 미수신" if why == "clock" else why + " 구독 전"}'
                    )
                    self._wait_reason_logged = why
                return
            self._start_ns = now_ns
            self.get_logger().info(f'[intent_c] 재생 시작 (시각 {now_ns * 1e-9:.3f} s)')
        elapsed_s = (now_ns - self._start_ns) * 1e-9

        if elapsed_s >= self.scenario.session_end_s:
            self._publish(self._final_value())
            self.get_logger().info(
                f'[intent_c] 시나리오 "{self.scenario.name}" 완료 ({elapsed_s:.1f}s).'
            )
            if self.exit_on_finish:
                rclpy.shutdown()
                return
            self._timer.cancel()
            return

        c = self._eval_at(elapsed_s)
        if c is None:
            return  # stall 구간 — 발행 억제(LLM 무응답 모사, ADR-0050 D3).
        self._publish(c)

    def _publish(self, c: float) -> None:
        msg = Float32()
        msg.data = float(c)
        self._pub.publish(msg)


def main(args=None) -> None:
    rclpy.init(args=args)
    try:
        node = ConfidencePublisherNode()
    except Exception as e:
        print(f'[intent_c] 초기화 실패: {e}', file=__import__('sys').stderr)
        rclpy.shutdown()
        raise
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == '__main__':
    main()
