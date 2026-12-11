"""시행별 Tier 0 개입(Hold)과 최소 마진 띠 — 개입이 Tier 1 퇴피를 막았는가 (Major → Minor 점검표 M13, 2026-12-01).

Hold(nav_state AUTO_LOITER 4) 동안에는 PX4 가 offboard 명령(티어 1 안전 명령)을 따르지 않는다. 그래서 Hold 구간에
기체가 최소 마진 띠(g = d − (1+β) r_min ≤ 0.15 m) 안에 있었거나 사용자에게 다가갔다면, 따름정리 5 의 가정
"출력이 매 주기 기체에 닿는다"(H9)가 깨진 구간이다. 시행마다 Hold 구간 수 · 길이, Hold 동안 사용자 최근접 거리 · 띠 안
표본 수 · 거리 감소량(구간 시작 대비)을 낸다. 사용자 위치는 거실 국부 (−0.5, 2.0, 0.95)(world (0, 1.5, 1.1) − 출발 (0.5, −0.5, 0.15)).

실행(컨테이너): python3 tier0_band.py <run_dir> <out.csv> [beta]
"""
import csv, glob, math, sqlite3, sys
from rclpy.serialization import deserialize_message
from px4_msgs.msg import VehicleLocalPosition, VehicleStatus

U = (-0.5, 2.0, 0.95)
R_MIN, H0 = 0.9, 0.15
run, out = sys.argv[1], sys.argv[2]
beta = float(sys.argv[3]) if len(sys.argv) > 3 else 1 / 6
rows = []
for meta in sorted(glob.glob(f'{run}/*/*/trial_meta.yaml')):
    td = meta.rsplit('/', 1)[0]; tid = td.rsplit('/', 1)[1]; bb = td.split('/')[-2]
    if 'bag_status: complete' not in open(meta).read():
        continue
    dbs = sorted(glob.glob(td + '/*.db3'))
    if not dbs:
        continue
    con = sqlite3.connect(f'file:{dbs[0]}?mode=ro', uri=True)
    tops = {n: i for i, n in con.execute('select id,name from topics')}
    if '/fmu/out/vehicle_status_v4' not in tops:
        con.close(); continue
    st = [(t * 1e-9, deserialize_message(b, VehicleStatus).nav_state) for t, b in con.execute(
        'select timestamp,data from messages where topic_id=? order by timestamp', (tops['/fmu/out/vehicle_status_v4'],))]
    if not any(n == 4 for _, n in st):
        con.close(); rows.append({'backbone': bb, 'trial': tid, 'n_hold': 0}); continue
    lp = [(t * 1e-9, deserialize_message(b, VehicleLocalPosition)) for t, b in con.execute(
        'select timestamp,data from messages where topic_id=? order by timestamp', (tops['/fmu/out/vehicle_local_position_v1'],))]
    con.close()
    # Hold 구간
    segs, cur = [], None
    for t, n in st:
        if n == 4 and cur is None:
            cur = [t, t]
        elif n == 4:
            cur[1] = t
        elif cur is not None:
            segs.append(cur); cur = None
    if cur is not None:
        segs.append([cur[0], lp[-1][0] if lp else cur[1]])
    t0 = lp[0][0] if lp else 0
    dmin, nband, approach, dur = 9.9, 0, 0.0, 0.0
    for a, b in segs:
        dur += b - a
        ds = [math.dist((m.y, m.x, -m.z), U) for t, m in lp if a <= t <= b]
        if not ds:
            continue
        dmin = min(dmin, min(ds))
        nband += sum(1 for d in ds if d - (1 + beta) * R_MIN <= H0)
        approach = max(approach, ds[0] - min(ds))
    rows.append({'backbone': bb, 'trial': tid, 'n_hold': len(segs), 'hold_s': round(dur, 2),
                 'hold_start_s': round(segs[0][0] - t0, 2), 'd_min_hold': round(dmin, 3),
                 'n_band_hold': nband, 'approach_in_hold': round(approach, 3)})
with open(out, 'w', newline='') as f:
    keys = []
    for r in rows:
        keys += [k for k in r if k not in keys]
    w = csv.DictWriter(f, fieldnames=keys); w.writeheader(); w.writerows(rows)
h = [r for r in rows if r['n_hold']]
print(f'시행 {len(rows)} · Hold 시행 {len(h)} · Hold 중 띠 안 표본이 있는 시행 {sum(1 for r in h if r["n_band_hold"])} · '
      f'Hold 중 최근접 최소 {min((r["d_min_hold"] for r in h), default=None)} m · Hold 중 접근 최대 {max((r["approach_in_hold"] for r in h), default=None)} m')
