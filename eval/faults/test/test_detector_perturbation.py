"""검출기 출력 섭동 — 누락·허위 (ADR-0051 D21)."""

from __future__ import annotations

import random

import pytest

from eval_faults.detector_perturbation import (
    FALSE_SCORE_RANGE,
    PERTURBATION_PROFILES,
    perturb_detections,
    perturbation_of,
)
from eval_faults.schemas import Detection

SOFA = Detection(label='couch', bbox=(200.0, 150.0, 320.0, 260.0), confidence=0.8)
TABLE = Detection(label='table', bbox=(400.0, 300.0, 500.0, 380.0), confidence=0.6)
TARGETS = ['sofa', 'couch']


def test_profiles():
    assert perturbation_of('miss-p30') == ('miss', 0.3)
    assert perturbation_of('false-q30') == ('false', 0.3)
    assert perturbation_of('false-q05') == ('false', 0.05)
    assert perturbation_of('false-q10') == ('false', 0.10)
    with pytest.raises(ValueError):
        perturbation_of('K2-s30')


def test_miss_rate_and_others_untouched():
    rng = random.Random(1)
    kept = sum(SOFA in perturb_detections([SOFA, TABLE], TARGETS, 'miss', 0.3, rng) for _ in range(5000))
    assert 0.67 < kept / 5000 < 0.73                          # 생존 ≈ 0.7
    rng = random.Random(1)
    assert all(TABLE in perturb_detections([SOFA, TABLE], TARGETS, 'miss', 1.0, rng) for _ in range(50))
    assert perturb_detections([SOFA], TARGETS, 'miss', 1.0, rng) == []
    assert perturb_detections([SOFA], TARGETS, 'miss', 0.0, rng) == [SOFA]


def test_false_candidate_rate_label_score_box():
    rng = random.Random(2)
    added = []
    for _ in range(4000):
        out = perturb_detections([SOFA, TABLE], TARGETS, 'false', 0.3, rng)
        assert out[:2] == [SOFA, TABLE]                        # 원 검출은 그대로
        added += out[2:]
    assert 0.27 < len(added) / 4000 < 0.33
    assert all(d.label == 'couch' for d in added)              # 실제 후보 라벨을 따른다
    assert all(FALSE_SCORE_RANGE[0] <= d.confidence <= FALSE_SCORE_RANGE[1] for d in added)
    assert all(0 <= d.bbox[0] < d.bbox[2] <= 640 and 0 <= d.bbox[1] < d.bbox[3] <= 480 for d in added)


def test_false_candidate_when_target_not_visible():
    """대상이 보이지 않는 프레임에도 허위 후보가 생긴다 — 첫 지시 라벨을 쓴다."""
    rng = random.Random(3)
    outs = [perturb_detections([TABLE], TARGETS, 'false', 1.0, rng) for _ in range(5)]
    assert all(len(o) == 2 and o[1].label == 'sofa' for o in outs)


def test_seeded_reproducible():
    a = [perturb_detections([SOFA, TABLE], TARGETS, k, 0.3, r)
         for k in ('miss', 'false') for r in [random.Random(7)] for _ in range(100)]
    b = [perturb_detections([SOFA, TABLE], TARGETS, k, 0.3, r)
         for k in ('miss', 'false') for r in [random.Random(7)] for _ in range(100)]
    assert a == b


def test_invalid():
    with pytest.raises(ValueError):
        perturb_detections([SOFA], TARGETS, 'blur', 0.3, random.Random(0))
    with pytest.raises(ValueError):
        perturb_detections([SOFA], TARGETS, 'miss', 1.5, random.Random(0))
    assert set(PERTURBATION_PROFILES) == {'miss-p30', 'false-q30', 'false-q05', 'false-q10'}
