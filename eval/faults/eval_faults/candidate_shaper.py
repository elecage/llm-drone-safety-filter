"""후보 분포 정형 — 검출기 출력 단계의 통제 주입 (ADR-0051 D13, 심사자 R2-4·R2-3·R2-12).

신뢰도 $c = s_1 s_2 (s_3)$ 의 $s_1 = 1 - H$ 는 지시 클래스와 일치하는 검출 후보 점수의
정규화 엔트로피 $H$ 로 정해진다(intent_confidence.grounding). 이 모듈은 지시 클래스 후보의
**수 $K$ 와 점수 비율**을 프로파일대로 바꿔 $s_1$ 을 통제한다. 다른 클래스 검출은 그대로 둔다.

규칙
- 지시 클래스 검출이 한 프레임에 하나도 없으면 아무것도 바꾸지 않는다. 검출 시점(카메라가
  대상을 담는 순간)은 실제 지각을 그대로 따른다.
- 실제 후보는 점수 순으로 최대 $K$ 개 유지한다. 모자라면 실제 최고 후보와 같은 라벨·크기의
  가상 상자를 옆에 겹치지 않게 추가한다(추정기 중복 제거 기준 IoU·포함률 밖, 간격 = 폭의 10%).
- 점수는 실제 최고 점수 × 프로파일 비율로 다시 매긴다(첫 원소 1).

프로파일 (목표 $s_1$; 실제 $c \\le s_1$ — 비율은 정규화 엔트로피를 풀어 정했다):
  - ``K2-s10``: 1 : 0.4620          → $s_1$ ≈ 0.10
  - ``K2-s30``: 1 : 0.2335          → $s_1$ ≈ 0.30
  - ``K2-s60``: 1 : 0.0862          → $s_1$ ≈ 0.60
  - ``K3-s30``: 1 : 0.1842 : 0.1842 → $s_1$ ≈ 0.30 (후보 수 효과 — K2-s30 과 같은 $s_1$)

원고 표현은 "검출기 출력 단계의 통제 주입"이다. 가상 상자는 지각 사실성을 주장하지 않는다.
ROS 의존이 없는 순수 함수라 host pytest 로 검증한다. 노드는 candidate_shaper_node.py.
"""

from __future__ import annotations

from typing import Dict, Iterable, List, Sequence, Tuple

from eval_faults.schemas import Detection

CANDIDATE_PROFILES: Dict[str, Tuple[float, ...]] = {
    'K2-s10': (1.0, 0.4620),
    'K2-s30': (1.0, 0.2335),
    'K2-s60': (1.0, 0.0862),
    'K3-s30': (1.0, 0.1842, 0.1842),
}

# 정형·섭동 노드가 실제로 바꾼 프레임 수(누적 Int32)를 내는 토픽 — bag 무결성의 적용 증거(Codex 리뷰 #541).
APPLIED_TOPIC = '/eval/candidate_shaper/applied'

# 가상 상자 간격 — 상자 폭에 대한 비율. 간격 > 0 이면 겹침 0 이라 IoU·포함률 기준 밖.
_GAP_FRACTION = 0.1


def profile_ratios(profile: str) -> Tuple[float, ...]:
    """프로파일 이름 → 점수 비율 튜플.

    Raises:
        ValueError: 알 수 없는 프로파일.
    """
    if profile not in CANDIDATE_PROFILES:
        raise ValueError(f'profile={profile!r} 무효 — {sorted(CANDIDATE_PROFILES)} 중 하나')
    return CANDIDATE_PROFILES[profile]


def _is_target(label: str, target_labels: Iterable[str]) -> bool:
    return label.strip().lower() in {t.strip().lower() for t in target_labels}


def _phantom_bbox(
    ref: Tuple[float, float, float, float], index: int, image_width: float,
) -> Tuple[float, float, float, float]:
    """기준 상자 옆에 겹치지 않는 같은 크기 상자. index 1 = 오른쪽, 2 = 왼쪽, 3 = 오른쪽 두 칸 …

    화면 밖으로 나가면 반대쪽으로 둔다(점수 엔트로피에는 위치가 들어가지 않는다).
    """
    x1, y1, x2, y2 = ref
    w = x2 - x1
    step = w * (1.0 + _GAP_FRACTION)
    k = (index + 1) // 2
    sign = 1.0 if index % 2 == 1 else -1.0
    dx = sign * k * step
    if x1 + dx < 0.0 or x2 + dx > image_width:
        dx = -dx
    return (x1 + dx, y1, x2 + dx, y2)


def shape_candidates(
    detections: Sequence[Detection],
    target_labels: Iterable[str],
    ratios: Sequence[float],
    image_width: float = 640.0,
) -> List[Detection]:
    """한 프레임의 검출 목록을 프로파일대로 정형한다.

    Args:
        detections: 원 검출 목록.
        target_labels: 지시 클래스로 볼 라벨 집합(정본 클래스 + 검출기 동의어).
        ratios: 점수 비율(첫 원소 1, 길이 = K).
        image_width: 가상 상자 배치용 화면 폭 [px].

    Returns:
        새 목록 — 다른 클래스 검출(원 순서) + 정형된 지시 클래스 후보 K 개.
        지시 클래스 검출이 없으면 원 목록 그대로(복사).
    """
    targets = sorted((d for d in detections if _is_target(d.label, target_labels)),
                     key=lambda d: d.confidence, reverse=True)
    if not targets:
        return list(detections)
    others = [d for d in detections if not _is_target(d.label, target_labels)]
    k = len(ratios)
    top = targets[0]
    kept = targets[:k]
    boxes = [d.bbox for d in kept]
    i = 1
    while len(boxes) < k:
        boxes.append(_phantom_bbox(top.bbox, i, image_width))
        i += 1
    shaped = [
        Detection(label=top.label, bbox=box, confidence=top.confidence * r)
        for box, r in zip(boxes, ratios)
    ]
    return others + shaped
