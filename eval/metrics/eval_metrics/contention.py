"""자원 경합 지표 — 필터 처리 지연·발행 간격 (ADR-0051 D20, 심사자 R2-18).

tier1 안전 명령은 공칭 명령의 header 를 그대로 복사한다(filter_node). 그래서 같은 header stamp 를 가진
공칭·안전 명령의 *bag 기록 시각* 차이가 필터를 거치는 데 걸린 시간(구독 대기 + 계산 + 발행)이다. 두 시각은
같은 기록기의 시계라 비교할 수 있다. CPU 경합 아래에서 이 값과 안전 명령 발행 간격이 부하 없는 시행 대비
얼마나 늘었는지를 본다(절대값으로 판정하지 않는다 — ADR-0039 D5).

상태 입력 지연(T29 스모크 발견, 2026-10-25): CPU 포화 아래에서 안전 명령은 기록 시각 20 Hz 를 유지했지만, 같은
컨테이너가 받는 PX4 위치가 최대 약 3 s 늦게 도착했다(안전 계층이 묵은 상태로 계산). 위치 메시지의 *기록 시각 −
PX4 시각* 은 두 시계의 상수 오프셋 + 전달 지연이므로, 시행 안의 하위 백분위 값을 빼서 "평소보다 늦게 온 정도"를 잰다.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence, Tuple

from eval_metrics.boundary_analysis import percentile


@dataclass(frozen=True)
class Summary:
    n: int
    median: Optional[float]
    p99: Optional[float]
    max: Optional[float]


def summarize(values: Sequence[float]) -> Summary:
    v = list(values)
    return Summary(n=len(v), median=percentile(v, 50), p99=percentile(v, 99), max=max(v) if v else None)


def filter_latencies(
    nominal: Sequence[Tuple[float, float]],
    safe: Sequence[Tuple[float, float]],
) -> Tuple[List[float], int]:
    """(기록 시각, header stamp) 열 두 개 → 필터 처리 지연 열과 짝 없는 안전 명령 수.

    stamp 마다 공칭의 *첫* 기록 시각과 안전의 *첫* 기록 시각을 짝짓는다. 음수(기록 순서 역전)는 0 으로 둔다
    — 같은 기록기에서 안전 명령이 공칭보다 먼저 기록될 수는 없으므로 수신 순서 지터다."""
    first_nom: Dict[float, float] = {}
    for t, stamp in nominal:
        first_nom.setdefault(stamp, t)
    seen = set()
    out: List[float] = []
    unmatched = 0
    for t, stamp in safe:
        if stamp in seen:
            continue
        seen.add(stamp)
        t0 = first_nom.get(stamp)
        if t0 is None:
            unmatched += 1
            continue
        out.append(max(0.0, t - t0))
    return out, unmatched


def periods(times: Sequence[float]) -> List[float]:
    """기록 시각 열 → 연속 간격 열(정렬 후)."""
    ts = sorted(times)
    return [b - a for a, b in zip(ts, ts[1:])]


def state_input_delays(
    arrival_s: Sequence[float],
    source_s: Sequence[float],
    base_percentile: float = 10.0,
    max_dev_s: float = 30.0,
) -> Tuple[List[float], int]:
    """위치 표본의 (기록 시각, PX4 시각) → 추가 전달 지연 열 [s]과 뺀 표본 수.

    ``기록 시각 − PX4 시각`` 에서 그 시행의 ``base_percentile`` 값을 뺀다(두 시계의 상수 오프셋 제거, 음수는 0).
    중앙값에서 ``max_dev_s`` 넘게 벗어난 표본(다른 시계 원천·PX4 시각 0 근처 메시지)은 지연이 아니므로 빼고 센다."""
    if len(arrival_s) != len(source_s):
        raise ValueError(f'기록 시각 {len(arrival_s)} 개와 PX4 시각 {len(source_s)} 개가 다르다')
    raw = [a - s for a, s in zip(arrival_s, source_s)]
    if not raw:
        return [], 0
    med = percentile(raw, 50)
    kept = [x for x in raw if abs(x - med) <= max_dev_s]
    base = percentile(kept, base_percentile)
    return [max(0.0, x - base) for x in kept], len(raw) - len(kept)
