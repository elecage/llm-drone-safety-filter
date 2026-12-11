"""tier2_gate 내부 — 상태 입력 발행 규칙 (ADR-0051 D45). ROS 의존 없음(호스트 단위 시험 가능).

status_adapter_node 가 이 규칙으로 배터리·링크 토픽을 낸다. 규칙을 한 곳에 두어 시험한다.
"""

from __future__ import annotations

import math
from typing import Optional


def link_lost(last_rx: Optional[float], now: float, loss_s: float) -> bool:
    """링크 손실 표지: 위치 메시지가 한 번도 없었거나 마지막 수신이 loss_s 초보다 오래됐으면 True."""
    if last_rx is None:
        return True
    return (now - last_rx) > loss_s


def battery_value_to_publish(
    last_pct: Optional[float],
    last_rx: Optional[float],
    now: float,
    source_stale_s: float,
) -> Optional[float]:
    """배터리 재발행 값: 원천 메시지가 source_stale_s 초 이내이면 마지막 값, 아니면 None(발행 중단).

    원천 NaN 은 수신 단계에서 걸러진다(last_pct 를 갱신하지 않는다). 0 % 로 바꾸면 Φ5 가 잘못 발동하므로
    발행을 멈춰 게이트가 'stale' 로 보게 한다.
    """
    if last_pct is None or last_rx is None:
        return None
    if (now - last_rx) > source_stale_s:
        return None
    return float(last_pct)


def remaining_is_usable(remaining: float) -> bool:
    """PX4 BatteryStatus.remaining 이 유한한 값인가 (NaN·무한대는 배터리 정보 없음으로 본다)."""
    return math.isfinite(remaining)
