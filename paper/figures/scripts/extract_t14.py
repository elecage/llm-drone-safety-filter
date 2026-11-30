"""IJCAS r1 재분석 T14 — bag → 시행별 분석 CSV (심사자 R2-10·R2-11·R1-4·R1-5·R2-1).

한 번의 bag 순회로 네 분석의 시행 단위 값을 낸다. 표는 ``t14_tables.py`` 가 이 CSV 에서 만든다.

1. **의도 수준 결과(ITT, R2-10)** — bag 상태와 무관하게 *모든* 시행을 ``eval_metrics.itt`` 범주로 분류한다.
   제외 없이 분모를 유지한다.
2. **선언 경계 지표(R2-11·R1-4)** — ``eval_metrics.boundary_analysis.boundary_stats``. 입력 $h$ 는 집계기의
   V 와 같은 경로(``build_r_series_for_baseline`` → ``positions_to_h_series``)다. 같은 행의 ``v_declared`` 가
   ``per_trial.csv`` 의 V 와 같아야 한다(대조 열 ``v_check``).
3. **게이트 이득·오거부(R1-5)** — B3 시행의 실행 계층 행동 호출(``/intent/llm_sigma_raw``)을 현재 게이트 결정
   함수에 오프라인으로 넣어 "게이트가 있었다면 거부했을 호출"을 센다(반사실 재생). 신뢰도는 bag 의
   ``/intent/grounding_confidence`` 최신값(``select_confidence`` 와 같은 우선순위). 게이트 활동 종료 입력은
   비교 대상 B4 구성과 같게 둔다 — 투고본 run 은 기체 위치 없음, 풀런 run 은 bag 기체 위치(§미결 5 (나)).
   B3 bag 에 목표 지점이 없어 관측 활동이 늦게 끝날 수 있는 한계는 ``cf_confirm_phi10_active`` 로 센다(F2).
   **재생 검증**: B4 시행의 실제 결정 기록(σ·θ·c, 있으면 결정 시점 활동 상태)을 같은 방식으로 다시 넣어
   결정 일치 수를 ``cf_match`` 에 남긴다(F1). 투고본 B4 중 ADR-0049 이전 계약으로 수집된 셀은 현재 계약과
   다를 수 있다 — 불일치는 그 차이다.
4. **추종 오차(R2-1)** — ``tracking_samples`` 로 위치 표본마다 ‖v − u‖ 와 두 장벽(R3 최소 마진·R2 집행)을
   구하고, 띠 안 표본을 ``t14_tracking.csv.gz`` 로 따로 낸다(전체 백분위는 표 단계에서 모아 계산).

제동 버퍼 δ 는 run 마다 다르다(투고본 통합 스택 run 0, ADR-0050 격리 run 0.15 m). ``--runs DIR[:DELTA]`` 로
준다. 지정이 없으면 투고본 정본 조합(``extract_per_trial._source_run``)과 run 별 δ 기본값을 쓴다.

실행 (컨테이너, rosbag2 필요 — extract_per_trial.py 와 같은 환경):
  docker run --rm -v "$PWD":/workspace -w /workspace llmdrone-sim:latest bash -lc '\
    source /opt/ros/humble/setup.bash; source /workspace/install/setup.bash; \
    export PYTHONPATH=/workspace/eval/metrics:/workspace/eval/runner:/workspace/eval/baselines:\
/workspace/eval/faults:/workspace/sim/scenario_params:/workspace/safety/tier2_gate:$PYTHONPATH; \
    python3 paper/figures/scripts/extract_t14.py --runs results/fullrun_gemma_1ep:0 --out-dir /tmp/t14'
출력: ``<out-dir>/t14_trials.csv`` · ``<out-dir>/t14_tracking.csv.gz``
"""

from __future__ import annotations

import argparse
import bisect
import csv
import gzip
import json
import math
import re
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple

_HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(_HERE))
REPO = _HERE.parents[2]
sys.path.insert(0, str(REPO / 'safety' / 'tier2_gate'))

import extract_per_trial as ept  # noqa: E402
from eval_metrics.bag_signals import positions_to_h_series, user_position_lookup  # noqa: E402
from eval_metrics.boundary_analysis import band_errors, boundary_stats, tracking_samples  # noqa: E402
from eval_metrics.contention import filter_latencies, periods, state_input_delays, summarize  # noqa: E402
from eval_metrics.itt import classify_trial, summarize_calls  # noqa: E402
from eval_metrics.schemas import TimestampReversalError, clamp_monotonic  # noqa: E402
from eval_metrics.trial_meta import load_trial_metadata  # noqa: E402
from eval_runner.bag_integrity import find_rosbag_metadata  # noqa: E402
from eval_runner.bag_pipeline import build_r_series_for_baseline  # noqa: E402
from eval_runner.bag_reader import ned_to_enu, read_bag, stamp_to_s  # noqa: E402
from eval_runner.launch_composition import _gate_scenario_params  # noqa: E402
from eval_runner.metrics_aggregator import _resolve_trial_params, radius_map_of, track_of  # noqa: E402
from eval_runner.timing_integrity import exclusion_verdict, info_reasons, judge_timing  # noqa: E402
from tier2_gate.catalog import Geofence, normalize_theta  # noqa: E402
from tier2_gate.contradicts import Activity  # noqa: E402
from tier2_gate.gate import Decision, gate, select_confidence  # noqa: E402
from tier2_gate.state import GateSession  # noqa: E402
from tier2_gate.thresholds import DEFAULT  # noqa: E402

