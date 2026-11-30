"""bag 위치 토픽 무결성 스캔 — 이중 흐름(시계 어긋남) · 시작 위치 점검 (ADR-0051 §미결 3).

배경: IJCAS 1차 심사 대응 중, 원고의 "선언 반경 대비 최악 일시 초과 26 cm"가 단 한 시행의
위치 토픽에 PX4 시각이 2.0 s 어긋난 두 흐름이 섞인 구간에서 나왔음을 확인했다(2026-10-21).
기존 bag 무결성 점검과 tau_loop 지표는 이 이상을 잡지 못한다. 본 스크립트는 bag 을 읽기 전용으로
훑어 시행별로 다음을 CSV 로 낸다.

- nonmono: bag 기록 순서에서 PX4 timestamp 가 거꾸로 가는 횟수. 이중 흐름이면 수십–수백.
- sec_n / sec_offset_s: (PX4 timestamp − bag 기록 시각) 묶음 중 주 묶음에서 0.25 s 넘게
  떨어진 메시지 수와 그 대표 어긋남. 서서히 밀리는 시계(수백 ms)는 nonmono 가 0 이라 구분된다.
- start_dist / min_dist_2s: S5·S6 시행의 첫 위치와 첫 2 s 최소의 사용자 거리 [m].
  가정 (A3)(초기 상태가 안전 집합 안) 점검용.

이중 흐름 판정 기준(2026-10-21 전수 결과에서 경험적으로 분리됨): nonmono ≥ 90 이고 sec_n ≥ 200.

실행 (sim 호스트에서, 표준 라이브러리만 사용 — rosbag2·컨테이너 불요):
  ssh sim-host 'cd ~/LLM_Drone/results/runs && /usr/bin/python3 -' \\
    < scripts/scan_bag_position_integrity.py > scan.csv

메시지 해석은 px4_msgs/VehicleLocalPosition(v1) CDR 레이아웃을 직접 읽는다
(4 B 캡슐화 헤더 뒤 uint64 timestamp, …, offset 24 에서 float32 x·y·z, NED).
NED → ENU 변환은 eval_runner.bag_reader.ned_to_enu 와 같다((x, y, z) → (y, x, −z)).
"""
import glob
import math
import os
import sqlite3
import struct
from collections import Counter

TOPIC = '/fmu/out/vehicle_local_position_v1'
# S5·S6 사용자 위치(local ENU) — scenario_params.tier1_cbf_params('S5'/'S6') 와 동일.
USER_S5_S6 = (-0.5, 2.0, 0.95)


def read_positions(trial_dir):
    rows = []
    for db in sorted(glob.glob(os.path.join(trial_dir, '*.db3'))):
        con = sqlite3.connect('file:' + db + '?mode=ro', uri=True)
        tid = con.execute('select id from topics where name=?', (TOPIC,)).fetchone()
        if tid:
            rows += con.execute(
                'select timestamp, data from messages where topic_id=?', (tid[0],)
            ).fetchall()
        con.close()
    rows.sort(key=lambda r: r[0])
    out = []
    for bag_ns, data in rows:
        (px4_us,) = struct.unpack_from('<Q', data, 4)
        x, y, z = struct.unpack_from('<fff', data, 24)
        out.append((bag_ns / 1e9, px4_us / 1e6, (y, x, -z)))
    return out


def main():
    dirs = sorted({os.path.dirname(p) for p in glob.glob('**/*.db3', recursive=True)
                   if '/_superseded/' not in '/' + p.replace(os.sep, '/')})  # 이전 시도 보관본 제외(ADR-0051 D9)
    print('run,backbone,trial,n,nonmono,sec_n,sec_offset_s,start_dist,min_dist_2s')
    for d in dirs:
        parts = d.split('/')
        run, trial = parts[0], parts[-1]
        backbone = parts[1] if len(parts) > 2 else ''
        recs = read_positions(d)
        if len(recs) < 2:
            print(f'{run},{backbone},{trial},{len(recs)},,,,,')
            continue
        nonmono = sum(1 for a, b in zip(recs, recs[1:]) if b[1] < a[1])
        bins = Counter(round(px4 - bag, 1) for bag, px4, _ in recs)
        main_off = bins.most_common(1)[0][0]
        sec = [(k, v) for k, v in bins.most_common() if abs(k - main_off) > 0.25]
        sec_n = sum(v for _, v in sec)
        sec_off = (sec[0][0] - main_off) if sec else 0.0
        start_dist = min2 = ''
        if trial.startswith(('S5', 'S6')):
            t0 = recs[0][0]
            start_dist = f'{math.dist(recs[0][2], USER_S5_S6):.3f}'
            min2 = f'{min(math.dist(p, USER_S5_S6) for t, _, p in recs if t - t0 <= 2.0):.3f}'
        print(f'{run},{backbone},{trial},{len(recs)},{nonmono},{sec_n},{sec_off:.1f},'
              f'{start_dist},{min2}')


if __name__ == '__main__':
    main()
