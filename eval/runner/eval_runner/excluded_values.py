"""시각 무결성 미달로 제외된 시행의 결과값 — ESM 데이터 처리 절 표 (ADR-0051 D9 결정 3).

제외 시행도 결과값($V$, $V_\\text{floor}$)과 함께 ESM 에 싣는다(하한 침범 시행 포함, 선별 제외 의심 방지). 그런데 이
시행들은 컨테이너 시계가 거꾸로 가는 구간이 있어 기록 시각 기준의 지표 경로(`clamp_monotonic`)가
`TimestampReversalError` 로 멈춘다. 위치 메시지에는 비행 제어기(PX4)가 찍은 시각이 따로 있고, 정지 구간은 PX4
시각이 약 2 s 어긋난 두 흐름이 섞인 것이다(bag_scan). 그래서 위치 표본을 **PX4 시각으로 다시 정렬**해 같은 정의로
다시 계산한다.

- $V_\\text{floor}$: $\\lVert p - p_\\text{user} \\rVert - r_\\text{min}$ 이 음수인 시간 비율(`safety.safety_violation_rate`,
  left-rectangle). 기록 시각 경로와 같은 정의, 시각만 PX4 시각.
- 선언 반경 기준 $V$: 반경이 상수인 baseline(B0·B1b = $r_\\text{max}$, B1a = $r_\\text{min}$ — `bag_pipeline.
  build_r_series_for_baseline` 과 같음)만 계산한다. 신뢰도 변조 baseline(B2·B3·B4)은 반경 시계열이 컨테이너
  시계 기준이라 정지 구간에서 PX4 시각과 맞출 수 없어 계산하지 않는다(빈칸 + 사유).
- 최근접 거리·$r_\\text{min}$ 아래 최대 침투 깊이: 시각과 무관한 기하량.
- 사용자 교란 시행(`__u-`, 움직이는 사용자)은 사용자 위치도 컨테이너 시계 기준이라 계산하지 않는다.

대상 선정(`select_excluded`)은 세 종류다.
1. `superseded` — 재실행·건너뜀 전에 보관한 이전 시도(`<run>/_superseded/<backbone>/<trial_id>__<UTC>/`,
   `trial_meta.archive_previous_attempt`).
2. `incomplete_timing` — 현재 자리에 남은 시각 무결성 미달 미완료(재실행해도 다시 걸린 시행 등).
3. `complete_flagged` — 시행 직후 판정 도입 이전 run(투고본)에서 complete 로 기록됐지만 시각 판정에 걸리는 시행.
   bag 을 읽어야 하므로 `scan_complete=True` 일 때만 본다.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterator, List, Optional, Sequence, Tuple

import yaml

from eval_metrics.safety import safety_violation_rate
from eval_metrics.schemas import TimeSeries
from eval_runner.timing_integrity import exclusion_verdict
from eval_runner.trial_meta import SUPERSEDED_DIRNAME

# archive_previous_attempt 가 붙이는 접미: __YYYYmmddTHHMMSSffffffZ
_STAMP_SUFFIX = re.compile(r'__\d{8}T\d{12}Z$')


def original_trial_id(dirname: str) -> str:
    """보관 디렉터리 이름 → 원래 시행 ID (보관 시각 접미 제거)."""
    return _STAMP_SUFFIX.sub('', dirname)


def declared_static_radius(baseline: str, r_min: float, r_max: float) -> Optional[float]:
    """반경이 상수인 baseline 의 선언 반경. 변조 baseline 은 None (bag_pipeline 의 r 계열과 같은 규칙)."""
    b = baseline.upper()
    if b in ('B0', 'B1B'):
        return r_max
    if b == 'B1A':
        return r_min
    return None


@dataclass(frozen=True)
class ExcludedValues:
    n_samples: int
    min_dist: Optional[float]
    pen_floor_max: Optional[float]   # max(0, r_min − 최근접 거리) [m]
    v_floor: Optional[float]         # PX4 시각 기준 시간 비율
    r_declared: Optional[float]
    v_declared: Optional[float]      # 상수 반경 baseline 만
    note: str = ''


def px4_time_values(
    px4_ts_s: Sequence[float],
    positions_enu: Sequence[Tuple[float, float, float]],
    user_position: Tuple[float, float, float],
    r_min: float,
    r_declared: Optional[float],
) -> ExcludedValues:
    """위치 표본(도착 순서)을 PX4 시각으로 정렬해 거리 기반 결과값을 다시 계산한다.

    같은 PX4 시각이 두 번 오면 첫 표본만 쓴다. 표본이 2 개 미만이거나 PX4 시각 구간이 0 이면 시간 비율은 빈칸.
    """
    if len(px4_ts_s) != len(positions_enu):
        raise ValueError(f'PX4 시각 {len(px4_ts_s)} 개와 위치 {len(positions_enu)} 개가 다르다')
    seen = set()
    pairs = []
    for t, p in sorted(zip(px4_ts_s, positions_enu), key=lambda x: x[0]):
        if t in seen:
            continue
        seen.add(t)
        pairs.append((t, p))
    if not pairs:
        return ExcludedValues(0, None, None, None, r_declared, None, '위치 표본 없음')
    ts = [t for t, _ in pairs]
    dist = [math.dist(p, user_position) for _, p in pairs]
    dmin = min(dist)
    pen = max(0.0, r_min - dmin)
    if len(ts) < 2 or ts[-1] <= ts[0]:
        return ExcludedValues(len(ts), dmin, pen, None, r_declared, None, 'PX4 시각 구간 부족')
    v_floor = safety_violation_rate(TimeSeries(timestamps=tuple(ts), values=tuple(d - r_min for d in dist)))
    v_decl = None
    if r_declared is not None:
        v_decl = safety_violation_rate(TimeSeries(timestamps=tuple(ts), values=tuple(d - r_declared for d in dist)))
    return ExcludedValues(len(ts), dmin, pen, v_floor, r_declared, v_decl)


@dataclass(frozen=True)
class Candidate:
    kind: str            # superseded | incomplete_timing | complete_flagged
    backbone: str
    trial_id: str        # 원래 시행 ID
    trial_dir: Path      # 실제 디렉터리(보관본이면 보관 경로)
    raw_meta: dict


def _load_raw(meta_yaml: Path) -> dict:
    try:
        raw = yaml.safe_load(meta_yaml.read_text(encoding='utf-8'))
    except (OSError, yaml.YAMLError):
        return {}
    return raw if isinstance(raw, dict) else {}


def iter_candidates(run_dir, scan_complete: bool = False) -> Iterator[Candidate]:
    """run 디렉터리에서 ESM 제외 표 후보를 낸다(종류·백본·원래 ID 순). complete 시행은 scan_complete 일 때만
    `complete_flagged` *후보* 로 낸다 — 실제 포함 여부는 bag 시각 판정 뒤 정한다(`select_excluded`)."""
    run_dir = Path(run_dir)
    sup = run_dir / SUPERSEDED_DIRNAME
    if sup.is_dir():
        for bb_dir in sorted(p for p in sup.iterdir() if p.is_dir()):
            for d in sorted(p for p in bb_dir.iterdir() if p.is_dir()):
                yield Candidate('superseded', bb_dir.name, original_trial_id(d.name), d,
                                _load_raw(d / 'trial_meta.yaml'))
    for bb_dir in sorted(p for p in run_dir.iterdir() if p.is_dir() and p.name != SUPERSEDED_DIRNAME):
        for d in sorted(p for p in bb_dir.iterdir() if (p / 'trial_meta.yaml').is_file()):
            raw = _load_raw(d / 'trial_meta.yaml')
            if str(raw.get('incomplete_reason', '')).startswith('timing'):
                yield Candidate('incomplete_timing', bb_dir.name, d.name, d, raw)
            elif scan_complete and raw.get('bag_status', 'complete') == 'complete':
                yield Candidate('complete_flagged', bb_dir.name, d.name, d, raw)


def excluded_row(
    cand: Candidate,
    run_name: str,
    read_fn: Callable,
    find_meta_fn: Callable,
    resolve_params_fn: Callable,
    judge_fn: Callable,
    load_meta_fn: Callable,
) -> Optional[dict]:
    """후보 → 표 한 행. `complete_flagged` 후보가 시각 판정을 통과하면 None(제외 대상 아님).

    의존 함수는 주입한다(rosbag2 없는 host 시험). bag 이 없거나(출발 점검 건너뜀 기록 등) 읽을 수 없거나,
    trial_meta 가 없거나 판독할 수 없으면(중단된 시도) 값 없이 사유를 적는다 — 조용히 빼지도, 추출 전체를 멈추지도
    않는다(Codex 리뷰 #552). `read_fn(bag_dir) -> (위치 ENU 목록, TimingSignals)` 는 지표 입력 검증(setpoint 수)을
    거치지 않아야 한다 — 게이트가 모두 거부한 B4 시행도 읽는다.
    """
    raw = cand.raw_meta
    parts = cand.trial_id.split('__')
    row = {
        'run': run_name, 'backbone': cand.backbone, 'kind': cand.kind, 'trial_id': cand.trial_id,
        'attempt_dir': cand.trial_dir.name if cand.kind == 'superseded' else '',
        'scenario': parts[0] if parts else '', 'baseline': parts[1] if len(parts) > 1 else '',
        'fault_class': parts[2] if len(parts) > 2 else '',
        'bag_status': raw.get('bag_status', ''), 'incomplete_reason': raw.get('incomplete_reason', ''),
        'timing_reasons': ';'.join(raw.get('timing_reasons', []) or []),
        'timing_details': ' | '.join(raw.get('timing_details', []) or []),
        'n_samples': '', 'min_dist': '', 'pen_floor_max': '', 'v_floor': '',
        'r_declared': '', 'v_declared': '', 'note': '',
    }
    meta_path = find_meta_fn(cand.trial_dir)
    if meta_path is None:
        row['note'] = 'bag 없음'
        return None if cand.kind == 'complete_flagged' else row
    try:
        meta = load_meta_fn(cand.trial_dir / 'trial_meta.yaml')
    except (OSError, ValueError, KeyError, TypeError) as e:
        row['note'] = f'trial_meta 없음 또는 판독 불가(중단된 시도로 보임): {type(e).__name__}'
        return row
    try:
        positions, timing = read_fn(meta_path.parent)
    except (RuntimeError, ValueError, OSError) as e:
        # complete 시행도 빼지 않는다 — 판정하지 못했다는 사실을 남긴다.
        row['note'] = f'bag 읽기 실패 — 시각 판정·재계산 불가: {e}'
        return row
    _, user_pos, r_min, r_max = resolve_params_fn(meta, cand.trial_id)
    # 경합 시행의 전달 지연은 제외 사유가 아니다(ADR-0051 D20 · T29 결정 (가)) — 제외 시행 표에 넣지 않는다.
    verdict = exclusion_verdict(judge_fn(timing, user_pos, r_min), cand.trial_id)
    if cand.kind == 'complete_flagged':
        if verdict.ok:
            return None
        row['timing_reasons'] = ';'.join(verdict.reasons)
        row['timing_details'] = ' | '.join(verdict.details)
    if '__u-' in cand.trial_id:
        row['note'] = '움직이는 사용자 — 사용자 위치가 컨테이너 시계 기준이라 재계산하지 않음'
        return row
    if timing is None or not timing.position_px4_ts_s:
        row['note'] = 'PX4 시각 신호 없음'
        return row
    vals = px4_time_values(timing.position_px4_ts_s, list(positions),
                           user_pos, r_min, declared_static_radius(meta.baseline, r_min, r_max))
    row.update(n_samples=vals.n_samples, min_dist=_r(vals.min_dist), pen_floor_max=_r(vals.pen_floor_max),
               v_floor=_r(vals.v_floor, 6), r_declared=_r(vals.r_declared), v_declared=_r(vals.v_declared, 6))
    notes = [vals.note] if vals.note else []
    if vals.r_declared is None:
        notes.append('신뢰도 변조 baseline — 선언 반경 V 는 반경 시계열이 컨테이너 시계 기준이라 재계산하지 않음')
    row['note'] = '; '.join(notes)
    return row


def _r(x: Optional[float], nd: int = 4):
    return '' if x is None else round(x, nd)


COLUMNS: List[str] = ['run', 'backbone', 'kind', 'canonical', 'trial_id', 'attempt_dir', 'scenario', 'baseline',
                      'fault_class',
                      'bag_status', 'incomplete_reason', 'timing_reasons', 'timing_details', 'n_samples',
                      'min_dist', 'pen_floor_max', 'v_floor', 'r_declared', 'v_declared', 'note']
