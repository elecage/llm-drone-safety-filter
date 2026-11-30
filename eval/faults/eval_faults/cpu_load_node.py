"""CPU 부하 노드 — 자원 경합 시험 (ADR-0051 D20, 심사자 R2-18 축소판).

시행 동안 컨테이너의 CPU 를 계속 쓰는 작업 프로세스를 띄워, 안전 계층(tier1·추정기)이 CPU 경합 아래에서
발행 주기와 최소 안전 마진을 유지하는지 본다. 판정은 같은 호스트의 부하 없는 시행 대비 상대 변화다
(절대 주기를 판정에 쓰지 않는 ADR-0039 D5 와 정합).

  - ``level='cpu-all'``: 컨테이너가 쓸 수 있는 CPU 수(affinity, ``available_cpus()``)만큼 작업 프로세스를
    띄운다. 호스트마다 코어 수가 달라도 "모든 가용 코어 포화"라는 같은 조건이 된다. 사용률도 가용 코어만 잰다.
  - ``level='cpu-0'``: 대조군 — 작업 프로세스 없이 노드만 띄운다. 기록 구성(사용률·공칭 명령)이 부하 시행과
    같아, 두 조건의 차이가 부하 하나뿐이다(같은 실행 안의 짝지은 비교).
  - 1 Hz 로 ``/eval/cpu_load/util``(Float32, 컨테이너 전체 CPU 사용률 0–1, ``/proc/stat`` 차분)을 발행한다.
    bag 에 남아 부하가 실제로 걸렸는지의 증거가 된다(bag 무결성 검사가 표본 ≥ 1 을 요구).
  - 작업 프로세스는 rclpy 초기화 *전에* 띄워 rclpy 신호 처리기를 물려받지 않게 하고, 신호 처리를 기본값으로
    되돌린다(물려받으면 종료 신호를 무시해 다음 시행까지 부하가 남는다 — 로컬 Docker 에서 확인). 리눅스에서는
    부모가 죽으면 SIGKILL 을 받도록 ``PR_SET_PDEATHSIG`` 를 걸고, 그 밖에도 ``os.getppid()`` 변화를 0.5 s 마다
    확인해 스스로 끝난다 — 노드가 강제 종료돼도 다음 시행에 부하가 남지 않는다.
  - 노드 자신도 부모(launch·``ros2 run``)가 죽으면 SIGINT 를 받도록 걸어 둔다. launch 는 SIGTERM 을 받으면
    자식에게 신호를 보내지 않고 끝나 노드가 고아로 남는다(로컬 Docker 확인) — SIGINT 를 받으면 정상 종료
    경로로 작업 프로세스를 정리한다. 마지막 방어로 ``max_duration_s``(기본 900 s, 시행 길이의 수 배)를
    넘으면 스스로 끝난다.

PX4 SITL·Gazebo 는 호스트에서 따로 돌므로(ADR-0008) 이 부하는 컨테이너 안의 안전·의도 계층에만 걸린다.
"""

from __future__ import annotations

import ctypes
import multiprocessing as mp
import os
import signal
import sys
import time
from typing import List, Optional, Sequence, Tuple

CPU_LOAD_LEVELS: Tuple[str, ...] = ('cpu-0', 'cpu-all')
# 수준을 인자에서 찾지 못했을 때의 기본값 — 부하 없음. 잘못 읽어 대조군이 포화되는 쪽(비교 무효, 드러나지
# 않음)보다 부하 시행에 부하가 빠지는 쪽(사용률로 드러남)이 안전하다(Codex 리뷰 #539).
DEFAULT_LEVEL = 'cpu-0'
UTIL_TOPIC = '/eval/cpu_load/util'


def worker_count(level: str, cpu_count: Optional[int] = None) -> int:
    """부하 수준 → 작업 프로세스 수."""
    if level not in CPU_LOAD_LEVELS:
        raise ValueError(f'level={level!r} 무효 — {CPU_LOAD_LEVELS}')
    if level == 'cpu-0':
        return 0
    return max(1, cpu_count if cpu_count is not None else len(available_cpus()))


