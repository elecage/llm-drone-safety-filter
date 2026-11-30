# -*- coding: utf-8 -*-
"""W27 벽 접촉 판정 — 드론 충돌 상자 바깥 면과 거실 북쪽 벽 면 사이 틈(시간별, 태그 16 Q3).

사용(컨테이너): python3 wall_gap.py <trial_dir> [t_from_s t_to_s]
- 위치: /fmu/out/vehicle_local_position_v1 (NED → 월드 ENU: x_w = y_ned + 0.5, y_w = x_ned − 0.5, 출발 위치 (0.5, −0.5)
  는 `scripts/run_native_sitl_livingroom.sh` PX4_GZ_MODEL_POSE·`sim/models/px4vision_indoor/model.sdf` 와 같음).
- 기수: 같은 메시지의 heading [rad, NED 북 기준 시계 방향].
- 기체 충돌 형상: `sim/models/px4vision_indoor/model.sdf` 몸체 상자 0.47 × 0.47 m, 로터 원판 반지름 0.128 m 중심
  (±0.0935, ±0.107). 월드 y 방향 반폭 = 상자 0.235(|cos ψ|+|sin ψ|) 와 로터 바깥 끝 중 큰 값.
- 벽: `sim/worlds/livingroom_base.sdf` wall_north 중심 y 2.05, 두께 0.1 → 방 쪽 면 y 2.0 m.
틈 ≤ 0 이면 접촉(또는 충돌 형상 겹침).
"""
import glob
import math
import sqlite3
import sys

from rclpy.serialization import deserialize_message
from rosidl_runtime_py.utilities import get_message

WALL_Y = 2.0
SPAWN = (0.5, -0.5)
BOX_H = 0.235
ROTORS = [(0.0935, -0.107), (-0.0935, 0.107), (0.0935, 0.107), (-0.0935, -0.107)]
R_ROTOR = 0.128

td = sys.argv[1].rstrip('/') + '/'
a = float(sys.argv[2]) if len(sys.argv) > 2 else 0.0
b = float(sys.argv[3]) if len(sys.argv) > 3 else 1e9
db = glob.glob(td + '*.db3')[0]
c = sqlite3.connect(f'file:{db}?mode=ro', uri=True)
tp = {r[1]: (r[0], r[2]) for r in c.execute('select id,name,type from topics')}
i, t = tp['/fmu/out/vehicle_local_position_v1']
M = get_message(t)
rows = c.execute('select timestamp,data from messages where topic_id=? order by timestamp', (i,)).fetchall()
t0 = rows[0][0]


def half_y(psi_ned):
    # 월드 ENU 에서 기체 x(앞) 축 방향각 = π/2 − ψ. 몸체 상자·로터 끝의 월드 y 최대 돌출.
    th = math.pi / 2 - psi_ned
    ct, st = math.cos(th), math.sin(th)
    box = BOX_H * (abs(ct) + abs(st))
    rot = max(bx * st + by * ct for bx, by in ROTORS) + R_ROTOR
    return max(box, rot)


out = []
for ts, data in rows:
    s = (ts - t0) / 1e9
    if s < a or s > b:
        continue
    m = deserialize_message(data, M)
    yw = float(m.x) + SPAWN[1]
    zw = -float(m.z)
    hy = half_y(float(m.heading))
    out.append((s, yw, zw, math.degrees(float(m.heading)), hy, WALL_Y - (yw + hy)))
print(f'== {td.rstrip("/").split("/")[-1]}  구간 {a}–{b} s  표본 {len(out)}')
g = min(out, key=lambda r: r[5])
print(f'   틈 최소 {g[5]:+.3f} m @ {g[0]:.2f} s (월드 y {g[1]:.3f}, 기수 {g[3]:.1f}°, 반폭 {g[4]:.3f})')
print(f'   틈 ≤ 0.01 m 표본 {sum(r[5] <= 0.01 for r in out)} / {len(out)}')
nxt = a
for s, yw, zw, hd, hy, gap in out:
    if s >= nxt:
        print(f'   {s:6.2f} s  y_w {yw:.3f}  z {zw:.3f}  기수 {hd:7.1f}°  반폭 {hy:.3f}  틈 {gap:+.3f}')
        nxt += 2.0
