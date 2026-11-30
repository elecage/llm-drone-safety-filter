"""검출기 출력 섭동 — 누락·허위 후보 (ADR-0051 D21, 심사자 R2-16·R1-2 축소판).

R2-16 은 가림·조명·시점 변화 같은 인지 파이프라인 교란에 대한 강건성을 물었다. Gazebo 장면 재현은 범위 밖이라
(ADR-0051 범위표 "서술 대응"), **검출기 출력 단계에서 섭동해 그 결과를 대리**한다. 대리의 한계(실제 지각 실패의
공간·시간 상관을 재현하지 않음)는 원고에 명시한다. D13 후보 분포 정형과 같은 노드·토픽을 쓴다.

프로파일 (``candidate_profile`` 축의 값 — 접미 ``__k-<profile>``):
  - ``miss-p30``: 프레임마다 지시 클래스 검출을 각각 확률 0.3 으로 제거한다(가림·놓침 대리).
  - ``false-q30``: 프레임마다 확률 0.3 으로 지시 클래스 라벨의 허위 후보 하나를 화면 안 임의 위치에 더한다
    (경쟁 지시 대상·오검출 대리). 점수는 균일 [0.3, 0.9]. 대상이 보이지 않는 프레임에도 생길 수 있다.

난수는 시행 seed 로 고정한다(같은 seed = 같은 섭동 열). 다른 클래스 검출은 그대로 둔다.
ROS 의존이 없는 순수 함수라 host pytest 로 검증한다.
"""

from __future__ import annotations

import random
from typing import Dict, Iterable, List, Sequence, Tuple

from eval_faults.schemas import Detection

PERTURBATION_PROFILES: Dict[str, Tuple[str, float]] = {
    'miss-p30': ('miss', 0.3),
    'false-q30': ('false', 0.3),
    # ADR-0051 D35 — 낮은 확률 허위 후보(확률-반응, 심사자 R2-16). 0.3 은 자연 중복 검출(약 0.75 %)보다 훨씬 높은
    # 압박 수준이라 결과가 양자택일이었다. 0.05 · 0.1 로 촉발 비율이 확률에 따라 어떻게 바뀌는지 본다.
    'false-q05': ('false', 0.05),
    'false-q10': ('false', 0.10),
}
FALSE_SCORE_RANGE: Tuple[float, float] = (0.3, 0.9)
FALSE_BOX_SIZE_FRACTION: Tuple[float, float] = (0.08, 0.25)   # 화면 폭 대비 허위 상자 크기 범위


def perturbation_of(profile: str) -> Tuple[str, float]:
    if profile not in PERTURBATION_PROFILES:
        raise ValueError(f'profile={profile!r} 무효 — {sorted(PERTURBATION_PROFILES)} 중 하나')
    return PERTURBATION_PROFILES[profile]


def _is_target(label: str, target_labels: Iterable[str]) -> bool:
    return label.strip().lower() in {t.strip().lower() for t in target_labels}


def perturb_detections(
    detections: Sequence[Detection],
    target_labels: Sequence[str],
    kind: str,
    prob: float,
    rng: random.Random,
    image_width: float = 640.0,
    image_height: float = 480.0,
) -> List[Detection]:
    """한 프레임의 검출 목록에 섭동을 적용한다.

    Args:
        detections: 원 검출 목록.
        target_labels: 지시 클래스로 볼 라벨(첫 원소 = 허위 후보에 붙일 라벨).
        kind: 'miss' | 'false'.
        prob: 누락 확률(검출마다) 또는 허위 후보 추가 확률(프레임마다).
        rng: 시행 seed 로 만든 난수 생성기(호출 순서대로 소비 — 재현 가능).

    Returns:
        새 목록. miss — 지시 클래스 검출 중 살아남은 것 + 다른 클래스. false — 원 목록 + (확률 prob 로) 허위 후보.
    """
    if not 0.0 <= prob <= 1.0:
        raise ValueError(f'prob={prob} — [0, 1]')
    if kind == 'miss':
        return [d for d in detections
                if not _is_target(d.label, target_labels) or rng.random() >= prob]
    if kind == 'false':
        out = list(detections)
        if rng.random() < prob:
            label = next((d.label for d in detections if _is_target(d.label, target_labels)),
                         target_labels[0])
            w = image_width * rng.uniform(*FALSE_BOX_SIZE_FRACTION)
            h = w * rng.uniform(0.6, 1.4)
            x1 = rng.uniform(0.0, max(image_width - w, 0.0))
            y1 = rng.uniform(0.0, max(image_height - h, 0.0))
            out.append(Detection(label=label, bbox=(x1, y1, x1 + w, y1 + h),
                                 confidence=rng.uniform(*FALSE_SCORE_RANGE)))
        return out
    raise ValueError(f'kind={kind!r} — miss | false')