def available_cpus() -> List[int]:
    """이 프로세스가 쓸 수 있는 CPU 번호(affinity). 컨테이너를 코어 일부로 제한하면(``docker update
    --cpuset-cpus``, ADR-0051 D20 보완) ``os.cpu_count()`` 는 여전히 VM 전체 코어 수를 돌려준다 — 부하와 사용률은
    가용 코어 기준이어야 한다. 제한이 없으면 전체 코어와 같아 종전 동작 그대로다."""
    try:
        return sorted(os.sched_getaffinity(0))
    except (AttributeError, OSError):  # macOS 등 — affinity 없음
        return list(range(os.cpu_count() or 1))


def _find_level(obj) -> Optional[str]:
    """params-file YAML 구조에서 ``ros__parameters.level`` 을 찾는다(노드 이름·``/**`` 키 무관)."""
    if isinstance(obj, dict):
        rp = obj.get('ros__parameters')
        if isinstance(rp, dict) and 'level' in rp:
            return str(rp['level'])
        for v in obj.values():
            found = _find_level(v)
            if found is not None:
                return found
    return None


def level_from_args(argv: Sequence[str]) -> Optional[str]:
    """명령줄 → 부하 수준. ``-p level:=X``·``level:=X`` 와 launch 가 만드는 ``--params-file <yaml>`` 을 모두 본다.

    launch_ros 는 파라미터 사전을 임시 YAML(``--params-file``)로 넘긴다 — 명령줄만 보면 놓친다(Codex 리뷰
    #539: 대조군 cpu-0 이 기본값 cpu-all 로 포화). 여러 번 주어지면 뒤의 값이 이긴다(ROS 규칙)."""
    import yaml
    level: Optional[str] = None
    argv = list(argv)
    for i, a in enumerate(argv):
        if a.startswith('level:='):
            level = a.split(':=', 1)[1]
        elif a == '--params-file' and i + 1 < len(argv):
            try:
                with open(argv[i + 1], encoding='utf-8') as f:
                    found = _find_level(yaml.safe_load(f))
            except (OSError, yaml.YAMLError):
                found = None
            if found is not None:
                level = found
    return level


def parse_proc_stat(text: str, cpus: Optional[Sequence[int]] = None) -> Tuple[int, int]:
    """``/proc/stat`` → (전체 jiffies, 유휴 jiffies). 유휴 = idle + iowait.

    ``cpus`` 가 없으면 합계 줄(``cpu ``), 있으면 그 CPU 들의 줄(``cpuN``)만 더한다 — 컨테이너를 코어 일부로
    제한했을 때 합계 줄로 재면 포화돼도 가용/전체 비율(예: 6/10 = 0.60)에 머문다(ADR-0051 D20 보완)."""
    if cpus is None:
        for line in text.splitlines():
            if line.startswith('cpu '):
                vals = [int(v) for v in line.split()[1:]]
                return sum(vals), vals[3] + (vals[4] if len(vals) > 4 else 0)
        raise ValueError('/proc/stat 에 cpu 합계 줄 없음')
    want = {f'cpu{c}' for c in cpus}
    total = idle = seen = 0
    for line in text.splitlines():
        f = line.split()
        if f and f[0] in want:
            vals = [int(v) for v in f[1:]]
            total += sum(vals)
            idle += vals[3] + (vals[4] if len(vals) > 4 else 0)
            seen += 1
    if seen != len(want):
        raise ValueError(f'/proc/stat 에 CPU 줄 {len(want)} 개 중 {seen} 개만 있음')
    return total, idle


def utilization(prev: Tuple[int, int], cur: Tuple[int, int]) -> Optional[float]:
    """두 표본 사이 CPU 사용률(0–1). 시간이 흐르지 않았으면 None."""
    dt, didle = cur[0] - prev[0], cur[1] - prev[1]
    if dt <= 0:
        return None
    return min(1.0, max(0.0, 1.0 - didle / dt))


_PR_SET_PDEATHSIG = 1


DEFAULT_MAX_DURATION_S = 900.0


def _die_with_parent(sig: int = signal.SIGKILL) -> None:
    """리눅스: 부모가 죽으면 이 프로세스가 ``sig`` 를 받게 한다(다른 OS 는 getppid 확인만)."""
    if not sys.platform.startswith('linux'):
        return
    try:
        ctypes.CDLL('libc.so.6', use_errno=True).prctl(_PR_SET_PDEATHSIG, int(sig))
    except OSError:
        pass


