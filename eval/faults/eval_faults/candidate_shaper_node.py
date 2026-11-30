"""후보 분포 정형 노드 — `/intent/ovd/detections` → `/intent/ovd/detections_shaped` (ADR-0051 D13).

추정기(`intent_confidence_estimator`)는 ``ovd_detection_topic`` 으로 정형 토픽을 구독한다.
정형 규칙·프로파일은 candidate_shaper.py. 메시지 변환은 detection_bridge.py(속성 오검출
결함과 같은 경로).

섭동 프로파일(ADR-0051 D21 — 누락·허위, detector_perturbation.py)도 같은 노드가 맡는다.

파라미터:
  - ``profile``: 정형 'K2-s10' | 'K2-s30' | 'K2-s60' | 'K3-s30', 또는 섭동 'miss-p30' | 'false-q30' | 'false-q05' | 'false-q10'.
  - ``seed``: 섭동 난수 seed(launch 구성이 trial seed 를 넘긴다 — 같은 trial = 같은 섭동 열).

적용 증거: 실제로 바꾼 프레임 수를 ``/eval/candidate_shaper/applied``(Int32, 누적)로 1 Hz·변경 시 발행한다.
bag 무결성 검사가 정형·섭동 시행에서 이 값이 1 이상인지 확인한다(Codex 리뷰 #541 — 노드가 죽거나 대상이
한 번도 검출되지 않으면 섭동이 적용되지 않은 시행이 완료로 들어갈 수 있었다).
  - ``target_labels``: 지시 클래스로 볼 라벨 목록(정본 클래스 + 검출기 동의어). launch 구성이
    scenario_params 에서 채운다.
  - ``image_width``: 가상 상자 배치용 화면 폭 [px] (기본 640).
"""

from __future__ import annotations

import rclpy
from rclpy.node import Node

import random

from eval_faults.candidate_shaper import APPLIED_TOPIC, profile_ratios, shape_candidates
from eval_faults.detector_perturbation import PERTURBATION_PROFILES, perturb_detections
from eval_faults.detection_bridge import (
    detection2d_array_to_internal,
    internal_to_detection2d_array,
)


class CandidateShaperNode(Node):
    def __init__(self) -> None:
        super().__init__('candidate_shaper_node')
        self.declare_parameter('profile', 'K2-s30')
        self.declare_parameter('target_labels', [''])
        self.declare_parameter('image_width', 640.0)
        self.declare_parameter('image_height', 480.0)
        self.declare_parameter('seed', 0)
        self.declare_parameter('input_topic', '/intent/ovd/detections')
        self.declare_parameter('output_topic', '/intent/ovd/detections_shaped')

        self._profile = str(self.get_parameter('profile').value)
        self._perturb = PERTURBATION_PROFILES.get(self._profile)
        # 정형 프로파일이 아니면 섭동 프로파일이어야 한다(무효는 시작 시 ValueError).
        self._ratios = None if self._perturb else profile_ratios(self._profile)
        self._rng = random.Random(int(self.get_parameter('seed').value))
        self._targets = [str(x) for x in self.get_parameter('target_labels').value if str(x)]
        if not self._targets:
            raise ValueError('target_labels 비어 있음 — 지시 클래스 라벨 필수')
        self._width = float(self.get_parameter('image_width').value)
        self._height = float(self.get_parameter('image_height').value)

        from vision_msgs.msg import Detection2DArray
        self._pub = self.create_publisher(
            Detection2DArray, str(self.get_parameter('output_topic').value), 10)
        self.create_subscription(
            Detection2DArray, str(self.get_parameter('input_topic').value), self._on_det, 10)
        self._n_shaped = 0
        from std_msgs.msg import Int32
        self._Int32 = Int32
        self._pub_applied = self.create_publisher(Int32, APPLIED_TOPIC, 10)
        self.create_timer(1.0, self._publish_applied)
        self.get_logger().info(
            f'candidate_shaper 시작 — profile={self._profile} ratios={self._ratios} perturb={self._perturb} '
            f'targets={self._targets}')

    def _on_det(self, msg) -> None:
        dets = detection2d_array_to_internal(msg)
        if self._perturb:
            kind, prob = self._perturb
            shaped = perturb_detections(dets, self._targets, kind, prob, self._rng, self._width, self._height)
        else:
            shaped = shape_candidates(dets, self._targets, self._ratios, self._width)
        if shaped != dets:  # Detection 은 frozen dataclass — 값 비교
            self._n_shaped += 1
            if self._n_shaped == 1:
                self.get_logger().info('첫 정형 프레임 — 지시 클래스 후보 검출')
            self._publish_applied()
        self._pub.publish(internal_to_detection2d_array(shaped, msg.header))

    def _publish_applied(self) -> None:
        self._pub_applied.publish(self._Int32(data=self._n_shaped))


def main(args=None) -> None:
    rclpy.init(args=args)
    node = CandidateShaperNode()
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
