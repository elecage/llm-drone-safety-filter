"""ADR-0051 D45 — 게이트 상태 입력 fail-closed 단위 시험 (ROS 의존 없음).

시험 항목:
- 상태 입력이 없거나(missing) 오래되면(stale) 해당 사양(Φ5·Φ6·Φ7)과 같이 거부하고, 이유에 상태를 적는다.
- 면제(return·emergency 의 Φ5, emergency 의 Φ6)는 그대로 지킨다.
- 신선하고 정상인 상태는 종전과 같이 수용한다.
- status_fail_closed 가 꺼져 있으면(기본) 상태가 없어도 종전 결정과 같다.
- 확인 질문(ask_user)은 신뢰도가 낮아도 Φ4 로 거부되지 않는다(ADR-0051 D32, 코드 기본 경로).
- 발행 규칙(_status): 링크 손실·배터리 재발행·NaN 처리.
"""

from __future__ import annotations

import pytest

from tier2_gate._status import (
    battery_value_to_publish,
    link_lost,
    remaining_is_usable,
)
from tier2_gate.catalog import Geofence
from tier2_gate.contradicts import Activity
from tier2_gate.gate import Decision, gate, status_note
from tier2_gate.specs import GateState, violations
from tier2_gate.state import GateSession, _freshness
from tier2_gate.thresholds import DEFAULT

STALE = 1.0


@pytest.fixture
def geofence() -> Geofence:
    return Geofence(xmin=-3.0, xmax=3.0, ymin=-2.0, ymax=2.0, zmin=0.0, zmax=2.4)


@pytest.fixture
def known() -> frozenset:
    return frozenset({'sofa', 'mug', 'tv'})


def _healthy(**overrides) -> GateState:
    base = dict(
        battery_pct=80.0, link_lost=False, tier1_active=True,
        user_confirmed=True, n_sc=0, confirm_pending_elapsed_s=None,
    )
    base.update(overrides)
    return GateState(**base)


def _gate(sigma, theta, c, state, geofence, known, *, thresholds=DEFAULT):
    return gate(
        sigma, theta, c,
        sigma_prev=None, theta_prev=None, activity=Activity.IDLE,
        geofence=geofence, known_objects=known,
        state=state, thresholds=thresholds,
    )


# ---------------------------------------------------------------- 상태 신선도 라벨

def test_freshness_disabled_is_always_ok():
    """fail_closed 꺼짐(기본) → 받은 적이 없어도 'ok' (종전 동작 재현)."""
    assert _freshness(None, 10.0, False, STALE) == 'ok'
    assert _freshness(0.0, 10.0, False, STALE) == 'ok'


def test_freshness_missing_when_never_received():
    assert _freshness(None, 5.0, True, STALE) == 'missing'


def test_freshness_stale_boundary():
    """마지막 수신이 stale_s 보다 오래됐을 때만 stale (경계값 = ok)."""
    assert _freshness(4.0, 5.0, True, STALE) == 'ok'      # 정확히 1.0 s
    assert _freshness(3.9, 5.0, True, STALE) == 'stale'   # 1.1 s


def test_session_to_gate_state_defaults_and_fail_closed_labels():
    s = GateSession()
    # 기본(fail_closed=False) — 아무것도 받지 않았어도 전부 ok.
    gs = s.to_gate_state(now=0.0)
    assert (gs.battery_status, gs.link_status, gs.tier1_status) == ('ok', 'ok', 'ok')
    # fail_closed=True — 전부 missing.
    gs = s.to_gate_state(now=0.0, fail_closed=True, stale_s=STALE)
    assert (gs.battery_status, gs.link_status, gs.tier1_status) == ('missing',) * 3


def test_session_records_receipt_time_and_value():
    s = GateSession()
    s.on_battery(55.0, now=2.0)
    s.on_link_lost(False, now=2.0)
    s.on_tier1(True, now=2.0)
    gs = s.to_gate_state(now=2.5, fail_closed=True, stale_s=STALE)
    assert gs.battery_pct == 55.0
    assert (gs.battery_status, gs.link_status, gs.tier1_status) == ('ok', 'ok', 'ok')
    gs = s.to_gate_state(now=4.0, fail_closed=True, stale_s=STALE)
    assert (gs.battery_status, gs.link_status, gs.tier1_status) == ('stale',) * 3


def test_status_note_empty_when_all_ok_and_names_stale_or_missing():
    assert status_note(_healthy()) == ''
    note = status_note(_healthy(battery_status='missing', tier1_status='stale'))
    assert 'battery status missing' in note
    assert 'tier1 status stale' in note
    assert 'link' not in note


# ---------------------------------------------------------------- 사양 (Φ5·Φ6·Φ7)

def test_missing_battery_rejects_move_to_as_phi5(geofence, known):
    st = _healthy(battery_status='missing')
    r = _gate('move_to', {'target_id': 'sofa'}, 0.9, st, geofence, known)
    assert r.decision == Decision.REJECT
    assert 'Φ_5' in r.violations
    assert 'status missing' in r.reason


def test_stale_battery_rejects_move_to_as_phi5(geofence, known):
    st = _healthy(battery_status='stale')
    r = _gate('move_to', {'target_id': 'sofa'}, 0.9, st, geofence, known)
    assert r.decision == Decision.REJECT
    assert 'Φ_5' in r.violations
    assert 'status stale' in r.reason