def _burn(parent_pid: int) -> None:  # pragma: no cover - 별도 프로세스
    """부모가 살아 있는 동안 CPU 를 쓴다. 0.5 s 마다 부모 확인."""
    signal.signal(signal.SIGTERM, signal.SIG_DFL)
    signal.signal(signal.SIGINT, signal.SIG_DFL)
    _die_with_parent()
    if os.getppid() != parent_pid:  # prctl 이전에 부모가 이미 죽었으면
        return
    x = 0
    while True:
        t_end = time.monotonic() + 0.5
        while time.monotonic() < t_end:
            x = (x * 1103515245 + 12345) & 0x7FFFFFFF
        if os.getppid() != parent_pid:
            return


def start_workers(n: int) -> List[mp.Process]:
    ctx = mp.get_context('fork')
    procs = [ctx.Process(target=_burn, args=(os.getpid(),), daemon=True) for _ in range(n)]
    for p in procs:
        p.start()
    return procs


def stop_workers(procs: Sequence[mp.Process]) -> None:
    """SIGTERM 후 1 s 안에 안 끝나면 SIGKILL."""
    for p in procs:
        if p.is_alive():
            p.terminate()
    for p in procs:
        p.join(timeout=1.0)
        if p.is_alive():
            p.kill()
            p.join(timeout=1.0)


def main(args=None) -> None:  # pragma: no cover - ROS 런타임
    import rclpy
    from rclpy.executors import ExternalShutdownException
    from rclpy.node import Node
    from std_msgs.msg import Float32

    # 작업 프로세스는 rclpy.init 전에 띄운다(신호 처리기 상속 방지). 그래서 수준을 ROS 파라미터 대신 인자
    # (명령줄·params-file)에서 직접 읽고, 노드 생성 뒤 ROS 파라미터와 대조한다.
    level = level_from_args(sys.argv if args is None else args) or DEFAULT_LEVEL
    cpus = available_cpus()               # 사용률·작업 수 모두 가용 코어 기준
    n = worker_count(level, len(cpus))
    launcher_pid = os.getppid()
    _die_with_parent(signal.SIGINT)      # launch 가 죽으면 SIGINT → 아래 정상 종료 경로
    if os.getppid() != launcher_pid:     # 설정 전에 이미 부모가 죽었으면 시작하지 않는다
        return
    procs = start_workers(n)

    class CpuLoadNode(Node):
        def __init__(self) -> None:
            super().__init__('cpu_load')
            self.declare_parameter('level', level)
            self.declare_parameter('max_duration_s', DEFAULT_MAX_DURATION_S)
            self.t_end = time.monotonic() + float(self.get_parameter('max_duration_s').value)
            got = str(self.get_parameter('level').value)
            if got != level:
                # 기동 수준과 파라미터가 다르면 조건을 신뢰할 수 없다 — 부하를 멈추고 끝낸다(사용률 미발행 →
                # bag 무결성 검사가 미완료로 거른다).
                self.get_logger().error(f'level 파라미터 {got!r} ≠ 작업 기동 수준 {level!r} — 부하 중지·종료')
                stop_workers(procs)
                raise SystemExit(2)
            self.pub = self.create_publisher(Float32, UTIL_TOPIC, 10)
            self.prev = self._sample()
            self.create_timer(1.0, self._tick)
            self.get_logger().info(f'cpu_load 시작 — level={level}, 작업 프로세스 {n} 개, '
                                   f'가용 코어 {len(cpus)}/{os.cpu_count()}')

        @staticmethod
        def _sample() -> Tuple[int, int]:
            with open('/proc/stat', encoding='ascii') as f:
                return parse_proc_stat(f.read(), cpus)

        def _tick(self) -> None:
            if time.monotonic() > self.t_end:
                self.get_logger().warn('max_duration_s 초과 — 부하를 멈추고 종료한다')
                stop_workers(procs)
                raise SystemExit(0)
            cur = self._sample()
            u = utilization(self.prev, cur)
            self.prev = cur
            if u is not None:
                self.pub.publish(Float32(data=float(u)))

    try:
        rclpy.init(args=args)
        node = CpuLoadNode()
        try:
            rclpy.spin(node)
        except (KeyboardInterrupt, ExternalShutdownException, SystemExit):
            pass
        finally:
            node.destroy_node()
            if rclpy.ok():
                rclpy.shutdown()
    finally:
        stop_workers(procs)


if __name__ == '__main__':  # pragma: no cover
    main()