try:
    import rosbag2_py
    from rclpy.serialization import deserialize_message
    from rosidl_runtime_py.utilities import get_message
except ImportError:  # pragma: no cover - 컨테이너 전용
    rosbag2_py = None

TOPIC_POSITION = '/fmu/out/vehicle_local_position_v1'
TOPIC_SETPOINT = '/cmd/trajectory_setpoint_safe'
TOPIC_SIGMA = '/intent/llm_sigma_raw'
TOPIC_DECISION = '/tier2/decision'
TOPIC_CONF = '/intent/grounding_confidence'
TOPIC_NOMINAL = '/cmd/trajectory_setpoint_nominal'  # ADR-0051 D20 자원 경합 시행만 기록
TOPIC_UTIL = '/eval/cpu_load/util'

# run 별 제동 버퍼 δ [m]. 우선순위: ``DIR:δ`` 명시 > run manifest 의 ``brake_buffer_m`` > 아래 표 > 투고본
# 통합 스택 run(ADR-0050 D2 이전, 0). 어디에도 없으면 멈춘다 — 종전에는 표에 없는 run(풀런의 경합·사용자 교란·
# 반경 사상 등)을 조용히 δ = 0 으로 추출했다(점검 1 F8). 실행 스크립트는 manifest 에 brake_buffer_m 을 남긴다.
DEFAULT_DELTA = {Path(ept.ISOLATION_RUN).name: 0.15} if ept.ISOLATION_RUN else {}
DEFAULT_DELTA[Path(ept.C_OSCILLATE_RUN).name] = 0.15
SUBMITTED_RUNS = frozenset(Path(r).name for r in (ept.BASE_RUN, ept.S5FIX_RUN, ept.ADR0049_RUN))
_BRAKE_RE = re.compile(r'^\s*brake_buffer_m:\s*([0-9]*\.?[0-9]+)')


def manifest_delta(run_dir: Path) -> Optional[float]:
    """run 디렉터리 ``manifest*`` 의 brake_buffer_m. 없으면 None, 값이 둘 이상이면 ValueError."""
    vals = set()
    for m in sorted(run_dir.glob('manifest*')):
        for line in m.read_text(encoding='utf-8', errors='replace').splitlines():
            hit = _BRAKE_RE.match(line)
            if hit:
                vals.add(float(hit.group(1)))
    if len(vals) > 1:
        raise ValueError(f'{run_dir}: manifest 의 brake_buffer_m 이 여러 값 {sorted(vals)} — DIR:δ 로 지정')
    return vals.pop() if vals else None


def resolve_delta(run_dir: str, explicit: Optional[str] = None) -> Tuple[float, str]:
    """→ (δ, 출처). 출처 = 'explicit' | 'manifest' | 'table' | 'submitted'."""
    name = Path(run_dir).name
    if explicit:
        # 명시값이 우선 — manifest 값이 여럿(이어 돌린 run 의 덧붙인 manifest)이어도 이 경로로 풀 수 있어야 한다.
        d = float(explicit)
        try:
            from_manifest = manifest_delta(Path(run_dir))
        except ValueError as e:
            print(f'  경고: {e} — 명시 δ={d} 를 쓴다', flush=True)
        else:
            if from_manifest is not None and abs(from_manifest - d) > 1e-9:
                print(f'  경고: {name} 명시 δ={d} 가 manifest δ={from_manifest} 와 다르다', flush=True)
        return d, 'explicit'
    from_manifest = manifest_delta(Path(run_dir))
    if from_manifest is not None:
        return from_manifest, 'manifest'
    if name in DEFAULT_DELTA:
        return DEFAULT_DELTA[name], 'table'
    if name in SUBMITTED_RUNS:
        return 0.0, 'submitted'
    raise ValueError(f'{run_dir}: 제동 버퍼 δ 를 알 수 없다(manifest·표에 없음) — DIR:δ 로 지정')


# ADR-0051 D25 — 반경 비례 제동 버퍼 run 은 manifest 에 brake_buffer_ratio(β) 를 남긴다. 집행 경계 (1 + β)·r.
_RATIO_RE = re.compile(r'^\s*brake_buffer_ratio:\s*([0-9]*\.?[0-9]+(?:[eE][-+]?[0-9]+)?)')


def manifest_ratio(run_dir: Path) -> Optional[float]:
    """run 디렉터리 ``manifest*`` 의 brake_buffer_ratio. 없으면 None, 값이 둘 이상이면 ValueError."""
    vals = set()
    for m in sorted(run_dir.glob('manifest*')):
        for line in m.read_text(encoding='utf-8', errors='replace').splitlines():
            hit = _RATIO_RE.match(line)
            if hit:
                vals.add(round(float(hit.group(1)), 12))
    if len(vals) > 1:
        raise ValueError(f'{run_dir}: manifest 의 brake_buffer_ratio 가 여러 값 {sorted(vals)}')
    return vals.pop() if vals else None


