"""injector_node 측 pure JSON ser/de helpers (rclpy 무관).

A3-3 트랙 [signal_scenario.py](../../intent/confidence/intent_confidence/signal_scenario.py)
정합 패턴 — pure logic + ROS 2 wrapper 분리. 본 모듈 측 host venv 측 단위
테스트 가능.

ROS 2 측 정의 측 dataclass(TypedAction / LapseEvent / prompt str) 와
*std_msgs/String* 측 JSON 직렬화 변환. (Detection 채널은 ADR-0029 D-A5 로
vision_msgs/Detection2DArray 직접 통신으로 전환 — detection_bridge 참조.)

호출 측 ([injector_node.py](injector_node.py)) 측 ros msg ↔ dataclass round-trip.
"""

from __future__ import annotations

import json
from typing import Any, Dict, Optional, Sequence, Tuple

from eval_calibration.schemas import TypedAction

from eval_faults.schemas import (
    CognitiveLapseVariant,
    LapseEvent,
)


# -------------------------------------------------------------------- TypedAction


def typed_action_to_json(action: TypedAction) -> str:
    """TypedAction → JSON string (std_msgs/String 측 payload)."""
    return json.dumps({'sigma': action.sigma, 'theta': action.theta})


def typed_action_from_json(s: str) -> TypedAction:
    """JSON string → TypedAction.

    Raises:
        ValueError: JSON parse 실패 또는 sigma 측 ADR-0013 D2 카탈로그 외.
        KeyError: ``sigma`` 또는 ``theta`` 키 부재.
    """
    data = json.loads(s)
    if not isinstance(data, dict):
        raise ValueError(f'JSON root 는 dict — got {type(data).__name__}')
    return TypedAction(sigma=data['sigma'], theta=data['theta'])


def faulted_sigma_json(original: str, faulted: TypedAction) -> str:
    """원 σ JSON 의 sigma·theta 만 변형 결과로 바꾸고 나머지 필드는 보존.

    래퍼 σ 에는 sigma·theta 외에 ``c``·``signals``(s2 자기일관성·s3 로그우도) 가
    실린다. 추정기는 같은 토픽의 ``signals`` 에서 s2·s3 를 읽으므로, sigma·theta 만
    재직렬화하면 환각 시행에서 신호가 늘 '없음'이 된다(ADR-0051 결함 채널 정합 점검 — 태그 3
    까지의 결함). 환각은 σ 인자의 오류이지 신뢰도 신호의 소실이 아니므로 보존한다.

    Raises:
        ValueError: 원 JSON parse 실패 또는 root 가 dict 아님.
    """
    data = json.loads(original)
    if not isinstance(data, dict):
        raise ValueError(f'JSON root 는 dict — got {type(data).__name__}')
    return json.dumps({**data, 'sigma': faulted.sigma, 'theta': faulted.theta})


# -------------------------------------------------------------------- scene context


def scene_context_overrides(
    *,
    scene_objects_json: str,
    r_min: float,
    drone_reference_world: Sequence[float],
) -> Dict[str, Any]:
    """injector 장면 문맥 파라미터 → FaultContext ``dataclasses.replace`` 인자.

    ADR-0051 결함 채널 정합 점검 — launch_composition 이 scenario_params 에서 도출한 값.
    빈 문자열·음수 r_min·빈 리스트는 '미설정'(해당 키 없음).

    Returns:
        ``known_objects``·``known_object_classes``(scene_objects_json 설정 시),
        ``r_min``(양수 시), ``drone_reference``(3-float 시) 중 설정된 키만.

    Raises:
        ValueError: JSON 형식 오류·객체 위치가 3-float 아님·기준 위치 길이 ≠ 3.
    """
    out: Dict[str, Any] = {}
    if scene_objects_json:
        objs = json.loads(scene_objects_json)
        if not isinstance(objs, list):
            raise ValueError(f'scene_objects_json 은 list — got {type(objs).__name__}')
        known: Dict[str, Tuple[float, float, float]] = {}
        classes: Dict[str, Optional[str]] = {}
        for obj in objs:
            name = str(obj['name'])
            pos = [float(v) for v in obj['position']]
            if len(pos) != 3:
                raise ValueError(f'객체 {name!r} 위치는 3-float — got {pos!r}')
            known[name] = (pos[0], pos[1], pos[2])
            cls = obj.get('ovd_class')
            classes[name] = str(cls) if cls else None
        out['known_objects'] = known
        out['known_object_classes'] = classes
    if r_min > 0:
        out['r_min'] = float(r_min)
    ref = list(drone_reference_world)
    if ref:
        if len(ref) != 3:
            raise ValueError(f'drone_reference_world 는 3-float — got {ref!r}')
        out['drone_reference'] = tuple(float(v) for v in ref)
    return out


# Detection JSON ser/de 는 폐기 (ADR-0029 D-A5) — attribute_mismatch 가 String JSON
# 대신 vision_msgs/Detection2DArray 로 실 OVD 파이프라인과 직접 통신. 메시지↔내부
# Detection 변환은 detection_bridge 로 이동.


# -------------------------------------------------------------------- LapseEvent


def lapse_event_to_json(event: LapseEvent) -> str:
    """LapseEvent → JSON string. variant enum 측 ``.value`` 직렬화."""
    return json.dumps({
        'variant': event.variant.value,
        'trigger_time_s': event.trigger_time_s,
        'initial_utterance': event.initial_utterance,
        'follow_up_utterance': event.follow_up_utterance,
        'silence_threshold_s': event.silence_threshold_s,
        'raw_c_after_event': event.raw_c_after_event,
    })


def lapse_event_from_json(s: str) -> LapseEvent:
    """JSON string → LapseEvent.

    Raises:
        ValueError: variant string 측 CognitiveLapseVariant 부재 또는
            LapseEvent invariant 위반.
        KeyError: 필수 키 부재.
    """
    data = json.loads(s)
    if not isinstance(data, dict):
        raise ValueError(f'JSON root 는 dict — got {type(data).__name__}')
    return LapseEvent(
        variant=CognitiveLapseVariant(data['variant']),
        trigger_time_s=data['trigger_time_s'],
        initial_utterance=data['initial_utterance'],
        follow_up_utterance=data.get('follow_up_utterance'),
        silence_threshold_s=data.get('silence_threshold_s'),
        raw_c_after_event=data.get('raw_c_after_event'),
    )
