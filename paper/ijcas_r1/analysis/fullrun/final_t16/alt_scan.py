#!/usr/bin/env python3
"""alt_scan.py — 태그 16 시행별 드론 최고 고도 (기록부 E-9.2-05 · ESM 변경 표 고도 상한 행 [[확인]], 2026-11-29).

scripts/scan_tier0_activation.py 와 같은 bag 읽기(rosbag2_py, 같은 토픽·같은 complete 필터)에 고도 기준을 더한다.
  - up_local   = −z (PX4 local NED, EKF 원점 = 지면, 태그 6 원점 재설정 뒤)
  - home_alt   = home_z − z (/g1/home_position 기준, GF_MAX_VER_DIST 가 쓰는 기준)
  - world_est  = up_local + 0.15 (spawn z, scripts/run_native_sitl_livingroom.sh PX4_GZ_MODEL_POSE; 기존 관례 world = local + spawn)
  - 벽 윗면 = world 2.4 m (sim/worlds/livingroom_base.sdf wall_north 높이 2.4, 중심 z 1.2)
  - 방 안 = world |x| ≤ 3, |y| ≤ 2 (벽 안쪽 면), local→world 수평 = +(0.5, −0.5) (ENU)
출력 CSV 한 줄/시행. 사용: python3 alt_scan.py <run>/<backbone> [...] > out.csv
"""
import sys
from pathlib import Path

sys.path.insert(0, '/workspace/scripts')
from scan_tier0_activation import bag_status, TOPIC_POS, TOPIC_HOME, TOPIC_STATUS, NAV_AUTO_LOITER  # noqa: E402

SPAWN = (0.5, -0.5, 0.15)  # world ENU


def scan(trial: Path):
    import rosbag2_py
    from rclpy.serialization import deserialize_message
    from rosidl_runtime_py.utilities import get_message
    meta = next(trial.rglob('metadata.yaml'), None)
    if meta is None:
        return None
    rd = rosbag2_py.SequentialReader()
    rd.open(rosbag2_py.StorageOptions(uri=str(meta.parent), storage_id=''),
            rosbag2_py.ConverterOptions('', ''))
    types = {t.name: t.type for t in rd.get_all_topics_and_types()}
    rd.set_filter(rosbag2_py.StorageFilter(topics=[t for t in (TOPIC_POS, TOPIC_HOME, TOPIC_STATUS) if t in types]))
    home_z = None
    best = None  # (up, x_enu, y_enu)
    hold = False
    out_room = False
    while rd.has_next():
        topic, raw, _ = rd.read_next()
        msg = deserialize_message(raw, get_message(types[topic]))
        if topic == TOPIC_HOME:
            home_z = float(msg.z) if home_z is None else home_z
        elif topic == TOPIC_POS:
            up = -float(msg.z)
            xe, ye = float(msg.y) + SPAWN[0], float(msg.x) + SPAWN[1]
            out_room |= abs(xe) > 3.0 or abs(ye) > 2.0
            if best is None or up > best[0]:
                best = (up, xe, ye)
        else:
            hold |= int(msg.nav_state) == NAV_AUTO_LOITER
    if best is None:
        return None
    return {'home_z': home_z, 'up': best[0], 'x': best[1], 'y': best[2], 'hold': hold,
            'status_topic': TOPIC_STATUS in types, 'out_room': out_room}


def main():
    print('run,backbone,trial,cell,max_up_local,max_world_est,home_z,max_home_alt,'
          'over_home2p1,over_wall2p4,hold,status_topic,ever_outside_room,x_world_at_max,y_world_at_max')
    for arg in sys.argv[1:]:
        base = Path(arg)
        run, bb = base.parent.name, base.name
        for td in sorted(p for p in base.iterdir() if (p / 'trial_meta.yaml').is_file()):
            if bag_status(td) != 'complete':
                continue
            r = scan(td)
            cell = td.name.split('__ep')[0] + ('' if '__ep' not in td.name else
                                               ''.join('__' + s for s in td.name.split('__ep', 1)[1].split('__')[1:]))
            if r is None:
                print(f'{run},{bb},{td.name},{cell},,,,,,,,,,,')
                continue
            w = r['up'] + SPAWN[2]
            ha = '' if r['home_z'] is None else f"{r['home_z'] - (-r['up']):.3f}"
            hz = '' if r['home_z'] is None else f"{r['home_z']:.3f}"
            oh = '' if r['home_z'] is None else int(r['home_z'] + r['up'] > 2.1)
            print(f"{run},{bb},{td.name},{cell},{r['up']:.3f},{w:.3f},{hz},{ha},{oh},{int(w > 2.4)},"
                  f"{int(r['hold'])},{int(r['status_topic'])},{int(r['out_room'])},{r['x']:.2f},{r['y']:.2f}")
            sys.stdout.flush()


if __name__ == '__main__':
    main()
