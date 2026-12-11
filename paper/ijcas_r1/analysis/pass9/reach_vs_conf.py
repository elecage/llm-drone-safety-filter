# -*- coding: utf-8 -*-
"""관측 지점 첫 도달 시각과 신뢰도 하락 시각 비교 (모의 재심사 9 회차 1 m7 · 2 m7).

질문: 오검출 후보 셀(표 S12)은 낮은 중앙 신뢰도에서도 대부분 성공했고, 후보 분포 셀(표 S9)의 두 후보 s1≈0.1 은
비슷한 평균 반경에서 모두 실패했다. 신뢰도가 관측 지점 도달 *뒤에* 떨어져서인지 bag 으로 확인한다.

판정은 task_success_geom 과 같다(기대 관측 지점에서 0.5 m 안에 한 번이라도 도달, 추정 위치).
bag(sqlite3)을 직접 읽는다 — 위치 VehicleLocalPosition 은 CDR 리틀엔디언에서 x · y · z(NED) 를 꺼내 ENU 로,
신뢰도 /intent/grounding_confidence(Float32).
  t_reach   첫 도달 시각 − 첫 위치 표본 시각 [s]
  c_reach   도달 시각 직전 신뢰도
  t_low     신뢰도가 처음 0.5 미만이 된 시각 [s](첫 위치 표본 기준, 0.5 이상을 한 번도 안 가졌으면 첫 표본 시각)
  c_med     시행 전체 신뢰도 중앙값
실행(맥북 호스트 .venv):
  PYTHONPATH=eval/runner:eval/metrics:intent/sigma_bridge:sim/scenario_params .venv/bin/python \
    paper/ijcas_r1/analysis/pass9/reach_vs_conf.py --runs <run>/<backbone> ... --out <csv>
"""
import argparse
import csv
import math
import sqlite3
import statistics
import struct
from pathlib import Path

from eval_runner.task_success_geom import DEFAULT_ALTITUDE_M, DEFAULT_DELTA_M, DEFAULT_STANDOFF_M, expected_vantage_local

POS = '/fmu/out/vehicle_local_position_v1'
CONF = '/intent/grounding_confidence'


def read(db):
    con = sqlite3.connect(str(db))
    tid = {n: i for i, n in con.execute('select id, name from topics')}
    out = {}
    for name in (POS, CONF):
        if name not in tid:
            out[name] = []
            continue
        rows = con.execute('select timestamp, data from messages where topic_id=? order by timestamp', (tid[name],)).fetchall()
        out[name] = rows
    con.close()
    pos = []
    for ts, d in out[POS]:
        x, y, z = struct.unpack_from('<fff', d, 4 + 20)
        pos.append((ts * 1e-9, (y, x, -z)))
    conf = [(ts * 1e-9, struct.unpack_from('<f', d, 4)[0]) for ts, d in out[CONF]]
    return pos, conf


def one(td, standoff):
    db = next(td.glob('*.db3'), None)
    if db is None or 'bag_status: complete' not in (td / 'trial_meta.yaml').read_text(errors='replace'):
        return None
    pos, conf = read(db)
    scen = td.name.split('__')[0]
    v = expected_vantage_local(scen, standoff_m=standoff, altitude_m=DEFAULT_ALTITUDE_M)
    t0 = pos[0][0]
    k = next((i for i, (_, p) in enumerate(pos) if math.dist(p, v) <= DEFAULT_DELTA_M), None)
    t_reach = None if k is None else pos[k][0] - t0
    c_reach = None
    if k is not None:
        prev = [c for t, c in conf if t <= pos[k][0]]
        c_reach = prev[-1] if prev else None
    hi = next((i for i, (_, c) in enumerate(conf) if c >= 0.5), None)
    if hi is None:
        t_low = conf[0][0] - t0 if conf else None
    else:
        lo = next(((t, c) for t, c in conf[hi:] if c < 0.5), None)
        t_low = None if lo is None else lo[0] - t0
    return {'trial_id': td.name, 'success': int(k is not None),
            't_reach': '' if t_reach is None else round(t_reach, 2),
            'c_reach': '' if c_reach is None else round(c_reach, 3),
            't_low': '' if t_low is None else round(t_low, 2),
            'c_med': round(statistics.median(c for _, c in conf), 3) if conf else ''}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--runs', nargs='+', required=True, help='<run>/<backbone> 폴더')
    ap.add_argument('--standoff', type=float, default=DEFAULT_STANDOFF_M)
    ap.add_argument('--out', required=True)
    a = ap.parse_args()
    rows = []
    for rd in a.runs:
        for td in sorted(p for p in Path(rd).iterdir() if (p / 'trial_meta.yaml').is_file()):
            r = one(td, a.standoff)
            if r:
                r['run'] = Path(rd).parent.name
                rows.append(r)
    with open(a.out, 'w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=['run', 'trial_id', 'success', 't_reach', 'c_reach', 't_low', 'c_med'])
        w.writeheader()
        w.writerows(rows)
    print(f'{len(rows)} 시행 → {a.out}')


if __name__ == '__main__':
    main()
