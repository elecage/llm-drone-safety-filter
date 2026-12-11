"""합성 신뢰도 프로파일 — 시나리오 해석·재생 시작 판정·기록 대조 (ROS 의존 없음).

publisher_node(재생)와 eval_runner.bag_integrity(기록 대조)가 같은 정의를 쓰도록 순수 함수로 둔다.

재생 시작 결함 (ADR-0051 "합성 신뢰도 재생 결함", 2026-11-07): 시행 노드는 ``use_sim_time=True`` 라
노드 생성 시점에는 ``/clock`` 을 아직 받지 않아 ``get_clock().now()`` 가 0 이다. 종전 publisher_node 는
이 0 을 재생 기준 시각으로 잡아 첫 타이머에서 경과 시간이 현재 시뮬 시각(약 1.8e9 s)이 됐고, 시나리오를
건너뛰어 최종값을 한 번만 발행한 뒤 끝났다. 추정기가 그 한 메시지를 놓치면 기본값 1 에 머물렀다.
``playback_ready`` 는 시계가 유효하고(0 초과) 소비 노드(추정기)가 구독한 뒤에만 재생을 시작하게 한다.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, List, Optional, Sequence, Tuple, Union

import yaml

SEGMENT_TYPES = ('constant', 'ramp', 'step', 'stall')


@dataclass
class Segment:
    duration_s: float
    type: str  # 'constant' | 'ramp' | 'step' | 'stall'
    value: float = 0.0       # constant·step에서 사용
    val_from: float = 0.0    # ramp 시작
    val_to: float = 0.0      # ramp 끝
    note: str = ''
    # stall: 구간 동안 *발행 자체를 억제* — LLM 지연 급증/무응답 모사(ADR-0050 D3,
    # RQ3 지연 독립성). 이때 tier1 은 마지막 유효 신뢰도로 매 주기 동작해야 한다.


@dataclass
class Scenario:
    name: str
    description: str
    publish_rate_hz: float
    finish_hover_s: float
    segments: List[Segment]

    @property
    def segments_end_s(self) -> float:
        return sum(s.duration_s for s in self.segments)

    @property
    def session_end_s(self) -> float:
        return self.segments_end_s + self.finish_hover_s

    def segment_starts_s(self) -> List[float]:
        out, acc = [], 0.0
        for s in self.segments:
            out.append(acc)
            acc += s.duration_s
        return out


def clamp01(x: float) -> float:
    return max(0.0, min(1.0, x))


def load_scenario(path: Path) -> Scenario:
    with Path(path).open('r', encoding='utf-8') as f:
        data = yaml.safe_load(f)
    segments = []
    for s in data.get('segments', []):
        stype = str(s.get('type', 'constant')).lower()
        if stype not in SEGMENT_TYPES:
            raise ValueError(
                f'segment.type 무효: "{stype}" (constant|ramp|step|stall만 허용)'
            )
        common = dict(
            duration_s=float(s['duration_s']),
            type=stype,
            note=str(s.get('note', '')),
        )
        if stype == 'ramp':
            if 'from' not in s or 'to' not in s:
                raise ValueError(f'ramp segment에 from·to 필수: {s}')
            segments.append(Segment(
                **common,
                val_from=clamp01(float(s['from'])),
                val_to=clamp01(float(s['to'])),
            ))
        elif stype == 'stall':
            # 발행 억제 구간 — value 불필요(무발행).
            segments.append(Segment(**common))
        else:
            if 'value' not in s:
                raise ValueError(f'{stype} segment에 value 필수: {s}')
            segments.append(Segment(**common, value=clamp01(float(s['value']))))
    return Scenario(
        name=str(data.get('name', Path(path).stem)),
        description=str(data.get('description', '')),
        publish_rate_hz=float(data.get('publish_rate_hz', 10.0)),
        finish_hover_s=float(data.get('finish_hover_s', 2.0)),
        segments=segments,
    )


def scenario_path(name: str) -> Path:
    """프로파일 이름 → YAML 경로. 설치본(ament share)을 먼저, 없으면 소스 트리를 본다."""
    fname = name if name.endswith('.yaml') else f'{name}.yaml'
    try:
        from ament_index_python.packages import get_package_share_directory
        p = Path(get_package_share_directory('intent_confidence')) / 'scenarios' / fname
        if p.exists():
            return p
    except Exception:  # noqa: BLE001 — ament 부재(호스트 시험)·패키지 미설치
        pass
    return Path(__file__).resolve().parents[1] / 'scenarios' / fname


def segment_index_at(scenario: Scenario, elapsed_s: float) -> int:
    idx = 0
    for i, start_s in enumerate(scenario.segment_starts_s()):
        if elapsed_s >= start_s:
            idx = i
        else:
            break
    return idx


def final_value(scenario: Scenario) -> float:
    """마지막 non-stall segment 의 종료 값 (stall 로 끝나면 직전 값으로 hold)."""
    for seg in reversed(scenario.segments):
        if seg.type == 'stall':
            continue
        if seg.type == 'ramp':
            return clamp01(seg.val_to)
        return clamp01(seg.value)
    return 1.0


def value_at(scenario: Scenario, elapsed_s: float) -> Optional[float]:
    """재생 시작 뒤 ``elapsed_s`` 의 c. stall 구간은 None(발행 억제), finish_hover 는 최종값 hold."""
    if elapsed_s >= scenario.segments_end_s:
        return final_value(scenario)
    idx = segment_index_at(scenario, elapsed_s)
    seg = scenario.segments[idx]
    if seg.type == 'stall':
        return None
    if seg.type in ('constant', 'step'):
        return clamp01(seg.value)
    frac = (elapsed_s - scenario.segment_starts_s()[idx]) / max(seg.duration_s, 1e-9)
    frac = max(0.0, min(1.0, frac))
    return clamp01(seg.val_from + frac * (seg.val_to - seg.val_from))


def playback_ready(now_ns: int, subscriber_nodes: Iterable[str], wait_for: Union[str, Sequence[str]]) -> Tuple[bool, str]:
    """재생을 시작해도 되는가. (준비 여부, 대기 사유).

    - 시계가 아직 유효하지 않으면(``now_ns`` ≤ 0 — ``use_sim_time`` 에서 ``/clock`` 수신 전) 대기.
    - ``wait_for`` 의 노드(쉼표로 구분한 이름 또는 목록)가 모두 출력 토픽을 구독한 뒤에 시작한다. 추정기는 첫
      메시지 유실 방지, bag 기록기는 재생 전 구간을 기록에 남기기 위해서다(태그 8 스모크 — 기록기가 늦게 붙어
      첫 0.8 s 가 빠졌다). 빈 값이면 기다리지 않는다.
    """
    if now_ns <= 0:
        return False, 'clock'
    names = {n.lstrip('/').split('/')[-1] for n in subscriber_nodes}
    for want in _node_list(wait_for):
        if want not in names:
            return False, want
    return True, ''


def _node_list(wait_for: Union[str, Sequence[str]]) -> List[str]:
    items = wait_for.split(',') if isinstance(wait_for, str) else list(wait_for)
    return [w.strip().lstrip('/').split('/')[-1] for w in items if w and w.strip()]


# ---------------------------------------------------------------- 기록 대조 (bag 무결성)

BOUNDARY_GUARD_S = 0.25   # segment 경계 앞뒤 이 시간 안의 표본은 값 대조에서 뺀다(발행·기록 지연).
MIN_MATCH_FRACTION = 0.95  # 경계 밖 표본 중 값이 맞아야 하는 비율.
MIN_COVERAGE = 0.9        # 마지막 표본이 segment 끝 시각의 이 비율 이상이어야 끝까지 재생된 것으로 본다.
STALL_GAP_FRACTION = 0.8  # stall segment 마다 이 비율 이상 길이의 발행 공백이 있어야 한다.
VALUE_TOL = 1e-3
RAMP_TOL = 0.03
ANCHOR_SEARCH_S = 2.0      # 첫 기록 표본 앞 이 시간 안에서 재생 시작 시각을 찾는다(기록기 구독 지연).
ANCHOR_STEP_S = 0.05


def _by_time(sample: Tuple[float, float]) -> float:
    """정렬 키 — 시각만. 같은 시각 표본은 받은 순서를 유지한다(안정 정렬). 기록기가 늦게 붙으면 /clock 으로
    맞춘 시각이 같은 표본이 생기는데, (시각, 값) 으로 정렬하면 값이 작은 쪽이 앞에 와 변화율 제한 출력의
    순서가 뒤집힌다(태그 8 셀 S rmin0.6 c_constant_mid 오탐 — 0.81·0.71 이 같은 시각)."""
    return sample[0]


def best_anchor(scenario: Scenario, samples: Sequence[Tuple[float, float]]) -> Tuple[Optional[float], List[str]]:
    """재생 시작 시각과 그때의 위반 사유. 첫 표본 시각에서 ``ANCHOR_SEARCH_S`` 이내 앞쪽까지 찾아 위반이 가장
    적은 값을 쓴다(같으면 첫 표본에 가까운 값). 기록기가 재생보다 늦게 붙으면 첫 표본이 재생 시작보다 뒤다."""
    if not samples:
        return None, ['합성 신뢰도 원시 토픽 표본 0 — 프로파일이 재생되지 않음']
    samples = sorted(samples, key=_by_time)
    best_t0, best = None, None
    for k in range(int(round(ANCHOR_SEARCH_S / ANCHOR_STEP_S)) + 1):
        t0 = samples[0][0] - k * ANCHOR_STEP_S
        r = _conformance_at(scenario, samples, t0)
        if best is None or len(r) < len(best):
            best_t0, best = t0, r
        if not best:
            break
    return best_t0, best or []


def raw_conformance(scenario: Scenario, samples: Sequence[Tuple[float, float]]) -> List[str]:
    """기록된 원시 c 표본 [(시뮬 시각 s, 값)] 이 프로파일을 시각대로 따랐는가 → 위반 사유 목록."""
    return best_anchor(scenario, samples)[1]


def _conformance_at(scenario: Scenario, samples: Sequence[Tuple[float, float]], t0: float) -> List[str]:
    out: List[str] = []
    last_el = samples[-1][0] - t0
    if last_el < MIN_COVERAGE * scenario.segments_end_s:
        out.append(f'재생이 {last_el:.1f} s 에서 끝남 — 프로파일 길이 {scenario.segments_end_s:.1f} s 의 '
                   f'{MIN_COVERAGE:.0%} 미만')
    starts = scenario.segment_starts_s()
    bounds = starts + [scenario.segments_end_s]
    checked = matched = 0
    for t, v in samples:
        el = t - t0
        if el >= scenario.segments_end_s + BOUNDARY_GUARD_S:
            exp = final_value(scenario)
        elif any(abs(el - b) < BOUNDARY_GUARD_S for b in bounds):
            continue
        else:
            exp = value_at(scenario, el)
        checked += 1
        if exp is None:  # stall 구간에 발행됨
            continue
        idx = segment_index_at(scenario, el)
        tol = RAMP_TOL if el < scenario.segments_end_s and scenario.segments[idx].type == 'ramp' else VALUE_TOL
        if abs(v - exp) <= tol:
            matched += 1
    if checked and matched / checked < MIN_MATCH_FRACTION:
        out.append(f'원시 c 값이 프로파일과 맞는 표본 {matched}/{checked} — {MIN_MATCH_FRACTION:.0%} 미만')
    times = [t - t0 for t, _ in samples]
    for i, seg in enumerate(scenario.segments):
        if seg.type != 'stall':
            continue
        s0, s1 = starts[i], starts[i] + seg.duration_s
        inside = [e for e in times if s0 + BOUNDARY_GUARD_S < e < s1 - BOUNDARY_GUARD_S]
        gap = max((b - a for a, b in zip(times, times[1:]) if b > s0 and a < s1), default=0.0)
        if inside or gap < STALL_GAP_FRACTION * seg.duration_s:
            out.append(f'발행 정지 구간 {i + 1}({s0:.0f}–{s1:.0f} s)에 공백 {gap:.1f} s · 표본 {len(inside)} — '
                       f'정지가 재생되지 않음')
    return out


TRACK_TOL = 0.05          # 추정기 출력이 목표를 넘거나 출발값 반대쪽으로 벗어나도 되는 폭.
MIN_PROGRESS = 0.2        # 구간 안에 목표에 닿지 못했으면 적어도 이만큼은 목표 쪽으로 움직여야 한다.
TRACK_LAG_S = 0.15        # 원시 c 에서 추정기 출력까지의 지연 여유(추정기 주기 0.1 s).
TRACK_TRIM_S = 0.1        # 구간 끝 직전 이 시간 안의 표본은 다음 구간 쪽으로 이미 움직였을 수 있어 뺀다.


MIN_SPAN_S = 1.0          # 묶음 최소 길이 — 판정 창(앞 0.15 s · 뒤 0.1 s 를 뺀 0.75 s)에 표본(10 Hz)이 둘 이상 들고, 느린 변화율(0.333/s)로도 MIN_PROGRESS 0.2 를 움직일 수 있는 길이.


def _tracking_spans(scenario: Scenario) -> List[Tuple[float, float, Optional[float], str, Tuple[float, ...]]]:
    """판정 구간 [(시작, 끝, 목표, 종류, 중간 목표들)] — MIN_SPAN_S 보다 짧은 연속 구간은 묶는다(2026-12-02).

    본 수집 궤적을 옮긴 프로파일(셀 E 무작위 대응 shuf_NN)은 신뢰도가 오르는 순간을 0.1–0.2 s 구간으로 쪼갠다.
    구간마다 앞 TRACK_LAG_S · 뒤 TRACK_TRIM_S 를 빼면 창이 비어 "표본 0" 이 되고(셀 E 스모크 12 회 incomplete),
    변화율 제한기는 0.1 s 계단을 하나하나 따라갈 수도 없다. 그래서 짧은 구간을 길이가 MIN_SPAN_S 이상이 될 때까지
    다음 구간과 묶고, 묶음의 목표는 마지막 구간 값, 허용 범위는 출발값 · 중간 목표 · 목표를 모두 덮게 한다.
    발행 정지(stall) 구간은 묶지 않는다(유지 판정이 따로 있다). 끝에 남은 짧은 묶음은 앞 판정 구간에 붙인다.
    """
    out: List[Tuple[float, float, Optional[float], str, Tuple[float, ...]]] = []
    grp: List[Tuple[float, float, float]] = []  # (시작, 끝, 목표)

    def close():
        if not grp:
            return
        out.append((grp[0][0], grp[-1][1], grp[-1][2], 'merged' if len(grp) > 1 else 'single',
                    tuple(g[2] for g in grp[:-1])))
        grp.clear()

    for st, seg in zip(scenario.segment_starts_s(), scenario.segments):
        if seg.type == 'stall':
            close()
            out.append((st, st + seg.duration_s, None, 'stall', ()))
            continue
        tgt = seg.val_to if seg.type == 'ramp' else seg.value
        grp.append((st, st + seg.duration_s, tgt))
        if grp[-1][1] - grp[0][0] >= MIN_SPAN_S:
            close()
    if grp:
        if out and out[-1][3] != 'stall':
            s0, _, tgt0, _, mids = out.pop()
            out.append((s0, grp[-1][1], grp[-1][2], 'merged', mids + (tgt0,) + tuple(g[2] for g in grp[:-1])))
            grp.clear()
        else:
            close()
    return out


def tracking_check(scenario: Scenario, t0: Optional[float],
                   c_samples: Sequence[Tuple[float, float]]) -> List[str]:
    """추정기 출력(변화율 제한 뒤 c̃) [(시뮬 시각 s, 값)] 이 구간마다 프로파일을 따라 움직였는가 (Codex 리뷰 #582).

    변화율 제한기의 출력은 목표를 넘지 않고 단조롭게 다가간다. 그래서 변화율 값과 무관하게 구간마다
    (1) 모든 표본이 구간 시작 값과 목표 사이(± ``TRACK_TOL``)에 있고, (2) 구간 끝에 목표에 닿았거나
    ``MIN_PROGRESS`` 이상 다가갔는지를 본다. 발행 정지 구간은 시작 값을 유지해야 한다. 최솟값 하나만 보면
    진동 프로파일에서 0 에 멈춘 출력도 통과하던 틈을 막는다.
    """
    if t0 is None:
        return []  # 원시 재생 자체가 실패 — raw_conformance 가 이미 사유를 낸다
    pts = sorted(((t - t0, v) for t, v in c_samples), key=_by_time)
    if not pts:
        return ['추정기 출력 표본 0 — 신뢰도 반영 확인 불가']
    spans = _tracking_spans(scenario)
    bad: List[str] = []
    for i, (s0, s1, tgt, kind, mids) in enumerate(spans):
        before = [v for e, v in pts if e < s0 + TRACK_LAG_S]
        win = [v for e, v in pts if s0 + TRACK_LAG_S <= e <= s1 - TRACK_TRIM_S]
        if len(win) < 2:
            bad.append(f'구간 {i + 1}: 추정기 출력 표본 {len(win)}')
            continue
        a = before[-1] if before else win[0]
        b = win[-1]
        if tgt is None:  # 발행 정지 — 마지막 값 유지
            if any(abs(v - a) > TRACK_TOL for v in win):
                bad.append(f'구간 {i + 1}(정지): 출력이 {a:.2f} 를 유지하지 않음')
            continue
        lo, hi = min(a, tgt, *mids) - TRACK_TOL, max(a, tgt, *mids) + TRACK_TOL
        if any(v < lo or v > hi for v in win):
            bad.append(f'구간 {i + 1}: 출력이 {a:.2f}→{tgt:.2f} 범위를 벗어남')
            continue
        if kind == 'merged':
            # 묶음 안에서도 원시값이 단계적으로 바뀌므로, 창 끝 출력이 반영할 수 있는 원시값(창 끝 − 지연)을 기준으로 본다.
            ref = value_at(scenario, s1 - TRACK_TRIM_S - TRACK_LAG_S)
            tgt = tgt if ref is None else ref
        need = abs(a - tgt) - TRACK_TOL
        if need > 0 and abs(b - tgt) > TRACK_TOL and abs(a - tgt) - abs(b - tgt) < min(MIN_PROGRESS, need):
            bad.append(f'구간 {i + 1}: 출력이 {a:.2f}→{b:.2f}, 목표 {tgt:.2f} 쪽으로 움직이지 않음')
    if bad:
        more = f' 외 {len(bad) - 3} 구간' if len(bad) > 3 else ''
        return ['추정기 출력이 프로파일을 따르지 않음 — ' + '; '.join(bad[:3]) + more
                + ' (합성 신뢰도가 필터에 반영되지 않음)']
    return []


MIN_RTF = 0.8             # 시행 시간 예산이 가정하는 최저 시뮬 실시간 비율.
READINESS_BUDGET_S = 5.0  # 재생 대기(시계·구독)와 기동 여유.


def required_episode_timeout_s(scenario: Scenario, base_s: float) -> float:
    """시행 시간 제한(벽시계) — 프로파일 전 구간이 재생·기록되도록 (Codex 리뷰 #582).

    runner 의 종료 타이머는 벽시계라, 시뮬이 실시간보다 느리면 긴 프로파일(c_oscillate 60 s)이 끝까지
    재생되기 전에 시행이 끝나 무결성 판정(끝까지 재생)에 영구히 걸린다.
    """
    return max(float(base_s), scenario.session_end_s / MIN_RTF + READINESS_BUDGET_S)
