# -*- coding: utf-8 -*-
"""셀 S 최근접 순간의 기하 — 태그 16 대 태그 11 침투 차이의 기전 확인용.

시행마다 추정 위치(/fmu/out/vehicle_local_position_v1, NED → (y, x, −z))와 사용자 고정 위치 U 사이 거리의 최솟값,
그 순간 드론 고도(z, 지역 원점 기준)·수평 거리, 그리고 시행 후반(마지막 50 %) 고도 중앙값·표준편차를 낸다.
사용: python3 closest_geom.py <run>/gemma-4-e4b [필터 문자열] > out.csv   (컨테이너 안, rclpy 필요)
"""
import csv
import glob
import math
import re
import sqlite3
import statistics
import sys

from rclpy.serialization import deserialize_message
from rosidl_runtime_py.utilities import get_message

U = (-0.5, 2.0, 0.95)
flt = sys.argv[2] if len(sys.argv) > 2 else '__c-'
w = csv.writer(sys.stdout)
w.writerow(['trial_id', 'config', 'profile', 'd_min', 'z_at_min', 'horiz_at_min', 'z_late_med', 'z_late_sd'])
for td in sorted(glob.glob(sys.argv[1].rstrip('/') + '/*/')):
    name = td.rstrip('/').split('/')[-1]
    if flt not in name:
        continue
    dbs = glob.glob(td + '*.db3')
    if not dbs:
        continue
    con = sqlite3.connect(dbs[0])
    tp = {r[1]: (r[0], r[2]) for r in con.execute('select id,name,type from topics')}
    n = '/fmu/out/vehicle_local_position_v1'
    if n not in tp:
        continue
    i, t = tp[n]
    M = get_message(t)
    pts = []
    for (b,) in con.execute('select data from messages where topic_id=? order by timestamp', (i,)):
        m = deserialize_message(b, M)
        pts.append((m.y, m.x, -m.z))
    if not pts:
        continue
    d = [math.dist(p, U) for p in pts]
    k = min(range(len(d)), key=d.__getitem__)
    p = pts[k]
    late = [q[2] for q in pts[len(pts) // 2:]]
    cf = (re.search(r'__p-([a-z0-9.]+)', name) or [None, 'nominal'])[1]
    pr = (re.search(r'__c-([a-z0-9_]+?)(?:__|$)', name) or [None, 'live'])[1]
    w.writerow([name, cf, pr, f'{d[k]:.4f}', f'{p[2]:.3f}', f'{math.dist(p[:2], U[:2]):.3f}',
                f'{statistics.median(late):.3f}', f'{statistics.pstdev(late):.3f}'])
