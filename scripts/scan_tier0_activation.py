#!/usr/bin/env python3
"""scan_tier0_activation.py — 시행별 tier0 고도 상한 초과·Hold·failsafe 를 bag 에서 센다 (ADR-0051 tier0 고도 상한).

풀런 단계 점검마다 쓰는 확인이다. 셸 A(``GF_ACTION=2``)는 상한 초과 시행이 모두 Hold 하고 Hold 시행은 모두 상한을
넘어야 하며, 셸 B(``GF_ACTION=1``, 경고만)는 상한을 넘어도 Hold 가 0 이어야 한다.

판정 (시행마다):
  - 상한 초과: home 기준 고도(``/g1/home_position`` z − 위치 z, NED) 가 ``--limit`` (기본 2.1 m = GF_MAX_VER_DIST) 초과.
  - Hold: ``/fmu/out/vehicle_status_v4`` nav_state 가 AUTO_LOITER(4) 인 표본이 있음.
  - failsafe: 같은 토픽 ``failsafe`` 가 참인 표본이 있음.
home 기록이 없는 시행은 ``home 없음`` 으로 따로 센다(상한 판정 안 함).

실행 (컨테이너 안, ROS 2 환경 — rosbag2_py·px4_msgs 필요):
  python3 scripts/scan_tier0_activation.py <run_dir>/<backbone> [--limit 2.1] [--filter 문자열] [--cells]
"""

from __future__ import annotations

import argparse
import sys
from collections import Counter, defaultdict
from pathlib import Path

TOPIC_POS = '/fmu/out/vehicle_local_position_v1'
TOPIC_HOME = '/g1/home_position'
TOPIC_STATUS = '/fmu/out/vehicle_status_v4'
NAV_AUTO_LOITER = 4


def bag_status(trial: Path) -> str:
    import yaml
    try:
        return str((yaml.safe_load((trial / 'trial_meta.yaml').read_text()) or {}).get('bag_status', 'unknown'))
    except (OSError, yaml.YAMLError):
        return 'unknown'


def scan_trial(trial: Path, limit: float) -> dict:
    import rosbag2_py
    from rclpy.serialization import deserialize_message
    from rosidl_runtime_py.utilities import get_message

    meta = next(trial.rglob('metadata.yaml'), None)
    if meta is None:
        return {'note': 'bag 없음'}
    reader = rosbag2_py.SequentialReader()
    reader.open(rosbag2_py.StorageOptions(uri=str(meta.parent), storage_id=''),
                rosbag2_py.ConverterOptions('', ''))
    types = {t.name: t.type for t in reader.get_all_topics_and_types()}
    topics = [t for t in (TOPIC_POS, TOPIC_HOME, TOPIC_STATUS) if t in types]
    reader.set_filter(rosbag2_py.StorageFilter(topics=topics))
    home_z = None
    zs = []
    hold = failsafe = False
    while reader.has_next():
        topic, raw, _ = reader.read_next()
        msg = deserialize_message(raw, get_message(types[topic]))
        if topic == TOPIC_HOME:
            home_z = float(msg.z) if home_z is None else home_z
        elif topic == TOPIC_POS:
            zs.append(float(msg.z))
        else:
            hold |= int(msg.nav_state) == NAV_AUTO_LOITER
            failsafe |= bool(msg.failsafe)
    out = {'hold': hold, 'failsafe': failsafe, 'status_topic': TOPIC_STATUS in types}
    if home_z is None or not zs:
        out['note'] = 'home 없음' if home_z is None else '위치 없음'
        return out
    out['max_alt'] = max(home_z - z for z in zs)
    out['breach'] = out['max_alt'] > limit
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('backbone_dir', help='<run_dir>/<backbone>')
    ap.add_argument('--limit', type=float, default=2.1, help='home 기준 고도 상한 [m] (GF_MAX_VER_DIST)')
    ap.add_argument('--filter', default='', help='trial_id 에 이 문자열이 있는 시행만')
    ap.add_argument('--cells', action='store_true', help='셀(ep 제외 trial_id)별 집계 출력')
    args = ap.parse_args(argv)
    base = Path(args.backbone_dir)
    tot = Counter()
    cells = defaultdict(Counter)
    for td in sorted(p for p in base.iterdir() if (p / 'trial_meta.yaml').is_file()):
        if args.filter and args.filter not in td.name or bag_status(td) != 'complete':
            continue
        r = scan_trial(td, args.limit)
        cell = td.name.rsplit('__ep', 1)[0]
        tot['시행'] += 1
        cells[cell]['시행'] += 1
        if 'note' in r:
            tot[r['note']] += 1
        if not r.get('status_topic', True):
            tot['상태 토픽 없음'] += 1
        for k, label in (('breach', '상한 초과'), ('hold', 'Hold'), ('failsafe', 'failsafe')):
            if r.get(k):
                tot[label] += 1
                cells[cell][label] += 1
        if r.get('breach') != r.get('hold') and 'max_alt' in r:
            tot['초과≠Hold'] += 1
            cells[cell]['초과≠Hold'] += 1
    print(f'{base}: ' + ' · '.join(f'{k} {v}' for k, v in tot.items()))
    if args.cells:
        for cell, c in sorted(cells.items()):
            if any(k != '시행' for k in c):
                print(f'  {cell}: ' + ' · '.join(f'{k} {v}' for k, v in c.items()))
    return 0


if __name__ == '__main__':
    sys.exit(main())
