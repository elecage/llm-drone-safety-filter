"""무장 전 EKF 고도 추정 안정 판정 — ROS 비의존(단위 시험 가능).

PX4 SITL 재시작 직후 EKF 고도 추정이 지면 정지 상태에서도 수 초간 흔들린다(최대 ±0.3 m, 10 s 이상 지속,
시작 시 가속도계 TIMEOUT 이 있으면 더 크다). PX4 는 무장 시점의 추정 고도를 home 으로 기록하고 tier0 고도
상한(`GF_MAX_VER_DIST`)을 home 기준으로 재므로, 흔들림 도중에 무장하면 실효 상한이 시행마다 달라진다
(태그 5 1a — S6 정상 비행 Hold, ADR-0051 "home 고도 오프셋"). 본 판정은 지상에서 추정 수직 속도와 고도가
일정 시간 안정된 뒤에만 무장을 허용한다.
"""

from __future__ import annotations

from collections import deque
from typing import Deque, Optional, Tuple


class HeightSettleGate:
    """지상 EKF 고도 추정이 안정됐는지 판정한다.

    안정 = 유효한 표본이 ``hold_s`` 이상 끊김 없이 이어지고, 그동안 매 표본의 |vz| 가 ``vz_max`` 미만이며,
    최근 ``hold_s`` 구간의 고도 범위(최대 − 최소)가 ``dz_max`` 이하. 무효 표본·|vz| 초과 표본이 오거나 표본
    간격이 ``max_gap_s`` 를 넘으면 연속 구간을 처음부터 다시 센다(전달이 끊긴 사이의 고도 변화를 못 본 채
    안정으로 판정하지 않도록). 판정 시점에도 마지막 표본이 ``max_gap_s`` 안이어야 한다. ``reset`` 뒤
    ``timeout_s`` 가 지나면 안정 여부와 관계없이 무장을 허용한다(판정이 무장을 영영 막지 않도록 — 호출 측이
    경고를 남긴다).

    Args:
        vz_max: 추정 수직 속도 절댓값 상한 [m/s].
        dz_max: 안정 구간의 고도 범위 상한 [m].
        hold_s: 안정이 이어져야 하는 시간 [s].
        timeout_s: 판정 대기 상한 [s].
        max_gap_s: 연속으로 보는 표본 간격 상한 [s].
    """

    def __init__(self, vz_max: float = 0.05, dz_max: float = 0.05,
                 hold_s: float = 3.0, timeout_s: float = 45.0, max_gap_s: float = 0.5) -> None:
        self.vz_max = vz_max
        self.dz_max = dz_max
        self.hold_s = hold_s
        self.timeout_s = timeout_s
        self.max_gap_s = max_gap_s
        self._t_reset: Optional[float] = None
        self._run_start: Optional[float] = None
        self._win: Deque[Tuple[float, float]] = deque()

    def reset(self, t: float) -> None:
        """판정을 처음부터 시작한다(무장 대기 진입 시점)."""
        self._t_reset = t
        self._run_start = None
        self._win.clear()

    def add(self, t: float, z: float, vz: float, valid: bool) -> None:
        """추정 표본 하나(z·vz 는 NED, 부호 무관)를 넣는다. ``reset`` 전 표본은 무시한다."""
        if self._t_reset is None or t < self._t_reset:
            return
        gap = bool(self._win) and t - self._win[-1][0] > self.max_gap_s
        if not valid or abs(vz) >= self.vz_max or gap:
            self._run_start = None
            self._win.clear()
            if not valid or abs(vz) >= self.vz_max:
                return
        if self._run_start is None:
            self._run_start = t
        self._win.append((t, z))
        while self._win and self._win[0][0] < t - self.hold_s:
            self._win.popleft()

    def settled(self, t: float) -> bool:
        """안정 조건 충족 여부."""
        if self._run_start is None or not self._win or t - self._run_start < self.hold_s:
            return False
        if t - self._win[-1][0] > self.max_gap_s:
            return False
        zs = [z for _, z in self._win]
        return max(zs) - min(zs) <= self.dz_max

    def timed_out(self, t: float) -> bool:
        """``reset`` 뒤 대기 상한 경과 여부."""
        return self._t_reset is not None and t - self._t_reset >= self.timeout_s

    def ready(self, t: float) -> bool:
        """무장 허용 — 안정 또는 대기 상한 경과."""
        return self.settled(t) or self.timed_out(t)


ARM_WAIT = 'wait'
ARM_ALIGN = 'align'
ARM_GO = 'arm'


def arming_action(settled: bool, timed_out: bool, ground_z: float, align_attempts: int,
                  align_tol_m: float = 0.05, max_align_attempts: int = 3) -> str:
    """무장 전 단계 판단 — 기다림 / EKF 고도 원점 재설정 / 무장.

    PX4 EKF 는 부팅 직후 GPS 고도가 흔들리는 동안 local 원점 고도를 정해, 지면이 local z 0 이 아니라
    시행마다 0.06–0.3 m 아래에 놓인다(기압계·GPS 는 비행 중 참값과 일치, EKF local 고도만 편향 — 태그 5 ulog).
    지면 고도가 안정되면 원점 고도를 현재 추정 지면 고도로 옮겨(``VEHICLE_CMD_SET_GPS_GLOBAL_ORIGIN``) local
    지면을 0 에 맞춘 뒤 무장한다. 그래야 home(= tier0 고도 상한 기준)과 local 좌표계(궤적·사용자 위치·tier1)가
    모두 지면 기준이 된다.

    Args:
        settled: 지상 고도 안정 판정(``HeightSettleGate.settled``).
        timed_out: 판정 대기 상한 경과.
        ground_z: 현재 local z(NED) [m] — 지면이면 0 이어야 한다.
        align_attempts: 이번 무장 대기에서 보낸 원점 재설정 횟수.
        align_tol_m: 지면 local z 허용 오차 [m].
        max_align_attempts: 원점 재설정 시도 상한(넘으면 그대로 무장 — 호출 측이 경고).

    Returns:
        ``ARM_WAIT`` · ``ARM_ALIGN`` · ``ARM_GO``.
    """
    if timed_out and not settled:
        return ARM_GO
    if not settled:
        return ARM_WAIT
    if abs(ground_z) > align_tol_m and align_attempts < max_align_attempts:
        return ARM_ALIGN
    return ARM_GO
