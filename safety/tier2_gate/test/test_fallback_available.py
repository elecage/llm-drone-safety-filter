"""Φ_11 대체 행동 가용 — 티어 1 이 활성인 모든 게이트 상태에서 비상 착륙은 수용된다(거부 · 확인 요청 없음).

모의 재심사 15 회차(연구자 결정 "권고대로"): 종전 사양 Φ_1–Φ_10 은 모두 거부 불변식이라 모든 명령을
거부하는 게이트도 만족했다. 대체 행동이 늘 남는다는 요구를 사양으로 두고, 게이트 결정 함수의 입력
상태 공간(배터리 · 링크 · 상태 신선도 · 사용자 확인 · 자기수정 누적 · 확인 대기 경과 · 진행 활동 ·
직전 명령 · 신뢰도)을 격자로 전수 확인한다. 티어 1 이 비활성(Φ_7)이면 게이트는 어떤 명령도 내보내지
않고, 비행 제어기의 오프보드 상실 대비 동작이 맡는다 — 이 경우는 Φ_11 의 전제 밖이다.
"""

from __future__ import annotations

import itertools

from tier2_gate.catalog import Geofence
from tier2_gate.contradicts import Activity
from tier2_gate.gate import gate
from tier2_gate.specs import GateState
from tier2_gate.thresholds import DEFAULT

_GF = Geofence(xmin=-5.0, xmax=5.0, ymin=-5.0, ymax=5.0, zmin=0.0, zmax=3.0)
_KNOWN = frozenset({'sofa', 'mug_center'})

_PREV = (
    (None, None),
    ('move_to', {'target_id': 'sofa'}),
    ('inspect', {'target_id': 'sofa', 'viewpoint': 'overview'}),
    ('return_to_dock', {}),
    ('emergency_land', {}),
)


def _states():
    for (bat, bat_s, link, link_s, t1_s, conf, nsc, pend) in itertools.product(
        (100.0, 20.0), ('ok', 'missing', 'stale'), (False, True), ('ok', 'missing', 'stale'),
        ('ok',), (False, True), (0, DEFAULT.N_sc, DEFAULT.N_sc + 2), (None, 5.0, DEFAULT.T_resp + 1.0),
    ):
        yield GateState(battery_pct=bat, battery_status=bat_s, link_lost=link, link_status=link_s,
                        tier1_active=True, tier1_status=t1_s, user_confirmed=conf, n_sc=nsc,
                        confirm_pending_elapsed_s=pend)


def test_emergency_land_never_rejected_while_tier1_active():
    n = 0
    for st in _states():
        for (sp, tp), act, c in itertools.product(_PREV, list(Activity), (0.0, 0.3, 0.5, 0.95)):
            r = gate('emergency_land', {}, c, sigma_prev=sp, theta_prev=tp, activity=act,
                     geofence=_GF, known_objects=_KNOWN, state=st, thresholds=DEFAULT)
            # 거부만 아니라 확인 요청도 아니다 — 게이트는 확인 요청한 명령을 보류하지 않으므로 수용이어야 실제로 내려간다.
            assert r.decision.value == 'accept', (st, sp, act, c, r.reason)
            n += 1
    assert n > 10_000


def test_tier1_inactive_rejects_landing_outside_phi11():
    st = GateState(tier1_active=False)
    r = gate('emergency_land', {}, 0.95, sigma_prev=None, theta_prev=None, activity=Activity.IDLE,
             geofence=_GF, known_objects=_KNOWN, state=st, thresholds=DEFAULT)
    assert r.decision.value == 'reject' and 'Φ_7' in r.violations


def test_return_still_needs_confirmation():
    r = gate('return_to_dock', {}, 0.95, sigma_prev=None, theta_prev=None, activity=Activity.IDLE,
             geofence=_GF, known_objects=_KNOWN, state=GateState(), thresholds=DEFAULT)
    assert r.decision.value == 'reject' and 'Φ_3' in r.violations
