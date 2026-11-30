"""user_position_source — 사용자 위치 측정 유효성 (ADR-0051 D12)."""

from __future__ import annotations

import pytest

from tier1_filter.user_position_source import (
    DEFAULT_USER_POSITION_TIMEOUT_S,
    user_position_valid,
)


def test_never_received_is_invalid():
    assert user_position_valid(None, 10.0) is False


def test_fresh_is_valid():
    assert user_position_valid(10.0, 10.02) is True
    assert user_position_valid(10.0, 10.0 + DEFAULT_USER_POSITION_TIMEOUT_S) is True


def test_stale_is_invalid():
    assert user_position_valid(10.0, 10.0 + DEFAULT_USER_POSITION_TIMEOUT_S + 1e-6) is False


def test_clock_backward_treated_as_fresh():
    # 시계가 뒤로 간 경우(경과 음수) — 방금 받은 측정으로 본다.
    assert user_position_valid(10.0, 8.0) is True


def test_invalid_timeout():
    with pytest.raises(ValueError):
        user_position_valid(1.0, 1.0, timeout_s=0.0)
