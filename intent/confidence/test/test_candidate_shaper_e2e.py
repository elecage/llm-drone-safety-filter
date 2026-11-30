"""후보 분포 정형(eval_faults) → 추정기 s1 경로 종단 확인 (ADR-0051 D13).

정형기가 만든 가상 상자가 추정기의 중복 제거(ADR-0040 D7)에 걸리지 않고, 검출기 어휘 라벨(sofa)
로 지시 대상에 매칭되어 목표 s1 이 그대로 나오는지 본다.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / 'eval' / 'faults'))

from eval_faults.candidate_shaper import profile_ratios, shape_candidates  # noqa: E402
from eval_faults.detection_bridge import xyxy_to_center_size  # noqa: E402
from eval_faults.schemas import Detection  # noqa: E402
from intent_confidence.live_signals import DetectionCandidate, compute_s1  # noqa: E402


@pytest.mark.parametrize('profile,target', [
    ('K2-s10', 0.10), ('K2-s30', 0.30), ('K2-s60', 0.60), ('K3-s30', 0.30),
])
def test_shaped_detections_give_target_s1(profile, target):
    raw = [Detection('sofa', (200.0, 150.0, 320.0, 260.0), 0.8),
           Detection('table', (400.0, 300.0, 500.0, 380.0), 0.6)]
    shaped = shape_candidates(raw, ['sofa', 'couch'], profile_ratios(profile))
    cands = [DetectionCandidate(class_label=d.label, confidence=d.confidence,
                                bbox=xyxy_to_center_size(*d.bbox)) for d in shaped]
    res = compute_s1(cands, ['sofa'])
    assert res.absent is False
    assert res.n_matched == len(profile_ratios(profile))
    assert res.s1 == pytest.approx(target, abs=0.005)


def test_zero_score_candidates_are_absent_not_crash():
    """ADR-0051 D16 퍼징 발견 — 점수 합 0 인 매칭 후보는 예외 대신 부재(보수)."""
    cands = [DetectionCandidate(class_label='sofa', confidence=0.0, bbox=(10.0, 10.0, 5.0, 5.0))]
    res = compute_s1(cands, ['sofa'])
    assert res.absent is True and res.reason == 'zero_scores' and res.s1 == 0.0
