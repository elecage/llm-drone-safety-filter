#!/usr/bin/env python3
"""check_gate_activity_smoke.py — B4 시행 bag 에서 게이트 관측 활동 종료를 재구성 (ADR-0051 §미결 5 (나) 스모크).

B4 bag 에 기록된 게이트 결정(`/tier2/decision`)·기체 위치(`/tier2/sensor/drone_position_enu`)·실행 계층 목표 지점
(`/intent/target_waypoint`)을 시각 순으로 읽어, 게이트와 같은 규칙(`GateSession.update_activity_progress`)으로
관측 활동이 언제 끝났는지 다시 계산하고 결정마다 그 시점 활동 상태를 붙여 출력한다.

확인할 것:
  - 관측 수용 뒤 목표 지점 도달 → 활동 종료(INSPECT → IDLE)가 실제로 일어나는가.
  - 활동 종료 뒤 다른 명령(move_to 등)이 Φ10 확인 요청 없이 수용되는가.
  - 정지 거리(목표 지점까지 최근접·마지막 거리)가 eps_vp 안인가, 우회 경유점에서 일찍 끝나지 않는가.

정착 시간은 게이트처럼 시뮬레이션 시각으로 센다 — 평가 launch 는 노드를 `use_sim_time` 으로 띄우므로 게이트의
`tau_settle` 은 `/clock` 기준이다(bag 수신 시각으로 세면 시뮬레이션이 벽시계보다 느릴 때 실제 게이트보다 일찍 끝난다,
Codex 리뷰 #557). 각 메시지를 직전에 받은 주 시계 영역(`timing_integrity.clock_domains`, 메시지가 가장 많은 영역)의
`/clock` 값에 대응시킨다. 게이트 진행 타이머(10 Hz) 대신 위치 메시지마다 판정하는 근사는 남는다. 게이트가 결정 기록에 결정 시점 활동 상태
(`activity`)를 남기는 구성이면 그 값을 함께 출력해 대조한다.

실행 (컨테이너 안, ROS 2 환경):
  python3 scripts/check_gate_activity_smoke.py <trial_dir> [<trial_dir> …]
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / 'safety/tier2_gate'))
sys.path.insert(0, str(REPO / 'eval/runner'))

from tier2_gate.contradicts import Activity  # noqa: E402
from tier2_gate.state import GateSession  # noqa: E402
from tier2_gate.thresholds import DEFAULT  # noqa: E402

from eval_runner.timing_integrity import clock_domains  # noqa: E402

TOPICS = ('/tier2/decision', '/tier2/sensor/drone_position_enu', '/intent/target_waypoint', '/clock')


def sim_times(msgs):
    """메시지마다 직전 주 시계 영역 `/clock` 값 [s] (아직 없으면 None)."""
    clocks = [(i, m.clock.sec + m.clock.nanosec * 1e-9) for i, (_, topic, m) in enumerate(msgs)
              if topic == '/clock']
    if not clocks:
        raise RuntimeError('/clock 기록 없음 — 시뮬레이션 시각으로 정착 시간을 셀 수 없다')
    ids = clock_domains([v for _, v in clocks])
    main = max(set(ids), key=ids.count)
    main_clock = {i: v for (i, v), d in zip(clocks, ids) if d == main}
    out, cur = [], None
    for i in range(len(msgs)):
        cur = main_clock.get(i, cur)
        out.append(cur)
    return out


def read_bag(trial_dir: Path):
    import rosbag2_py
    from rclpy.serialization import deserialize_message
    from rosidl_runtime_py.utilities import get_message

    meta = next(trial_dir.rglob('metadata.yaml'), None)
    if meta is None:
        raise FileNotFoundError(f'{trial_dir}: bag 없음')
    reader = rosbag2_py.SequentialReader()
    reader.open(rosbag2_py.StorageOptions(uri=str(meta.parent), storage_id=''),
                rosbag2_py.ConverterOptions('', ''))
    types = {t.name: t.type for t in reader.get_all_topics_and_types()}
    missing = [t for t in TOPICS if t not in types]
    if missing:
        raise RuntimeError(f'{trial_dir.name}: 기록 토픽 없음 {missing} — #556 이전 구성의 bag?')
    reader.set_filter(rosbag2_py.StorageFilter(topics=list(TOPICS)))
    msgs = []
    while reader.has_next():
        topic, raw, t_ns = reader.read_next()
        msgs.append((t_ns * 1e-9, topic, deserialize_message(raw, get_message(types[topic]))))
    return msgs


def analyze(trial_dir: Path) -> None:
    msgs = read_bag(trial_dir)
    sim = sim_times(msgs)
    s = GateSession()
    t0 = next(v for v in sim if v is not None)
    wp_dists: list[float] = []      # 관측 진행 중 목표 지점까지 거리
    print(f'===== {trial_dir.name}  (eps_vp={DEFAULT.eps_vp} m, tau_settle={DEFAULT.tau_settle} s)')
    for (_, topic, m), t in zip(msgs, sim):
        if topic == '/clock' or t is None:
            continue
        rel = t - t0                 # 시뮬레이션 시각 [s]
        if topic == '/tier2/sensor/drone_position_enu':
            if len(m.data) >= 3:
                s.drone_pos_enu = (float(m.data[0]), float(m.data[1]), float(m.data[2]))
            before = s.activity
            if s.activity == Activity.INSPECT and s.viewpoint_enu is not None:
                wp_dists.append(math.dist(s.drone_pos_enu, s.viewpoint_enu))
            s.update_activity_progress(thresholds=DEFAULT, now=t)
            if before == Activity.INSPECT and s.activity == Activity.IDLE:
                d = math.dist(s.drone_pos_enu, s.viewpoint_enu) if s.viewpoint_enu else float('nan')
                print(f'  {rel:7.2f}s  관측 활동 종료 (목표 지점까지 {d:.3f} m)')
        elif topic == '/intent/target_waypoint':
            p = m.pose.position
            s.viewpoint_enu = (float(p.x), float(p.y), float(p.z))
            if s.activity == Activity.INSPECT:
                print(f'  {rel:7.2f}s  목표 지점 ({p.x:.2f}, {p.y:.2f}, {p.z:.2f})')
        else:
            d = json.loads(m.data)
            sigma, dec = d.get('sigma'), d.get('decision')
            # 게이트 기록 활동(결정 시점, #556 이후 bag 에만)과 재구성 값을 나란히 — 둘이 다르면 재구성 근사 문제.
            print(f'  {rel:7.2f}s  결정 {dec:<7} σ={str(sigma):<15} 활동={s.activity.name:<7} '
                  f'게이트기록={d.get("activity") or "-":<7} 위반={d.get("violations") or []}')
            if dec == 'accept':
                s.on_accept(sigma, d.get('theta') or {})
    if wp_dists:
        print(f'  관측 중 목표 지점 거리: 최근접 {min(wp_dists):.3f} m · 마지막 {wp_dists[-1]:.3f} m')
    print(f'  끝 활동 상태: {s.activity.name}')


def main(argv: list[str]) -> int:
    if not argv:
        print(__doc__)
        return 2
    for a in argv:
        analyze(Path(a))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
