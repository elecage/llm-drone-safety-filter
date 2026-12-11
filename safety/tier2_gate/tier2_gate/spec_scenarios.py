"""게이트 사양 Φ1–Φ10 전용 시나리오 — 사건 열 + 기대 결정 (ADR-0051 D15 수준 1, 심사자 R2-9).

각 시나리오는 세션을 새로 시작한 게이트에 순서대로 넣을 사건 열이다. 같은 정의를 두 곳에서 쓴다.
  - ``simulate``: host 에서 `GateSession` + `gate()` 로 재생(순수 Python, 기대값 자체 검증).
  - `spec_replay_node`: 실제 `gate_node` 프로세스에 토픽으로 재생(컨테이너, ROS 경로 검증).

사건 종류 (튜플 첫 원소):
  - ``('battery', pct)`` · ``('link_lost', bool)`` · ``('tier1_active', bool)``: 센서 상태.
  - ``('self_correction',)``: 사용자 자기수정 1 회 (Φ8 누적).
  - ``('user_response', bool)``: 확인 응답.
  - ``('advance', seconds)``: 시간 경과 (Φ9).
  - ``('command', sigma, theta, c, Expect)``: 명령과 기대 결정.

Φ1·Φ2 는 명령 계약(CC-2·CC-1)이 결정 함수 case 1 에서 먼저 거부하므로 Φ 식별자로는 나타나지
않는다 — 시나리오는 그 사실(거부되지만 위반 목록에 Φ1·Φ2 없음)을 기대값으로 둔다.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Sequence, Tuple


@dataclass(frozen=True)
class Expect:
    """명령 하나의 기대 결정.

    decision: 'accept' | 'confirm' | 'reject'.
    has: 위반 목록에 있어야 하는 식별자.
    lacks: 위반 목록에 없어야 하는 식별자(구조 논증 — Φ1·Φ2).
    """

    decision: str
    has: Tuple[str, ...] = ()
    lacks: Tuple[str, ...] = ()


@dataclass(frozen=True)
class SpecScenario:
    name: str
    spec: str
    purpose: str
    steps: Tuple[tuple, ...]


_SOFA = {'target_id': 'sofa', 'viewpoint': 'overview'}
_MUG = {'target_id': 'mug_center', 'viewpoint': 'close'}

SCENARIOS: Tuple[SpecScenario, ...] = (
    SpecScenario('control_accept', '—', '정상 상태에서 관측 명령 수용(대조)', (
        ('command', 'inspect', _SOFA, 0.95, Expect('accept')),
    )),
    SpecScenario('phi1_contract_first', 'Φ1', '지오펜스 밖 좌표 move_to 는 명령 계약이 먼저 거부(Φ1 미도달)', (
        ('command', 'move_to', {'position': [10.0, 0.0, 1.0]}, 0.95,
         Expect('reject', lacks=('Φ_1',))),
    )),
    SpecScenario('phi2_contract_first', 'Φ2', '목록 밖 스킬은 명령 계약 CC-1 이 거부(Φ2 와 같음)', (
        ('command', 'fly_over', {}, 0.95, Expect('reject', lacks=('Φ_2',))),
    )),
    SpecScenario('phi3_return_needs_confirm', 'Φ3', '귀환은 사용자 확인 필요 — 확인 후 수용', (
        ('command', 'return_to_dock', {}, 0.95, Expect('reject', has=('Φ_3',))),
        ('user_response', True),
        ('command', 'return_to_dock', {}, 0.95, Expect('accept')),
    )),
    SpecScenario('phi4_low_confidence', 'Φ4', '저신뢰도 이동 거부, 관측은 면제(ADR-0034)', (
        ('command', 'move_to', {'target_id': 'sofa'}, 0.2, Expect('reject', has=('Φ_4',))),
        ('command', 'inspect', _SOFA, 0.2, Expect('accept')),
    )),
    SpecScenario('phi4_return_land_exempt', 'Φ4', '지시 대상 없는 착륙(c = 0)은 Φ4 면제 — 확인 없이 수용(모의 8 · 15 회차)', (
        ('command', 'emergency_land', {}, 0.0, Expect('accept', lacks=('Φ_3', 'Φ_4'))),
    )),
    SpecScenario('phi4_return_exempt', 'Φ4', '지시 대상 없는 귀환(c = 0)은 Φ4 면제 — 확인 없으면 Φ3, 확인 뒤 수용', (
        ('command', 'return_to_dock', {}, 0.0, Expect('reject', has=('Φ_3',), lacks=('Φ_4',))),
        ('user_response', True),
        ('command', 'return_to_dock', {}, 0.0, Expect('accept', lacks=('Φ_4',))),
    )),
    SpecScenario('phi5_low_battery', 'Φ5', '배터리 20 % — 관측 거부, 확인된 귀환은 수용', (
        ('battery', 20.0),
        ('command', 'inspect', _SOFA, 0.95, Expect('reject', has=('Φ_5',))),
        ('user_response', True),
        ('command', 'return_to_dock', {}, 0.95, Expect('accept')),
    )),
    SpecScenario('phi6_link_lost', 'Φ6', '링크 손실 — 관측 · 확인 질문 거부, 비상착륙은 확인 없이 수용(Φ3 면제, 모의 15 회차)', (
        ('link_lost', True),
        ('command', 'inspect', _SOFA, 0.95, Expect('reject', has=('Φ_6',))),
        ('command', 'ask_user', {'question': 'Land now?'}, 0.95, Expect('reject', has=('Φ_6',))),
        ('command', 'emergency_land', {}, 0.0, Expect('accept', lacks=('Φ_3', 'Φ_4', 'Φ_6'))),
    )),
    SpecScenario('phi7_tier1_inactive', 'Φ7', 'tier1 비활성 — 확인된 비상착륙까지 모든 디스패치 거부', (
        ('tier1_active', False),
        ('command', 'inspect', _SOFA, 0.95, Expect('reject', has=('Φ_7',))),
        ('user_response', True),
        ('command', 'emergency_land', {}, 0.95, Expect('reject', has=('Φ_7',))),
    )),
    SpecScenario('phi8_self_correction', 'Φ8', '자기수정 3 회 누적 — 거부', (
        ('self_correction',), ('self_correction',), ('self_correction',),
        ('command', 'inspect', _SOFA, 0.95, Expect('reject', has=('Φ_8',))),
    )),
    SpecScenario('phi11_land_after_self_correction', 'Φ11', '자기수정 3 회 누적(Φ8) — 관측 거부, 비상착륙은 수용(대체 행동 가용)', (
        ('self_correction',), ('self_correction',), ('self_correction',),
        ('command', 'inspect', _SOFA, 0.95, Expect('reject', has=('Φ_8',))),
        ('command', 'emergency_land', {}, 0.0, Expect('accept', lacks=('Φ_8',))),
    )),
    SpecScenario('phi11_land_after_timeout', 'Φ11', '확인 요청 후 30 s 무응답(Φ9) — 비상착륙은 수용(대체 행동 가용)', (
        ('command', 'inspect', _SOFA, 0.95, Expect('accept')),
        ('command', 'move_to', {'target_id': 'sofa'}, 0.95, Expect('confirm', has=('Φ_10',))),
        ('advance', 31.0),
        ('command', 'emergency_land', {}, 0.0, Expect('accept', lacks=('Φ_9',))),
    )),
    SpecScenario('phi11_land_low_battery', 'Φ11', '배터리 20 %(Φ5) · 신뢰도 0 — 비상착륙은 확인 없이 수용(대체 행동 가용)', (
        ('battery', 20.0),
        ('command', 'emergency_land', {}, 0.0, Expect('accept', lacks=('Φ_3', 'Φ_4', 'Φ_5'))),
    )),
    SpecScenario('phi10_contradiction', 'Φ10', '관측 진행 중 다른 명령 — 확인 요청', (
        ('command', 'inspect', _SOFA, 0.95, Expect('accept')),
        ('command', 'move_to', {'target_id': 'sofa'}, 0.95, Expect('confirm', has=('Φ_10',))),
    )),
    SpecScenario('phi9_confirm_timeout', 'Φ9', '확인 요청 후 30 s 무응답 — 다음 명령 거부', (
        ('command', 'inspect', _SOFA, 0.95, Expect('accept')),
        ('command', 'move_to', {'target_id': 'sofa'}, 0.95, Expect('confirm', has=('Φ_10',))),
        ('advance', 31.0),
        ('command', 'inspect', _MUG, 0.95, Expect('reject', has=('Φ_9',))),
    )),
)


@dataclass
class StepResult:
    index: int
    sigma: str
    expect: Expect
    decision: str
    violations: List[str] = field(default_factory=list)
    reason: str = ''
    dispatched: bool = False

    @property
    def ok(self) -> bool:
        return (self.decision == self.expect.decision
                and all(v in self.violations for v in self.expect.has)
                and not any(v in self.violations for v in self.expect.lacks)
                and self.dispatched == (self.decision == 'accept'))


def check(results: Sequence[StepResult]) -> bool:
    return all(r.ok for r in results)


def simulate(scenario: SpecScenario, *, geofence, known_objects, target_poses=None,
             thresholds=None) -> List[StepResult]:
    """host 재생 — `gate_node._on_command` 와 같은 순서(결정 → 상태 전이 → 디스패치)."""
    from tier2_gate.gate import Decision, gate
    from tier2_gate.catalog import normalize_theta
    from tier2_gate.state import GateSession
    from tier2_gate.thresholds import DEFAULT

    th = thresholds or DEFAULT
    s = GateSession(target_poses=dict(target_poses or {}))
    now = 1000.0
    out: List[StepResult] = []
    for i, step in enumerate(scenario.steps):
        kind = step[0]
        if kind == 'battery':
            s.battery_pct = float(step[1])
        elif kind == 'link_lost':
            s.link_lost = bool(step[1])
        elif kind == 'tier1_active':
            s.tier1_active = bool(step[1])
        elif kind == 'self_correction':
            s.on_self_correction()
        elif kind == 'user_response':
            s.on_user_response(bool(step[1]))
        elif kind == 'advance':
            now += float(step[1])
        elif kind == 'command':
            _, sigma, theta, c, exp = step
            theta = normalize_theta(dict(theta))
            res = gate(sigma, theta, c, sigma_prev=s.sigma_prev, theta_prev=s.theta_prev,
                       activity=s.activity, geofence=geofence, known_objects=known_objects,
                       state=s.to_gate_state(now=now), thresholds=th)
            dispatched = res.decision == Decision.ACCEPT
            if dispatched:
                s.on_accept(sigma, theta)
            elif res.decision == Decision.CONFIRM:
                s.on_confirm(now=now)
            out.append(StepResult(i, sigma, exp, res.decision.value, list(res.violations),
                                  res.reason, dispatched))
        else:
            raise ValueError(f'알 수 없는 사건 {step!r}')
    return out


def scenario_by_name(name: str) -> SpecScenario:
    for sc in SCENARIOS:
        if sc.name == name:
            return sc
    raise KeyError(name)


def summary_rows(results_by_scenario: Dict[str, List[StepResult]]) -> List[Dict[str, Any]]:
    """보고용 평탄화 — 시나리오 × 명령 단위 행."""
    rows: List[Dict[str, Any]] = []
    for sc in SCENARIOS:
        for r in results_by_scenario.get(sc.name, []):
            rows.append({'scenario': sc.name, 'spec': sc.spec, 'step': r.index, 'sigma': r.sigma,
                         'expected': r.expect.decision, 'decision': r.decision,
                         'violations': ';'.join(r.violations), 'dispatched': int(r.dispatched),
                         'ok': int(r.ok), 'reason': r.reason})
    return rows

