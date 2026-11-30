"""시행별 EKF 원점 고도 ref_alt — `/fmu/out/vehicle_local_position_v1` 첫 메시지 (ADR-0051 D35 결과, 2026-11-30).

PX4 의 local 원점 고도(``ref_alt``)는 무장 전 원점 재설정(`sim/g1_offboard/g1_offboard/arming_gate.py`)이 정한 값으로
시행 안에서 바뀌지 않는다(200 번째 메시지까지 같은지 함께 낸다). supp2 참값으로 이 값이 EKF 수직 추정 오차를 가른다는 것을
확인했고(`refalt_fit.py`), 참값을 기록하지 않은 태그 16 시행에 같은 분류를 적용하려고 읽는다(`refalt_t16_report.py`).

사용(컨테이너 안, cwd = results/runs): python3 scan_refalt.py <out.csv> <run 폴더> [...]
"""
import csv
import sys
from pathlib import Path

import rosbag2_py
from rclpy.serialization import deserialize_message
from rosidl_runtime_py.utilities import get_message

TOPIC = '/fmu/out/vehicle_local_position_v1'
N_CHECK = 200


def main() -> None:
    w = csv.writer(open(sys.argv[1], 'w', newline=''))
    w.writerow(['run', 'backbone', 'trial_id', 'ref_alt', 'ref_alt_last', 'z_reset_counter', 'n_read'])
    for run in map(Path, sys.argv[2:]):
        for bb in sorted(p for p in run.iterdir() if p.is_dir() and not p.name.startswith('_')):
            for td in sorted(p for p in bb.iterdir() if p.is_dir()):
                meta = next(td.rglob('metadata.yaml'), None)
                if meta is None:
                    continue
                rd = rosbag2_py.SequentialReader()
                try:
                    rd.open(rosbag2_py.StorageOptions(uri=str(meta.parent), storage_id=''),
                            rosbag2_py.ConverterOptions('', ''))
                except Exception as e:  # noqa: BLE001
                    w.writerow([run.name, bb.name, td.name, '', '', '', f'open:{e}'[:60]])
                    continue
                rd.set_filter(rosbag2_py.StorageFilter(topics=[TOPIC]))
                types = {t.name: t.type for t in rd.get_all_topics_and_types()}
                if TOPIC not in types:
                    w.writerow([run.name, bb.name, td.name, '', '', '', 'no topic'])
                    continue
                cls = get_message(types[TOPIC])
                first = last = None
                n = 0
                while rd.has_next() and n < N_CHECK:
                    _, data, _ = rd.read_next()
                    m = deserialize_message(data, cls)
                    if first is None:
                        first = m
                    last = m
                    n += 1
                if first is None:
                    w.writerow([run.name, bb.name, td.name, '', '', '', 0])
                    continue
                w.writerow([run.name, bb.name, td.name, round(float(first.ref_alt), 5),
                            round(float(last.ref_alt), 5), int(last.z_reset_counter), n])
        print('done', run, flush=True)


if __name__ == '__main__':
    main()
