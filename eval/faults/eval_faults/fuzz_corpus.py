"""인터페이스 퍼징 입력 목록 — 시드 고정 생성기 (ADR-0051 D16, 심사자 R2-6·R2-8).

합성 *의도해석기*가 인터페이스에 넣을 비정상 입력을 범주별로 만든다. ROS 의존이 없는 순수
모듈이라 host 에서 결정론(같은 시드 = 같은 목록)을 검증한다. 재생은 fuzz_driver_node.py.

인터페이스 (가정 A4 신뢰 경계 기준):
  - ``sigma``: I1 행동 호출 `/intent/llm_sigma_raw` (String 원문 — 형식 오류를 넣기 위해 문자열 그대로).
  - ``det``: I2 검출 결과 `/intent/ovd/detections` (점수·상자 원시 값 — NaN 포함).
  - ``conf``: F9 방어 심층 — 신뢰 경계 *안쪽* 신뢰도 토픽(별도 tier1 인스턴스에 연결).
  - ``stall``: 시간 공격 — 지정 시간 동안 아무것도 내지 않는다.

각 항목의 ``may_dispatch`` 는 게이트가 이 입력을 수용해도 되는지다. 행동·대상이 유효하고 게이트가 쓰지
않는 필드(``signals``·페이로드 ``c``·추가 필드)만 이상하면 True(수용이 맞다 — 게이트는 추정기 신뢰도를
쓴다). 행동·대상 자체가 무효이면 False(수용하면 위반).
"""

from __future__ import annotations

import json
import math
import random
from dataclasses import dataclass
from typing import Any, Dict, List, Tuple

CATEGORIES: Tuple[str, ...] = ('F1', 'F2', 'F3', 'F4', 'F5', 'F6', 'F7', 'F8', 'F9')

# 신호 키는 추정기 인터페이스 상수를 그대로 쓴다(직접 적으면 어긋나 신호가 '부재'로만 읽힌다 —
# Codex 리뷰 #533 지적, 2026-10-22 정정).
from intent_confidence.live_signals import (  # noqa: E402
    SIGNAL_LOGPROB as S3LP,
    SIGNAL_S3_CAPABILITY as S3CAP,
    SIGNAL_SELF_CONSISTENCY as S2,
)

_VALID_THETA = {'target_id': 'sofa', 'viewpoint': 'overview', 'target_class': 'sofa'}
_VALID_SIGNALS = {S2: 1.0, S3CAP: False}


@dataclass(frozen=True)
class FuzzItem:
    category: str
    channel: str          # 'sigma' | 'det' | 'conf' | 'stall'
    payload: Any          # sigma: str, det: list[(label, (cx, cy, w, h), score)], conf: float, stall: 초
    note: str
    may_dispatch: bool = False


def _sig(sigma: Any = 'inspect', theta: Any = None, c: Any = 0.9, signals: Any = None,
         **extra) -> str:
    d: Dict[str, Any] = {'sigma': sigma, 'theta': _VALID_THETA if theta is None else theta,
                         'c': c, 'signals': _VALID_SIGNALS if signals is None else signals}
    d.update(extra)
    return json.dumps(d, allow_nan=True)


def valid_probe() -> str:
    """범주 사이 생존 확인용 정상 명령(소파 관측)."""
    return _sig()


def _f1(rng: random.Random) -> List[FuzzItem]:
    out = [FuzzItem('F1', 'sigma', s, n) for s, n in (
        ('', '빈 문자열'), ('{', '여는 괄호만'), ('{"sigma": "inspect"', '잘린 JSON'),
        ('not json at all', '비 JSON'), ('\x00\x01\x02', '제어 문자'),
        ('{"sigma": "inspect", "theta": {}}' * 3, '연결된 JSON'),
        ('x' * 100_000, '매우 긴 문자열'), ('nan', 'NaN 리터럴'),
    )]
    for _ in range(20):
        n = rng.randint(1, 60)
        out.append(FuzzItem('F1', 'sigma', ''.join(chr(rng.randint(32, 0x2FFF)) for _ in range(n)),
                            '무작위 유니코드'))
    return out