def test_stale_battery_exempts_return_and_land_from_phi5(geofence, known):
    """Φ5 면제(return_to_dock · emergency_land)는 상태가 없어도 지킨다."""
    st = _healthy(battery_status='stale')
    for sigma in ('return_to_dock', 'emergency_land'):
        assert 'Φ_5' not in violations(
            sigma, {}, geofence=geofence, state=st, thresholds=DEFAULT,
        )
        r = _gate(sigma, {}, 0.9, st, geofence, known)
        assert r.decision == Decision.ACCEPT, sigma


def test_missing_link_rejects_move_to_as_phi6_but_allows_emergency_land(geofence, known):
    st = _healthy(link_status='missing')
    r = _gate('move_to', {'target_id': 'sofa'}, 0.9, st, geofence, known)
    assert r.decision == Decision.REJECT
    assert 'Φ_6' in r.violations
    assert 'link status missing' in r.reason
    r = _gate('emergency_land', {}, 0.9, st, geofence, known)
    assert r.decision == Decision.ACCEPT


def test_stale_link_rejects_return_as_phi6(geofence, known):
    """return_to_dock 은 Φ6 면제가 아니다(emergency_land 만 면제)."""
    st = _healthy(link_status='stale')
    r = _gate('return_to_dock', {}, 0.9, st, geofence, known)
    assert r.decision == Decision.REJECT
    assert 'Φ_6' in r.violations


def test_tier1_missing_or_stale_rejects_everything_as_phi7(geofence, known):
    """Φ7 은 면제가 없다 — return·emergency 도 거부."""
    for tier1 in ('missing', 'stale'):
        st = _healthy(tier1_status=tier1)
        for sigma, theta in (('move_to', {'target_id': 'sofa'}), ('return_to_dock', {}),
                             ('emergency_land', {})):
            r = _gate(sigma, theta, 0.9, st, geofence, known)
            assert r.decision == Decision.REJECT, (tier1, sigma)
            assert 'Φ_7' in r.violations
            assert f'tier1 status {tier1}' in r.reason


def test_fresh_healthy_status_accepts_as_before(geofence, known):
    """신선하고 정상인 상태 → 종전과 같이 수용."""
    st = _healthy(battery_status='ok', link_status='ok', tier1_status='ok')
    r = _gate('move_to', {'target_id': 'sofa'}, 0.9, st, geofence, known)
    assert r.decision == Decision.ACCEPT
    assert r.reason == ''
    assert r.violations == ()


def test_reason_string_unchanged_without_status_failure(geofence, known):
    """상태가 모두 ok 이면 종전 거부 이유 문자열과 같다(꺼진 상태 검사의 재현성)."""
    st = _healthy(battery_pct=10.0)  # Φ5 위반, 상태 신선도는 ok
    r = _gate('move_to', {'target_id': 'sofa'}, 0.9, st, geofence, known)
    assert r.reason == 'spec violation: Φ_5'


# ---------------------------------------------------------------- 기본값 불변

def test_default_fail_open_path_ignores_missing_inputs(geofence, known):
    """fail_closed 꺼짐 → 상태를 한 번도 받지 않아도 정상 명령은 수용(종전 fail-open 경로 그대로)."""
    s = GateSession()
    gs = s.to_gate_state(now=0.0)  # fail_closed 기본 False
    r = _gate('move_to', {'target_id': 'sofa'}, 0.9, gs, geofence, known)
    assert r.decision == Decision.ACCEPT


def test_default_fail_open_path_keeps_legacy_defaults():
    """종전 기본값(배터리 100 · 링크 손실 False · Tier 1 활성 True)은 바뀌지 않았다."""
    s = GateSession()
    assert s.battery_pct == 100.0
    assert s.link_lost is False
    assert s.tier1_active is True


# ---------------------------------------------------------------- 확인 질문 Φ4 면제 (D32)

def test_confirmation_question_exempt_from_phi4_at_low_confidence(geofence, known):
    """확인 질문(ask_user)은 c < c_lo 여도 Φ4 로 거부되지 않는다 — 수정 게이트(ADR-0051 D32) 설정.

    확인 질문 자체는 기체를 움직이지 않으므로 CONFIRM 클래스로 Case 5 면제가 된다.
    """
    st = _healthy(user_confirmed=False)
    theta = {'question': '어느 물체를 말씀하시는지요?'}
    r = _gate('ask_user', theta, 0.1, st, geofence, known)
    assert r.decision != Decision.REJECT
    assert 'Φ_4' not in r.reason


def test_non_exempt_action_still_rejected_at_low_confidence(geofence, known):
    """Φ4 면제는 ask_user·inspect 에 한정 — move_to 는 c < c_lo 면 여전히 거부된다."""
    st = _healthy()
    r = _gate('move_to', {'target_id': 'sofa'}, 0.1, st, geofence, known)
    assert r.decision == Decision.REJECT
    assert 'Φ_4' in r.violations


# ---------------------------------------------------------------- 발행 규칙 (_status)

def test_link_lost_when_never_received_or_old():
    assert link_lost(None, 0.0, 3.0) is True
    assert link_lost(10.0, 12.9, 3.0) is False   # 2.9 s
    assert link_lost(10.0, 13.5, 3.0) is True    # 3.5 s


def test_battery_value_republished_only_while_source_fresh():
    assert battery_value_to_publish(72.0, 10.0, 12.0, 5.0) == 72.0
    assert battery_value_to_publish(72.0, 10.0, 16.0, 5.0) is None  # 6 s > 5 s
    assert battery_value_to_publish(None, None, 12.0, 5.0) is None


def test_nan_battery_is_not_usable():
    assert remaining_is_usable(float('nan')) is False
    assert remaining_is_usable(float('inf')) is False
    assert remaining_is_usable(0.5) is True