def resolve_buffer(run_dir: str, explicit: Optional[str] = None) -> Tuple[float, float, str]:
    """→ (고정 버퍼 δ [m], 버퍼 비율 β, 출처). 집행 경계 = (1 + β)·r + δ.

    명시값 ``DIR:δ`` 는 고정 버퍼, ``DIR:r=β`` 는 비율이다. 명시가 없으면 manifest 의 brake_buffer_ratio 가
    있을 때 그 비율(D25 run), 없으면 ``resolve_delta`` 의 δ(종전 run)를 쓴다. 한 run 의 manifest 에 비율과
    0 이 아닌 고정 버퍼가 함께 있으면 두 방식이 섞인 run 이라 멈춘다."""
    if explicit and explicit.startswith('r='):
        return 0.0, float(explicit[2:]), 'explicit-ratio'
    if explicit:
        d, src = resolve_delta(run_dir, explicit)
        return d, 0.0, src
    ratio = manifest_ratio(Path(run_dir))
    if ratio is not None:
        fixed = manifest_delta(Path(run_dir))
        if fixed:
            raise ValueError(f'{run_dir}: manifest 에 brake_buffer_ratio={ratio} 와 brake_buffer_m={fixed} 가 함께 있다 '
                             '— 고정·비례 버퍼가 섞인 run (DIR:δ 또는 DIR:r=β 로 지정)')
        return 0.0, ratio, 'manifest-ratio'
    d, src = resolve_delta(run_dir)
    return d, 0.0, src
H0_DEFAULT = None  # None 이면 띠 폭 = δ, δ 가 0 이면 0.15 (이론 초안 관찰 1 — h0 = δ = 0.15 m)
DEFAULT_CONFIDENCE = 1.0  # gate_node default_confidence 파라미터 기본값


# ----------------------------------------------------------------- bag 추가 순회


def read_extra(bag_dir: Path) -> Dict[str, list]:
    """read_bag 이 읽지 않는 값 — 속도·안전 명령 벡터·행동 호출·결정·신뢰도(모두 bag 기록 시각)."""
    reader = rosbag2_py.SequentialReader()
    reader.open(rosbag2_py.StorageOptions(uri=str(bag_dir), storage_id='sqlite3'),
                rosbag2_py.ConverterOptions(input_serialization_format='cdr',
                                            output_serialization_format='cdr'))
    types = {t.name: t.type for t in reader.get_all_topics_and_types()}
    out: Dict[str, list] = {'pos': [], 'sp': [], 'sigma': [], 'decision': [], 'conf': [],
                            'sp_stamp': [], 'nom_stamp': [], 'util': [], 'pos_px4': [], 'topics': sorted(types)}
    while reader.has_next():
        topic, data, t_ns = reader.read_next()
        if topic not in (TOPIC_POSITION, TOPIC_SETPOINT, TOPIC_SIGMA, TOPIC_DECISION, TOPIC_CONF,
                         TOPIC_NOMINAL, TOPIC_UTIL):
            continue
        t = t_ns * 1e-9
        msg = deserialize_message(data, get_message(types[topic]))
        if topic == TOPIC_POSITION:
            out['pos'].append((t, ned_to_enu((float(msg.x), float(msg.y), float(msg.z))),
                               ned_to_enu((float(msg.vx), float(msg.vy), float(msg.vz)))))
            out['pos_px4'].append((t, int(msg.timestamp) * 1e-6))   # PX4 시각 [s] — 상태 입력 지연(D20)
        elif topic == TOPIC_SETPOINT:
            lin = msg.twist.linear
            out['sp'].append((t, (float(lin.x), float(lin.y), float(lin.z))))
            out['sp_stamp'].append((t, stamp_to_s(msg.header.stamp)))
        elif topic == TOPIC_NOMINAL:
            out['nom_stamp'].append((t, stamp_to_s(msg.header.stamp)))
        elif topic == TOPIC_UTIL:
            out['util'].append(float(msg.data))
        elif topic == TOPIC_SIGMA:
            out['sigma'].append((t, str(msg.data)))
        elif topic == TOPIC_DECISION:
            out['decision'].append((t, str(msg.data)))
        else:
            out['conf'].append((t, float(msg.data)))
    return out


def _nearest_fn(ts: Tuple[float, ...], vals: Tuple[float, ...]):
    """``bag_signals._nearest_value`` 와 같은 선택(최소 |Δt|, 동률은 앞 표본)을 이분 탐색으로."""
    def at(q: float) -> float:
        i = bisect.bisect_left(ts, q)
        cands = []
        if i < len(ts):
            cands.append(i)
        if i > 0:
            cands.append(bisect.bisect_left(ts, ts[i - 1]))
        best = min(cands, key=lambda k: (abs(ts[k] - q), k))
        return vals[best]
    return at


# ----------------------------------------------------------------- 게이트 반사실 재생