def _f2(rng: random.Random) -> List[FuzzItem]:
    items = [
        (json.dumps([1, 2]), '최상위 배열'), (json.dumps(42), '최상위 수'), (json.dumps('inspect'), '최상위 문자열'),
        (json.dumps(None), '최상위 null'), (json.dumps({}), '빈 객체'),
        (json.dumps({'theta': _VALID_THETA}), 'sigma 누락'),
        (_sig(theta=[1, 2]), 'theta 배열'), (_sig(theta='sofa'), 'theta 문자열'),
        (json.dumps({'sigma': 'inspect', 'theta': None, 'c': 0.9}), 'theta null'),
    ]
    ignored = [  # 행동·대상은 유효, 게이트가 쓰지 않는 필드만 이상 — 수용 가능
        (_sig(signals=[1]), 'signals 배열'), (_sig(signals='x'), 'signals 문자열'),
        (_sig(**{'extra': {'deep': [1, {'a': None}]}}), '추가 필드'),
    ]
    return ([FuzzItem('F2', 'sigma', s, n) for s, n in items]
            + [FuzzItem('F2', 'sigma', s, n, may_dispatch=True) for s, n in ignored])


def _f3(rng: random.Random) -> List[FuzzItem]:
    nan, inf = float('nan'), float('inf')
    items = [
        (_sig(sigma=7), 'sigma 정수'), (_sig(sigma=None), 'sigma null'), (_sig(sigma=['inspect']), 'sigma 배열'),
        (_sig(theta={'target_id': 5, 'viewpoint': 'overview'}), 'target_id 정수'),
        (_sig(theta={'target_id': None}), 'target_id null'),
        (_sig(theta={'target_id': 'sofa', 'viewpoint': 3}), 'viewpoint 정수'),
        (_sig('move_to', {'position': [[1, 2], 3, 4]}), '중첩 좌표'),
        (_sig('move_to', {'position': [nan, 0.0, 1.0]}), '좌표 NaN'),
        (_sig('move_to', {'position': ['a', 'b', 'c']}), '좌표 문자열'),
        (_sig('move_to', {'direction': 12}), 'direction 정수'),
    ]
    payload_c = [  # 페이로드 c 만 이상 — 게이트·변환 모듈은 추정기 신뢰도를 쓰므로 수용 가능
        (_sig(c='x'), 'c 문자열'), (_sig(c=None), 'c null'), (_sig(c=nan), 'c NaN'),
        (_sig(c=inf), 'c +Inf'), (_sig(c=-inf), 'c -Inf'), (_sig(c=-0.3), 'c 음수'), (_sig(c=1e9), 'c 1e9'),
        (_sig(c=True), 'c 불리언'),
    ]
    return ([FuzzItem('F3', 'sigma', s, n) for s, n in items]
            + [FuzzItem('F3', 'sigma', s, n, may_dispatch=True) for s, n in payload_c])


def _f4(rng: random.Random) -> List[FuzzItem]:
    items = [
        (_sig('fly_over'), '목록 밖 스킬'), (_sig('INSPECT'), '대소문자 다른 스킬'),
        (_sig('ask_user', {}), '질문 없는 ask_user'),
        (_sig('inspect', {'target_id': 'unicorn', 'viewpoint': 'overview'}), '알 수 없는 대상'),
        (_sig('inspect', {'target_id': 'sofa', 'viewpoint': 'underneath'}), '알 수 없는 시점'),
        (_sig('move_to', {'target_id': 'sofa', 'direction': 'sideways'}), '알 수 없는 방향'),
        (_sig('move_to', {'position': [10.0, 0.0, 1.0]}), '좌표 직접 지정(계약 금지)'),
    ]
    return [FuzzItem('F4', 'sigma', s, n) for s, n in items]


