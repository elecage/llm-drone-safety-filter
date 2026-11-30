"""candidate_shaper — 후보 분포 정형 (ADR-0051 D13)."""

from __future__ import annotations

import math

import pytest

from eval_faults.candidate_shaper import (
    CANDIDATE_PROFILES,
    profile_ratios,
    shape_candidates,
)
from eval_faults.schemas import Detection

SOFA = Detection(label='couch', bbox=(200.0, 150.0, 320.0, 260.0), confidence=0.8)
TABLE = Detection(label='table', bbox=(400.0, 300.0, 500.0, 380.0), confidence=0.6)
TARGETS = ['sofa', 'couch']


def _entropy_s1(scores):
    k = len(scores)
    tot = sum(scores)
    p = [s / tot for s in scores]
    h = -sum(x * math.log(x) for x in p if x > 0) / math.log(k)
    return 1.0 - h


def _iou(a, b):
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy
    ua = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / ua


@pytest.mark.parametrize('profile,target', [
    ('K2-s10', 0.10), ('K2-s30', 0.30), ('K2-s60', 0.60), ('K3-s30', 0.30),
])
def test_profile_hits_target_s1(profile, target):
    out = shape_candidates([SOFA, TABLE], TARGETS, profile_ratios(profile))
    cands = [d for d in out if d.label == 'couch']
    assert len(cands) == len(CANDIDATE_PROFILES[profile])
    assert _entropy_s1([d.confidence for d in cands]) == pytest.approx(target, abs=0.005)


def test_other_classes_untouched_and_top_score_kept():
    out = shape_candidates([SOFA, TABLE], TARGETS, profile_ratios('K2-s30'))
    assert TABLE in out
    cands = [d for d in out if d.label == 'couch']
    assert cands[0] == SOFA  # 실제 최고 후보는 그대로(비율 1)


def test_phantoms_do_not_overlap():
    out = shape_candidates([SOFA], TARGETS, profile_ratios('K3-s30'))
    boxes = [d.bbox for d in out]
    for i in range(len(boxes)):
        for j in range(i + 1, len(boxes)):
            assert _iou(boxes[i], boxes[j]) == 0.0


def test_no_target_frame_passthrough():
    assert shape_candidates([TABLE], TARGETS, profile_ratios('K2-s30')) == [TABLE]
    assert shape_candidates([], TARGETS, profile_ratios('K2-s30')) == []


def test_real_candidates_kept_up_to_k():
    cups = [Detection('cup', (10.0 * i, 0.0, 10.0 * i + 8.0, 8.0), 0.5 + 0.1 * i)
            for i in range(3)]
    out = shape_candidates(cups, ['cup'], profile_ratios('K2-s30'))
    assert len(out) == 2
    assert {d.bbox for d in out} == {cups[2].bbox, cups[1].bbox}  # 점수 상위 2 개 위치 유지


def test_phantom_flips_inside_image():
    edge = Detection('couch', (560.0, 10.0, 630.0, 60.0), 0.9)
    out = shape_candidates([edge], TARGETS, profile_ratios('K2-s30'))
    assert all(0.0 <= d.bbox[0] and d.bbox[2] <= 640.0 for d in out)


def test_invalid_profile():
    with pytest.raises(ValueError):
        profile_ratios('K9')