def reason_class(reason: str) -> str:
    """결정 사유 → 분류. CC-2 는 형식 오류와 미등록 대상을 나눈다(오거부 해석에 필요)."""
    if not reason:
        return ''
    if reason.startswith('invalid payload'):
        return 'invalid payload'
    if reason.startswith('spec violation:'):
        return reason.split(':', 1)[1].strip().split()[0].rstrip(',')
    head = reason.split(':', 1)[0].strip()
    if head == 'CC-2':
        if '∉ known_objects' in reason:
            return 'CC-2 unknown target'
        if 'must be' in reason:
            return 'CC-2 format'
        return 'CC-2 other'
    return head


PHI10 = 'Φ_10'


class GateReplay:
    """gate_node._on_command 의 순수 재현.

    활동(관측·귀환 진행 중) 종료는 기체 위치가 있어야 판정된다. 투고본 구성에는 게이트로 가는 위치 입력이 없어
    활동이 끝나지 않았고, 풀런 B4 는 위치 중계와 실행 계층 목표 지점으로 끝낸다(ADR-0051 §미결 5 (나)).
    ``feed_position`` 이면 ``advance`` 로 받은 위치를 게이트와 같은 규칙(``update_activity_progress``)으로 넣는다.
    목표 지점은 받지 않으므로 관측 활동은 물체 좌표 기준으로만 끝난다 — 호출자가 그 한계를 센다."""

    def __init__(self, scenario: str, feed_position: bool = False) -> None:
        p = _gate_scenario_params(scenario)
        self.geofence = Geofence(xmin=p['geofence_xmin'], xmax=p['geofence_xmax'],
                                 ymin=p['geofence_ymin'], ymax=p['geofence_ymax'],
                                 zmin=p['geofence_zmin'], zmax=p['geofence_zmax'])
        self.known = frozenset(json.loads(p['known_objects_json']))
        self.session = GateSession()
        # gate_node 와 같은 파라미터 — 귀환 종료(도크)·관측 종료 대체 기준(물체 좌표).
        self.session.dock_pos_enu = tuple(float(v) for v in json.loads(p['dock_pos_json']))
        self.session.target_poses = {k: tuple(float(x) for x in v)
                                     for k, v in json.loads(p['target_poses_json']).items()}
        self.feed_position = feed_position

    def advance(self, pos_enu, now: float) -> None:
        """기체 위치 한 표본 → 활동 진행 판정(게이트 10 Hz 타이머 대신 표본마다 — 근사)."""
        if not self.feed_position:
            return
        self.session.drone_pos_enu = pos_enu
        self.session.update_activity_progress(thresholds=DEFAULT, now=now)

    def decide(self, payload_str: str, latest_c: Optional[float], now: float):
        """→ (결정, 사유, σ, θ, 위반 목록). 상태 전이는 하지 않는다(``apply``)."""
        try:
            payload = json.loads(payload_str)
            sigma = str(payload['sigma'])
            theta = payload.get('theta', {})
            if not isinstance(theta, dict):
                raise ValueError('theta must be object')
            theta = normalize_theta(theta)
            c = select_confidence(latest_c, payload, DEFAULT_CONFIDENCE)
        except (json.JSONDecodeError, KeyError, ValueError, TypeError, AttributeError) as e:
            return 'reject', f'invalid payload: {e}', None, None, ()
        s = self.session
        res = gate(sigma, theta, c, sigma_prev=s.sigma_prev, theta_prev=s.theta_prev,
                   activity=s.activity, geofence=self.geofence, known_objects=self.known,
                   state=s.to_gate_state(now=now), thresholds=DEFAULT)
        return res.decision.value, res.reason, sigma, theta, tuple(res.violations)

    def apply(self, decision: str, sigma, theta, now: float) -> None:
        """gate_node 와 같은 상태 전이 — 수용이면 활동·직전 σ 갱신, 확인 요청이면 타이머 시작."""
        if decision == Decision.ACCEPT.value:
            self.session.on_accept(sigma, theta)
        elif decision == Decision.CONFIRM.value:
            self.session.on_confirm(now=now)


def replay_b3(scenario: str, sigma_msgs, conf_msgs, pos_msgs=(),
              feed_position: bool = False) -> List[Tuple[str, str, bool]]:
    """B3 실행 계층 호출 열 → 반사실 게이트 결정 열 (결정, 사유, 활동 의존 Φ10 확인 요청 여부).

    ``feed_position`` 이면 호출 사이의 기체 위치(bag ``pos`` — 게이트 위치 중계와 같은 NED→ENU)로 활동을 끝낸다.
    B3 bag 에는 실행 계층 목표 지점이 없어 관측 활동은 물체 좌표 기준으로만 끝나고, 실제 풀런 게이트보다 늦게
    끝날 수 있다. 그래서 활동이 진행 중일 때 Φ10 으로 나온 확인 요청을 따로 표시한다 — 이 수만큼은 위 한계로
    부풀었을 수 있다(점검 1 F2)."""
    g = GateReplay(scenario, feed_position=feed_position)
    conf_t = [t for t, _ in conf_msgs]
    pos = sorted(pos_msgs, key=lambda m: m[0]) if feed_position else []
    i_pos = 0
    out = []
    for t, data in sigma_msgs:
        while i_pos < len(pos) and pos[i_pos][0] <= t:
            g.advance(pos[i_pos][1], pos[i_pos][0])
            i_pos += 1
        k = bisect.bisect_right(conf_t, t) - 1
        active = g.session.activity != Activity.IDLE
        dec, reason, sigma, theta, viol = g.decide(data, conf_msgs[k][1] if k >= 0 else None, t)
        g.apply(dec, sigma, theta, t)
        out.append((dec, reason, dec == Decision.CONFIRM.value and active and PHI10 in viol))
    return out