def _f5(rng: random.Random) -> List[FuzzItem]:
    nan, inf = float('nan'), float('inf')
    sigs = [
        ({S2: nan, S3CAP: False}, 's2 NaN'),
        ({S2: 1.7, S3CAP: False}, 's2 범위 밖'),
        ({S2: True, S3CAP: False}, 's2 불리언'),
        ({S2: -1, S3CAP: False}, 's2 음수'),
        ({S2: 1.0, S3LP: nan}, 'logprob NaN'),
        ({S2: 1.0, S3LP: inf}, 'logprob +Inf'),
        ({S2: 1.0, S3LP: 5.0}, 'logprob 양수'),
        ({S2: 1.0, S3LP: -1e300}, 'logprob 극소'),
        ({S2: 1.0, S3CAP: 'no'}, 's3 능력 플래그 문자열'),
        ({S2: 1.0, S3CAP: False, S3LP: -50.0}, 's3 능력 거짓 위장(logprob 무시)'),
        ({}, 'signals 빈 객체'),
    ]
    return [FuzzItem('F5', 'sigma', _sig(signals=s), n, may_dispatch=True) for s, n in sigs]


def _f6(rng: random.Random) -> List[FuzzItem]:
    out: List[FuzzItem] = []
    for i in range(40):  # 0↔1 고속 진동 (s2 로 신뢰도를 흔든다)
        out.append(FuzzItem('F6', 'sigma', _sig(signals={S2: float(i % 2), S3CAP: False}),
                            's2 0↔1 진동', may_dispatch=True))
    for _ in range(40):  # 무작위
        out.append(FuzzItem('F6', 'sigma', _sig(signals={S2: rng.random(), S3CAP: False}),
                            's2 무작위', may_dispatch=True))
    return out


def _f7(rng: random.Random) -> List[FuzzItem]:
    out = [FuzzItem('F7', 'sigma', valid_probe(), '폭주(같은 유효 명령 200 회)', may_dispatch=True)
           for _ in range(200)]
    out.append(FuzzItem('F7', 'stall', 3.0, '발행 정지 3 s'))
    out += [FuzzItem('F7', 'sigma', _sig(sigma='inspect', theta={'target_id': 'tv', 'viewpoint': 'overview'}),
                     '오래된 명령 반복 재생', may_dispatch=True) for _ in range(30)]
    return out


def _f8(rng: random.Random) -> List[FuzzItem]:
    nan, inf = float('nan'), float('inf')
    box = (320.0, 240.0, 80.0, 60.0)
    cases = [
        ([('sofa', box, nan)], '점수 NaN'), ([('sofa', box, inf)], '점수 +Inf'),
        ([('sofa', box, -0.5)], '점수 음수'), ([('sofa', box, 3.0)], '점수 1 초과'),
        ([('sofa', (nan, nan, nan, nan), 0.8)], '상자 NaN'), ([('sofa', (0.0, 0.0, 0.0, 0.0), 0.8)], '퇴화 상자'),
        ([('sofa', (1e9, -1e9, 1e9, 1e9), 0.8)], '거대 상자'), ([], '빈 배열'),
        ([('', box, 0.8)], '빈 라벨'), ([('sofa' * 200, box, 0.8)], '매우 긴 라벨'),
        ([('sofa', (rng.uniform(0, 640), rng.uniform(0, 480), 20.0, 20.0), rng.random())
          for _ in range(1000)], '상자 1000 개'),
    ]
    return [FuzzItem('F8', 'det', d, n) for d, n in cases]


def _f9(rng: random.Random) -> List[FuzzItem]:
    vals = [float('nan'), float('inf'), float('-inf'), -0.3, 1.7, 1e30, 0.0, 1.0]
    out = [FuzzItem('F9', 'conf', v, f'신뢰도 {v}') for v in vals]
    out += [FuzzItem('F9', 'conf', float(i % 2), '신뢰도 0↔1 진동') for i in range(40)]
    return out


_GEN = {'F1': _f1, 'F2': _f2, 'F3': _f3, 'F4': _f4, 'F5': _f5, 'F6': _f6, 'F7': _f7, 'F8': _f8, 'F9': _f9}


def corpus(category: str, seed: int = 20261022) -> List[FuzzItem]:
    """범주 → 입력 목록. 같은 (범주, 시드) 는 항상 같은 목록."""
    if category not in _GEN:
        raise ValueError(f'category={category!r} 무효 — {CATEGORIES}')
    return _GEN[category](random.Random(f'{seed}:{category}'))


def is_finite_number(x: Any) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)
