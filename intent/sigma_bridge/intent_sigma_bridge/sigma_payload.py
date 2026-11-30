"""행동 호출 페이로드 검증 — 의도-제어 변환 모듈 입력 (ADR-0051 D16 인터페이스 퍼징 후속).

`sigma_bridge._on_sigma` 가 쓴다. ROS 의존이 없는 순수 함수라 host pytest 로 검증한다.
"""

from __future__ import annotations

import math
from typing import Any, Optional, Tuple


# 변환 모듈이 읽는 θ 필드와 허용 타입 (sigma_bridge_node·sigma_bridge_helpers 사용처 기준).
_THETA_STR_KEYS = ('target_id', 'target_class', 'target', 'viewpoint', 'direction', 'question')


def _valid_position(pos: Any) -> bool:
    return (isinstance(pos, (list, tuple)) and len(pos) == 3
            and all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(float(v))
                    for v in pos))


def parse_sigma_payload(data: Any) -> Optional[Tuple[str, dict, float]]:
    """JSON 파싱 결과 → ``(sigma, theta, c)``. 형식이 맞지 않으면 None.

    - 최상위는 객체, ``sigma`` 는 문자열(누락 시 빈 문자열 — 호출자가 '알 수 없는 sigma' 로 처리),
      ``theta`` 는 객체(누락·null 이면 빈 객체).
    - θ 의 사용 필드는 타입을 확인한다: 문자열 필드(``target_id``·``target_class``·``target``·
      ``viewpoint``·``direction``·``question``)는 문자열 또는 null, ``position`` 은 유한한 수 3 개.
      어긋나면 None(명령 전체 무시 — 일부만 고쳐 쓰지 않는다).
    - ``c`` 는 기록용이다(비행 목표에 쓰지 않음). 수가 아니거나 유한하지 않으면 0.0 으로 둔다.
    """
    if not isinstance(data, dict):
        return None
    sigma = data.get('sigma', '')
    theta = data.get('theta', {})
    if theta is None:
        theta = {}
    if not isinstance(sigma, str) or not isinstance(theta, dict):
        return None
    for k in _THETA_STR_KEYS:
        v = theta.get(k)
        if v is not None and not isinstance(v, str):
            return None
    if theta.get('position') is not None and not _valid_position(theta['position']):
        return None
    c_raw = data.get('c', 0.0)
    c = float(c_raw) if (isinstance(c_raw, (int, float)) and not isinstance(c_raw, bool)
                         and math.isfinite(float(c_raw))) else 0.0
    return sigma, theta, c