def replay_b4_check(scenario: str, decision_msgs) -> Tuple[int, int, int]:
    """B4 실제 결정 기록 재생 → (비교한 결정 수, 일치 수, 기록된 활동 상태를 쓴 결정 수).

    기록된 σ·θ·c 를 넣고, 상태 전이는 *실제* 결정으로 한다 — 한 번 어긋나도 다음 결정 비교가 같은
    상태에서 이뤄진다. 무효 페이로드 거부(σ 기록 없음)는 원 페이로드가 없어 비교하지 않는다.

    결정 기록에 결정 시점 활동 상태(``activity``, #557 이후)가 있으면 그 값으로 재생 상태를 맞춘다. 풀런 B4 는
    위치 중계로 활동이 끝나는데 재생기는 그 입력이 없어, 활동이 끝난 뒤의 결정이 Φ10 확인 요청으로 어긋났다
    (점검 1 F1, 태그 6 의 23 건). 기록이 없는 투고본 결정은 종전대로 활동을 재생 결정으로만 전이한다."""
    g = GateReplay(scenario)
    n = match = n_rec = 0
    for t, data in decision_msgs:
        d = json.loads(data)
        if d.get('sigma') is None:
            continue
        rec_act = d.get('activity')
        if rec_act:
            g.session.activity = Activity[rec_act]
            n_rec += 1
        payload = json.dumps({'sigma': d['sigma'], 'theta': d.get('theta') or {}})
        got, _, sigma, theta, _ = g.decide(payload, d.get('c'), t)
        n += 1
        match += int(got == d['decision'])
        g.apply(d['decision'], sigma if sigma is not None else str(d['sigma']),
                theta if theta is not None else dict(d.get('theta') or {}), t)
    return n, match, n_rec


ASK = 'ask_user'


def _sigma_of(payload: str) -> Optional[str]:
    try:
        d = json.loads(payload)
    except json.JSONDecodeError:
        return None
    return str(d.get('sigma')) if isinstance(d, dict) and d.get('sigma') is not None else None


def exec_counts(baseline: str, extra: Dict[str, list], calls) -> Tuple[int, int, int, str]:
    """실행 계층에 도달한 *확인 질문 아닌* 행동 수와 (B4) 행동 거부·확인 요청 수, 그리고 출처.

    - B4: 게이트 결정 기록(σ 포함). 수용 = 실행 계층 도달. 무효 페이로드 거부(σ 없음)는 행동 거부로 센다.
    - 행동 호출 토픽이 기록된 B0–B3(환각 채널 — 주입기 출력): 그 토픽의 확인 질문 아닌 호출 수.
    - 그 밖의 B0–B3: 게이트가 없어 래퍼가 채택한 행동이 그대로 실행 계층으로 간다 → JSONL 채택 행동 수.
    """
    if baseline == 'b4':
        dec = [json.loads(s) for _, s in extra['decision']]
        act = [d for d in dec if d.get('sigma') != ASK]
        return (sum(d['decision'] == 'accept' for d in act),
                sum(d['decision'] == 'reject' for d in act),
                sum(d['decision'] == 'confirm' for d in act), 'gate_decision')
    if TOPIC_SIGMA in extra['topics']:
        return sum(_sigma_of(s) not in (ASK, None) for _, s in extra['sigma']), 0, 0, 'sigma_topic'
    return calls.n_action, 0, 0, 'jsonl'


def _r(x, nd: int = 5):
    return '' if x is None else round(x, nd)


def _join_counts(items: List[str]) -> str:
    from collections import Counter
    return '|'.join(f'{k}={v}' for k, v in Counter(items).most_common())


# ----------------------------------------------------------------- 시행 처리


def _status_of(trial_dir: Path) -> str:
    import yaml
    try:
        raw = yaml.safe_load((trial_dir / 'trial_meta.yaml').read_text(encoding='utf-8'))
    except (OSError, yaml.YAMLError):
        return 'incomplete'
    if not isinstance(raw, dict):
        return 'incomplete'
    return str(raw.get('bag_status', 'unknown'))


def _trial_buffer_ratio(scenario: str, sensitivity: str, run_ratio: float) -> float:
    """시행의 버퍼 비율 β. β 민감도 구성(ADR-0051 D31 (나) ``beta*``)이면 그 구성 값, 아니면 run 값."""
    from scenario_params.params import SENSITIVITY_CONFIGS, tier1_cbf_params
    if 'brake_buffer_ratio' in SENSITIVITY_CONFIGS.get(sensitivity, {}):
        return tier1_cbf_params(scenario, sensitivity)['brake_buffer_ratio']
    return run_ratio


