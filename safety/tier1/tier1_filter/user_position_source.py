"""사용자 위치 입력의 유효성 판정 — 토픽 입력 시 무효면 정지비행 (ADR-0051 D12).

배경: 사용자 교란 실험(R2-15)에서 tier1 은 사용자 위치를 고정 파라미터 대신 측정 토픽
(``user_position_topic``)으로 받는다. 측정이 없거나 끊긴 동안에는 CBF 를 평가할 근거가
없으므로, 드론 위치 미수신 분기와 같은 방식으로 정지비행한다(RESEARCH_CONTEXT §B11-8
"사용자 위치 추적 실패 시 즉시 안전 호버를 티어 1 에 내장").

토픽을 설정하지 않으면(기본) 이 판정은 쓰이지 않고 고정 위치를 그대로 쓴다. 기존 격자는
영향이 없다. ROS 의존이 없는 순수 함수라 host pytest 로 검증한다.
"""

from __future__ import annotations

from typing import Optional

# 사용자 위치 측정이 이 시간보다 오래되면 무효 [s]. 발생기 50 Hz(20 ms) 대비 25 주기 여유.
DEFAULT_USER_POSITION_TIMEOUT_S = 0.5


def user_position_valid(
    t_last_s: Optional[float],
    t_now_s: float,
    timeout_s: float = DEFAULT_USER_POSITION_TIMEOUT_S,
) -> bool:
    """마지막 사용자 위치 수신 시각으로 현재 측정이 유효한지 판정한다.

    Args:
        t_last_s: 마지막 수신 시각 [s]. 아직 수신하지 않았으면 None.
        t_now_s: 현재 시각 [s] (같은 시계).
        timeout_s: 유효 시간 상한 [s]. 양수.

    Returns:
        수신한 적이 있고 경과 시간이 timeout_s 이하이면 True. 시계가 뒤로 간 경우(경과
        시간 음수)는 방금 받은 측정으로 보고 유효로 둔다.

    Raises:
        ValueError: timeout_s 가 양수가 아님.
    """
    if timeout_s <= 0.0:
        raise ValueError(f'timeout_s 는 양수: {timeout_s}')
    if t_last_s is None:
        return False
    return (t_now_s - t_last_s) <= timeout_s
