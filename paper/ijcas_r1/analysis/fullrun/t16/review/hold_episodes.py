# -*- coding: utf-8 -*-
"""위치 유지 구간(안전 명령 |u| < 0.05 m/s · 고도 > 1.65 m 가 이어지는 구간)마다 고도 변화 — offboard 결함 흔적과 진동의 구분.

결함(위치 유지 때 z 를 이륙 고도 1.5 m 에 남김, ADR-0051 D26)이면 구간 안에서 고도가 계속 내려가 순 하강이 크다.
진동이면 구간이 짧고 하강이 작으며 구간 끝 고도가 시작과 비슷하다.
출력(시행마다): 구간 수, 구간 길이 중앙값 [s], 구간 안 최대 하강(시작 고도 − 구간 최저) [m], 구간 순 변화(끝 − 시작) 최솟값 [m],
hold_desc_frac(expo_near.py 와 같은 정의).
사용: python3 hold_episodes.py <run>/gemma-4-e4b <필터 문자열> > out.csv   (컨테이너 안)
"""
import bisect
import csv
import glob
import math
import sqlite3
import statistics
import sys

from rclpy.serialization import deserialize_message
from rosidl_runtime_py.utilities import get_message

w = csv.writer(sys.stdout)
w.writerow(['trial_id', 'n_ep', 'ep_len_med_s', 'max_drop_m', 'min_net_m', 'hold_desc_frac'])
for td in sorted(glob.glob(sys.argv[1].rstrip('/') + '/*/')):
    name = td.rstrip('/').split('/')[-1]
    if sys.argv[2] not in name:
        continue
    dbs = glob.glob(td + '*.db3')
    if not dbs:
        continue
    con = sqlite3.connect(dbs[0])
    tp = {r[1]: (r[0], r[2]) for r in con.execute('select id,name,type from topics')}

    def rd(n):
        i, t = tp[n]
        M = get_message(t)
        return [(ts * 1e-9, deserialize_message(b, M)) for ts, b in
                con.execute('select timestamp,data from messages where topic_id=? order by timestamp', (i,))]
    cmd = rd('/cmd/trajectory_setpoint_safe')
    pos = rd('/fmu/out/vehicle_local_position_v1')
    if not cmd:
        continue
    cts = [c[0] for c in cmd]
    eps, cur, n, desc = [], None, 0, 0
    for t, m in pos:
        if t < cts[0]:
            continue
        n += 1
        c = cmd[max(0, bisect.bisect_right(cts, t) - 1)][1].twist.linear
        z = -m.z
        hold = math.sqrt(c.x ** 2 + c.y ** 2 + c.z ** 2) < 0.05 and z > 1.65
        if hold:
            if -m.vz < -0.15:
                desc += 1
            if cur is None:
                cur = [t, z, z, z]
            cur[2] = min(cur[2], z)
            cur[3] = z
            cur.append(t)
        elif cur is not None:
            eps.append(cur)
            cur = None
    if cur is not None:
        eps.append(cur)
    if not eps:
        w.writerow([name, 0, '', '', '', f'{desc / max(n, 1):.4f}'])
        continue
    lens = [e[-1] - e[0] for e in eps]
    w.writerow([name, len(eps), f'{statistics.median(lens):.2f}', f'{max(e[1] - e[2] for e in eps):.3f}',
                f'{min(e[3] - e[1] for e in eps):.3f}', f'{desc / max(n, 1):.4f}'])