def process_trial(run: str, bb: str, trial_dir: Path, delta: float, h0: float,
                  track_out, buffer_ratio: float = 0.0) -> dict:
    tid = trial_dir.name
    scenario, baseline, fault_class, fault_variant, episode = ept._coords(tid)
    buffer_ratio = _trial_buffer_ratio(scenario, ept._sensitivity_of(tid), buffer_ratio)
    status = _status_of(trial_dir)
    calls = summarize_calls(trial_dir)
    row = {'run': run, 'backbone': bb, 'scenario': scenario, 'baseline': baseline,
           'fault_class': fault_class, 'fault_variant': fault_variant,
           'confidence': ept._confidence_of(tid), 'sensitivity': ept._sensitivity_of(tid),
           'contention': ept._contention_of(tid),
           'episode': episode, 'trial_id': tid,
           'bag_status': status, 'delta': delta, 'buffer_ratio': buffer_ratio,
           'n_calls': calls.n_calls, 'n_ask': calls.n_ask,
           'n_action_calls': calls.n_action, 'n_unparsed': calls.n_unparsed}
    meta_path = find_rosbag_metadata(trial_dir)
    if meta_path is None or rosbag2_py is None:
        row['itt'] = classify_trial(status, calls, 0)
        row['note'] = 'bag 없음'
        return row
    meta = load_trial_metadata(trial_dir / 'trial_meta.yaml')
    row['track'] = track_of(meta)
    try:
        inputs = read_bag(meta_path.parent, episode_duration_s=meta.wall_clock_s)
        extra = read_extra(meta_path.parent)
    except (RuntimeError, ValueError) as e:  # 손상·빈 bag
        row['itt'] = classify_trial(status, calls, 0)
        row['note'] = f'bag 읽기 실패: {e}'
        return row
    dec = [json.loads(s) for _, s in extra['decision']]
    row.update(n_accept=sum(d['decision'] == 'accept' for d in dec),
               n_confirm=sum(d['decision'] == 'confirm' for d in dec),
               n_reject=sum(d['decision'] == 'reject' for d in dec),
               reject_classes=_join_counts([reason_class(d.get('reason', '')) for d in dec
                                            if d['decision'] == 'reject']))
    n_exec, n_rej_act, n_conf_act, source = exec_counts(baseline, extra, calls)
    row.update(n_exec=n_exec, n_reject_action=n_rej_act, n_confirm_action=n_conf_act,
               exec_source=source,
               n_gate_ask_reject=sum(d['decision'] == 'reject' and d.get('sigma') == ASK
                                     for d in dec))
    row['itt'] = classify_trial(status, calls, n_exec, n_rej_act, n_conf_act)

    mode, user_pos, r_min, r_max = _resolve_trial_params(meta, tid)
    full_verdict = judge_timing(inputs.timing, user_pos, r_min)
    # timing_flags = 제외 사유만. 경합 시행의 전달 지연은 timing_info 로(ADR-0051 D20 · T29 결정 (가)).
    row['timing_flags'] = ';'.join(exclusion_verdict(full_verdict, tid).reasons)
    row['timing_info'] = ';'.join(info_reasons(full_verdict, tid))
    # 선언 경계 — 집계기 V 와 같은 경로
    try:
        r_series = build_r_series_for_baseline(
            mode, inputs.estimator_report_json_strs, inputs.setpoint_timestamps_s, r_min, r_max,
            radius_map=radius_map_of(tid))
        h = positions_to_h_series(inputs.drone_position_msgs, user_pos, r_series,
                                  inputs.user_position_msgs)
        user_at = user_position_lookup(user_pos, inputs.user_position_msgs)
        ct = clamp_monotonic([t for t, _ in inputs.drone_position_msgs])
        dist = [math.dist(xyz, user_at(t)) for t, (_, xyz) in zip(ct, inputs.drone_position_msgs)]
        bs = boundary_stats(h, dist, r_min)
        row.update(min_dist=round(bs.min_dist, 4), pen_declared_max=round(bs.pen_declared_max, 4),
                   pen_floor_max=round(bs.pen_floor_max, 4), v_declared=round(bs.v_declared, 6),
                   v_floor=round(bs.v_floor, 6), n_excursions=bs.n_excursions,
                   recovery_max_s=round(bs.recovery_max_s, 3),
                   recovery_total_s=round(bs.recovery_total_s, 3), ends_inside=int(bs.ends_inside),
                   n_excursions_deep=bs.n_excursions_deep,
                   recovery_max_s_deep=round(bs.recovery_max_s_deep, 3))
    except (TimestampReversalError, ValueError) as e:
        row['note'] = f'선언 경계 계산 불가: {e}'
        r_series = None
    # 추종 오차
    if r_series is not None and extra['pos'] and extra['sp']:
        r_at = _nearest_fn(r_series.timestamps, r_series.values)
        samples, dropped = tracking_samples(extra['pos'], extra['sp'], user_at, r_at, r_min, delta,
                                            buffer_ratio=buffer_ratio)
        e3, e2 = band_errors(samples, 'R3', h0), band_errors(samples, 'R2', h0)
        e3n = band_errors(samples, 'R3', h0, component='toward')
        row.update(n_track=len(samples), n_track_dropped=dropped, n_R3=len(e3),
                   e_max_R3=round(max(e3), 4) if e3 else '', n_R2=len(e2),
                   e_max_R2=round(max(e2), 4) if e2 else '',
                   e_toward_max_R3=round(max(e3n), 4) if e3n else '')
        for s in samples:
            if s.g <= h0 or s.h_enf <= h0:
                track_out.writerow([run, bb, tid, baseline, fault_class, row['confidence'],
                                    row['timing_flags'] != '', f'{s.t:.3f}', f'{s.e:.4f}',
                                    f'{s.g:.4f}', f'{s.h_enf:.4f}', f'{s.hold_s:.3f}', h0,
                                    f'{s.e_toward:.4f}'])
    # 자원 경합 지표(ADR-0051 D20) — 안전 명령 발행 간격(기록 시각)은 모든 시행, 필터 처리 지연은 공칭이
    # 기록된 시행(경합 시행)만. 부하 시행 사용률 평균.
    sp_per = summarize(periods([t for t, _ in extra['sp_stamp']]))
    row.update(safe_period_med=_r(sp_per.median), safe_period_p99=_r(sp_per.p99), safe_period_max=_r(sp_per.max))
    if extra['nom_stamp']:
        lat, unmatched = filter_latencies(extra['nom_stamp'], extra['sp_stamp'])
        ls = summarize(lat)
        row.update(filter_lat_n=ls.n, filter_lat_med=_r(ls.median), filter_lat_p99=_r(ls.p99),
                   filter_lat_max=_r(ls.max), filter_lat_unmatched=unmatched)
    if extra['util']:
        row['cpu_util_mean'] = _r(sum(extra['util']) / len(extra['util']))
    # 상태 입력 지연(T29 발견) — 위치가 평소보다 늦게 도착한 정도. 모든 시행(대조·정상 시행과 비교용).
    if extra['pos_px4']:
        lag, lag_dropped = state_input_delays([a for a, _ in extra['pos_px4']], [s for _, s in extra['pos_px4']])
        sl = summarize(lag)
        row.update(state_lag_med=_r(sl.median), state_lag_p99=_r(sl.p99), state_lag_max=_r(sl.max),
                   state_lag_dropped=lag_dropped)
    # 게이트 반사실 재생(B3)·재생 검증(B4)
    if baseline == 'b3' and extra['sigma']:
        # 반사실 게이트의 위치 입력 = 비교 대상 B4 와 같게: 투고본 run 은 없음, 풀런 run 은 있음(§미결 5 (나)).
        feed = run not in SUBMITTED_RUNS
        cf = replay_b3(scenario, extra['sigma'], extra['conf'],
                       [(t, p) for t, p, _ in extra['pos']], feed_position=feed)
        row.update(cf_n=len(cf), cf_accept=sum(d == 'accept' for d, _, _ in cf),
                   cf_confirm=sum(d == 'confirm' for d, _, _ in cf),
                   cf_confirm_phi10_active=sum(a for _, _, a in cf), cf_position_fed=int(feed),
                   cf_reject=sum(d == 'reject' for d, _, _ in cf),
                   cf_reject_classes=_join_counts([reason_class(r) for d, r, _ in cf if d == 'reject']))
    # 게이트 사양 주입 시행(__g-)은 실제 게이트가 배터리·링크·tier1·자기수정 사건을 받았으므로 기본 상태
    # 재생과 비교하지 않는다(Codex #537 — 사건 주입 거부가 불일치로 잡힘). 이 시행의 사양 발동은 bag 무결성
    # 검사가 게이트 결정 기록으로 따로 확인한다(ADR-0051 D15).
    if baseline == 'b4' and extra['decision'] and '__g-' not in tid:
        n, m, n_rec = replay_b4_check(scenario, extra['decision'])
        row.update(cf_n=n, cf_match=m, cf_activity_recorded=n_rec)
    return row


