"""sigma_payload — 행동 호출 페이로드 검증 (ADR-0051 D16)."""

from __future__ import annotations

import math

import pytest

from intent_sigma_bridge.sigma_payload import parse_sigma_payload


def test_valid():
    assert parse_sigma_payload({'sigma': 'inspect', 'theta': {'target_id': 'sofa'}, 'c': 0.9}) == (
        'inspect', {'target_id': 'sofa'}, 0.9)


@pytest.mark.parametrize('data', [[1, 2], 42, 'inspect', None, {'sigma': 7},
                                  {'sigma': 'inspect', 'theta': [1]}, {'sigma': 'inspect', 'theta': 'sofa'}])
def test_malformed_returns_none(data):
    assert parse_sigma_payload(data) is None


@pytest.mark.parametrize('c', ['x', None, math.nan, math.inf, True, [1]])
def test_bad_c_defaults_to_zero(c):
    assert parse_sigma_payload({'sigma': 'inspect', 'theta': {}, 'c': c})[2] == 0.0


def test_missing_fields_defaults():
    assert parse_sigma_payload({}) == ('', {}, 0.0)
    assert parse_sigma_payload({'sigma': 'inspect', 'theta': None}) == ('inspect', {}, 0.0)


@pytest.mark.parametrize('theta', [
    {'target_id': 5}, {'viewpoint': 3}, {'direction': 12}, {'question': ['q']},
    {'position': [[1, 2], 3, 4]}, {'position': [math.nan, 0.0, 1.0]}, {'position': ['a', 'b', 'c']},
    {'position': [1.0, 2.0]}, {'position': [True, 0.0, 1.0]},
])
def test_bad_theta_field_types_rejected(theta):
    assert parse_sigma_payload({'sigma': 'move_to', 'theta': theta}) is None


def test_valid_position_and_null_strings_pass():
    assert parse_sigma_payload({'sigma': 'move_to', 'theta': {'position': [1, 2.5, 1.0]}}) is not None
    assert parse_sigma_payload({'sigma': 'inspect', 'theta': {'target_id': None}}) is not None
