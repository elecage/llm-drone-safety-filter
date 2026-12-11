"""A4-2 — gate_node 가 사용하는 세션 누적 상태 + transition.

cmsm-proof §9.4 게이트 결정의 입력 (sigma_prev, theta_prev, Activity, GateState) 을
*세션 누적 상태*로 묶고, ROS 2 토픽 이벤트에 대한 transition 메서드를 제공.

PR #54 review M-contract 정립:

- **M1** — `activity` 는 mutual exclusive `Activity` Enum (contradicts.py).
- **M2** — `confirm_fired_at` 는 `time.monotonic()` 기준 시각. `on_confirm()` 으로
  set, `on_user_response()` 또는 ACCEPT 직후 (`on_accept()`) 로 clear.
  `to_gate_state()` 가 호출 시점 elapsed 를 계산해 `GateState` 에 채움.
- **M3** — `n_sc` 는 ACCEPT 직후 0 으로 reset (`on_accept()` 안). self-correction
  이벤트는 *ACCEPT 이전의 REJECT/CONFIRM 사이클* 에서만 누적.
- **M4** (별 PR) — flake8 line length 99.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any, Mapping

from tier2_gate._geom import l2
from tier2_gate.contradicts import Activity
from tier2_gate.specs import GateState
from tier2_gate.thresholds import Thresholds


def _freshness(
    rx_at: float | None, now: float, fail_closed: bool, stale_s: float
) -> str:
    """상태 입력 하나의 신선도 라벨 — 'ok' | 'missing' | 'stale' (ADR-0051 D45).

    fail_closed 가 False 이면 항상 'ok' (종전 동작 재현). True 이면 받은 적 없음 → 'missing',
    마지막 수신이 stale_s 초보다 오래됨 → 'stale'.
    """
    if not fail_closed:
        return 'ok'
    if rx_at is None:
        return 'missing'
    if now - rx_at > stale_s:
        return 'stale'
    return 'ok'


@dataclass
class GateSession:
    """gate_node lifecycle 와 같이 살아남는 세션 누적 상태.

    내부 transition 은 모두 `on_*` 메서드로 응집. 외부 직접 set 은 *센서 갱신*
    (drone_pos_enu, battery_pct 등) 에 한정.
    """

    # --- M1: contradicts 평가 입력 ---
    sigma_prev: str | None = None
    theta_prev: Mapping[str, Any] | None = None
    activity: Activity = Activity.IDLE

    # --- M3: 사용자 자기수정 카운트 (Φ_8) ---
    n_sc: int = 0

    # --- M2: confirm 보류 시각 (Φ_9) ---
    confirm_fired_at: float | None = None

    # --- Tier 1 / FCU 센서 입력 (gate_node 가 토픽으로부터 갱신) ---
    drone_pos_enu: tuple[float, float, float] | None = None
    dock_pos_enu: tuple[float, float, float] = (0.0, 0.0, 0.0)
    target_poses: dict[str, tuple[float, float, float]] = field(default_factory=dict)
    # 실행 계층(sigma_bridge)이 현재 명령으로 낸 최신 목표 지점 — INSPECT 종료 기준
    # (ADR-0051 §미결 5 결정 (나)). inspect ACCEPT 때 비우고, 그 뒤 들어온 목표 지점만 쓴다.
    viewpoint_enu: tuple[float, float, float] | None = None
    settle_started_at: float | None = None

    battery_pct: float = 100.0
    link_lost: bool = False
    tier1_active: bool = True
    user_confirmed: bool = False
    # ADR-0051 D45 — 상태 입력의 마지막 수신 시각 [s] (게이트 노드의 ROS 시계). None = 받은 적 없음.
    # fail-closed 가 켜졌을 때만 신선도 판정에 쓰인다(꺼져 있으면 무시 — 종전 동작).
    battery_rx_at: float | None = None
    link_rx_at: float | None = None
    tier1_rx_at: float | None = None

    # ------------------------------------------------------------------
    # 센서 입력 수신 — 값과 수신 시각을 함께 기록 (ADR-0051 D45)
    # ------------------------------------------------------------------

    def on_battery(self, pct: float, *, now: float) -> None:
        """배터리 잔량 [%] 수신."""
        self.battery_pct = float(pct)
        self.battery_rx_at = float(now)

    def on_link_lost(self, lost: bool, *, now: float) -> None:
        """링크 손실 표지 수신."""
        self.link_lost = bool(lost)
        self.link_rx_at = float(now)

    def on_tier1(self, active: bool, *, now: float) -> None:
        """Tier 1 활성 표지(하트비트) 수신."""
        self.tier1_active = bool(active)
        self.tier1_rx_at = float(now)

    # ------------------------------------------------------------------
    # to_gate_state — 누적 상태 → Φ 평가 입력
    # ------------------------------------------------------------------

    def to_gate_state(
        self,
        *,
        now: float | None = None,
        fail_closed: bool = False,
        stale_s: float = 1.0,
    ) -> GateState:
        """현재 누적 상태를 결정 함수 입력 `GateState` 로 사상.

        confirm_pending_elapsed_s = now - confirm_fired_at (둘 다 monotonic).

        ADR-0051 D45: ``fail_closed`` 가 True 이면 상태 입력마다 신선도를 판정한다. 받은 적이 없으면
        'missing', 마지막 수신이 ``stale_s`` 초보다 오래되었으면 'stale', 아니면 'ok'. False(기본)이면
        모두 'ok' 로 두어 종전 결정과 같다.
        """
        now_ = now if now is not None else time.monotonic()
        elapsed: float | None = None
        if self.confirm_fired_at is not None:
            elapsed = now_ - self.confirm_fired_at
        return GateState(
            battery_pct=self.battery_pct,
            link_lost=self.link_lost,
            tier1_active=self.tier1_active,
            user_confirmed=self.user_confirmed,
            n_sc=self.n_sc,
            confirm_pending_elapsed_s=elapsed,
            battery_status=_freshness(self.battery_rx_at, now_, fail_closed, stale_s),
            link_status=_freshness(self.link_rx_at, now_, fail_closed, stale_s),
            tier1_status=_freshness(self.tier1_rx_at, now_, fail_closed, stale_s),
        )

    # ------------------------------------------------------------------
    # ACCEPT 직후 transition (M3 reset + activity 전이)
    # ------------------------------------------------------------------

    def on_accept(self, sigma: str, theta: Mapping[str, Any]) -> None:
        """게이트가 ACCEPT 한 직후 호출 — n_sc reset + activity 전이 + σ_prev 갱신.

        ACCEPT 가 새 task 의 시작이므로 self-correction 카운트는 0 으로 reset,
        confirm 보류도 clear, user_confirmed 도 단발성이라 clear.

        ask_user(확인 질문)는 새 task 가 아니다 — 상태를 바꾸지 않는다(ADR-0051 D32). σ_prev 를 ask_user 로
        덮으면 "관측 진행 중 → 질문 → 이동" 에서 Φ_10(C3–C7)이 직전 관측을 보지 못하고, n_sc · user_confirmed
        초기화는 Φ_8 · Φ_3 를 질문 하나로 풀어 준다. 질문 발행(dispatch)은 gate_node 가 그대로 한다.
        """
        if sigma == 'ask_user':
            return
        self.sigma_prev = sigma
        self.theta_prev = dict(theta)
        self.n_sc = 0
        self.user_confirmed = False
        self.confirm_fired_at = None

        # activity 전이 — ADR-0019 D3 의 in-progress 상태 시작.
        if sigma == 'inspect':
            self.activity = Activity.INSPECT
            self.viewpoint_enu = None
            self.settle_started_at = None
        elif sigma == 'return_to_dock':
            self.activity = Activity.RETURN
            self.settle_started_at = None
        elif sigma == 'emergency_land':
            # 비상 동작 — 진행 중이던 inspect/return 을 *강제 종료* (ADR-0019 D2
            # "emergency_land 후 새 명령은 contradicts 아님" 의미와 정합 —
            # in-progress 술어가 모두 False 가 되어 후속 명령에 C3/C5/C6/C7 미발동).
            self.activity = Activity.IDLE
            self.settle_started_at = None
        # move_to 는 activity 보존 (in-progress 시작 안 함). ask_user 는 위에서 상태 변화 없이 반환.

    # ------------------------------------------------------------------
    # CONFIRM 직후 / ask_user 응답 / 자기수정 — 단순 transition
    # ------------------------------------------------------------------

    def on_confirm(self, *, now: float | None = None) -> None:
        """게이트가 CONFIRM 한 직후 — Φ_9 타이머 시작."""
        self.confirm_fired_at = now if now is not None else time.monotonic()

    def on_user_response(self, accepted: bool) -> None:
        """ask_user 응답 도착 — 타이머 clear, user_confirmed 갱신."""
        self.confirm_fired_at = None
        self.user_confirmed = accepted

    def on_self_correction(self) -> None:
        """사용자 자기수정 이벤트 (ADR-0017 D2) — n_sc 증가 (Φ_8 입력)."""
        self.n_sc += 1

    # ------------------------------------------------------------------
    # ADR-0019 D3 — drone_pos_enu 기반 in-progress 자동 종료 판정
    # ------------------------------------------------------------------

    def update_activity_progress(
        self, *, thresholds: Thresholds, now: float | None = None
    ) -> None:
        """매 Timer tick 마다 호출 — activity 종료 조건 검사 후 IDLE 전이.

        INSPECT: viewpoint 도달 (`||drone - target|| < eps_vp`) 후 `tau_settle` 유지 → IDLE.
        RETURN:  도크 도달 (`||drone - dock|| < eps_dock`) → IDLE.
        drone_pos_enu 없으면 no-op (센서 입력 대기).
        """
        if self.drone_pos_enu is None or self.activity == Activity.IDLE:
            return
        now_ = now if now is not None else time.monotonic()

        if self.activity == Activity.INSPECT:
            target = self._inspect_target_pose()
            if target is None:
                return
            d = l2(self.drone_pos_enu, target)
            if d < thresholds.eps_vp:
                if self.settle_started_at is None:
                    self.settle_started_at = now_
                elif now_ - self.settle_started_at >= thresholds.tau_settle:
                    self.activity = Activity.IDLE
                    self.settle_started_at = None
            else:
                # viewpoint 벗어남 — settle 타이머 재시작.
                self.settle_started_at = None

        elif self.activity == Activity.RETURN:
            d = l2(self.drone_pos_enu, self.dock_pos_enu)
            if d < thresholds.eps_dock:
                self.activity = Activity.IDLE

    def _inspect_target_pose(self) -> tuple[float, float, float] | None:
        """현재 INSPECT 의 viewpoint 좌표.

        실행 계층의 목표 지점(viewpoint_enu)이 있으면 그것을 쓴다. inspect 는 객체 자체가
        아니라 객체를 바라보는 관측 지점(standoff)으로 비행하므로, 객체 좌표로는 도달 판정이
        나지 않아 활동이 끝나지 않았다(투고본 Φ10 확인 요청 49 건 전부, ADR-0051 §미결 5).
        목표 지점을 아직 받지 못했으면 종전대로 target_poses(launch 파라미터, known_objects
        별 ENU 좌표)로 조회한다. viewpoint enum (overview/close/top) 은 쓰지 않는다.
        """
        if self.viewpoint_enu is not None:
            return self.viewpoint_enu
        if self.theta_prev is None:
            return None
        target_id = self.theta_prev.get('target_id')
        if not isinstance(target_id, str):
            return None
        return self.target_poses.get(target_id)