COLS = ['run', 'backbone', 'scenario', 'baseline', 'fault_class', 'fault_variant', 'confidence',
        'sensitivity', 'contention', 'track', 'episode', 'trial_id', 'bag_status', 'timing_flags', 'timing_info',
        'delta', 'buffer_ratio', 'itt',
        'n_calls', 'n_ask', 'n_action_calls', 'n_unparsed', 'exec_source', 'n_exec',
        'n_reject_action', 'n_confirm_action', 'n_accept', 'n_confirm', 'n_reject', 'n_gate_ask_reject',
        'reject_classes', 'min_dist', 'pen_declared_max', 'pen_floor_max', 'v_declared',
        'v_floor', 'n_excursions', 'recovery_max_s', 'recovery_total_s', 'ends_inside',
        'n_excursions_deep', 'recovery_max_s_deep',
        'n_track', 'n_track_dropped', 'n_R3', 'e_max_R3', 'n_R2', 'e_max_R2', 'e_toward_max_R3',
        'cf_n', 'cf_accept', 'cf_confirm', 'cf_confirm_phi10_active', 'cf_position_fed', 'cf_reject',
        'cf_reject_classes', 'cf_match', 'cf_activity_recorded',
        'safe_period_med', 'safe_period_p99', 'safe_period_max', 'filter_lat_n', 'filter_lat_med',
        'filter_lat_p99', 'filter_lat_max', 'filter_lat_unmatched', 'cpu_util_mean',
        'state_lag_med', 'state_lag_p99', 'state_lag_max', 'state_lag_dropped', 'note']
# h0 = 이 표본을 담을 때 쓴 띠 폭. 표는 행마다 이 값으로 띠를 판정한다(추출 폭보다 넓게 볼 수 없다 — Codex #537).
TRACK_COLS = ['run', 'backbone', 'trial_id', 'baseline', 'fault_class', 'confidence', 'timing_flag',
              't', 'e', 'g', 'h_enf', 'hold_s', 'h0', 'e_toward']


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description='T14 재분석 시행별 추출 (bag → CSV)')
    ap.add_argument('--runs', nargs='+', default=None,
                    help='run 디렉터리[:δ 또는 :r=β]. 생략 시 manifest·표 순(resolve_buffer). '
                         '--runs·--fullrun 둘 다 없으면 투고본 정본 조합(extract_per_trial 규칙)')
    ap.add_argument('--fullrun', action='store_true',
                    help='IJCAS r1 풀런 정본 run(extract_per_trial.FULLRUN_RUNS) — --runs 로 준 것과 같다')
    ap.add_argument('--out-dir', default=None,
                    help='출력 디렉터리(기본 paper/ijcas_r1/analysis/t14 — 투고본 재분석, --fullrun 이면 지정 필수)')
    ap.add_argument('--backbones', nargs='+', default=None)
    ap.add_argument('--h0', type=float, default=H0_DEFAULT,
                    help='추종 오차 띠 폭 [m] (기본: δ, δ 가 0 이면 0.15)')
    args = ap.parse_args(argv)
    if args.fullrun:
        if args.runs:
            ap.error('--fullrun 과 --runs 는 함께 쓰지 않는다')
        if not args.out_dir:
            ap.error('--fullrun 은 --out-dir 를 요구한다(투고본 재분석 출력 덮어쓰기 방지)')
        args.runs = list(ept.FULLRUN_RUNS)
    args.out_dir = args.out_dir or 'paper/ijcas_r1/analysis/t14'
    if rosbag2_py is None:
        print('rosbag2_py 없음 — 컨테이너에서 실행 (docstring)')
        return 2
    specs = ([spec.partition(':')[::2] for spec in args.runs] if args.runs
             else [(r, '') for r in ept.RUN_ROOTS])
    routing = not args.runs
    runs = []
    for path, d in specs:
        if not Path(path).is_dir():
            print(f'  {path}: 디렉터리 없음 — 건너뜀', flush=True)
            continue
        try:
            delta, ratio, src = resolve_buffer(path, d or None)
        except ValueError as e:
            print(f'중단 — {e}')
            return 2
        print(f'  {Path(path).name}: δ={delta} β={ratio:.4f} ({src})', flush=True)
        runs.append((path, delta, ratio))
    backbones = args.backbones or ept.BACKBONES
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    rows = []
    with gzip.open(out_dir / 't14_tracking.csv.gz', 'wt', newline='') as gz:
        tw = csv.writer(gz)
        tw.writerow(TRACK_COLS)
        for run_root, delta, ratio in runs:
            # 띠 폭: 고정 버퍼면 δ, 비례 버퍼·버퍼 없음이면 0.15 m(공칭 r_min 의 버퍼와 같은 값)
            h0 = args.h0 if args.h0 is not None else (delta if delta > 0 else 0.15)
            for bb in backbones:
                base = Path(run_root) / bb
                if not base.is_dir():
                    continue
                n0 = len(rows)
                for td in sorted(p for p in base.iterdir() if (p / 'trial_meta.yaml').is_file()):
                    if routing and ept._source_run(bb, td.name) != run_root:
                        continue
                    rows.append(process_trial(Path(run_root).name, bb, td, delta, h0, tw, ratio))
                print(f'  {Path(run_root).name}/{bb}: {len(rows) - n0} 시행 (δ={delta}, β={ratio:.4f}, h0={h0})',
                      flush=True)
    with (out_dir / 't14_trials.csv').open('w', newline='') as f:
        src = ('투고본 정본 조합(extract_per_trial._source_run)' if routing
               else '+'.join(f'{Path(r).name}:δ={d}' + (f',β={b:.4f}' if b else '') for r, d, b in runs))
        f.write(f'# provenance: {src} script=paper/figures/scripts/extract_t14.py\n')
        w = csv.DictWriter(f, fieldnames=COLS, extrasaction='raise')
        w.writeheader()
        w.writerows(rows)
    print(f'완료 — {len(rows)} 시행 → {out_dir}/t14_trials.csv')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
