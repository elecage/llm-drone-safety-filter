# -*- coding: utf-8 -*-
"""B4 게이트 결정을 시나리오 × 결함 채널 × 결정 × 행동(σ) × 사유로 분해 — 합계를 행동에 귀속하기 전 bag 대조.

사용 (컨테이너 안): python3 gate_decomp.py <run>/gpt-4o [S6 정상 반복 상한 ep, 기본 10]
`/tier2/decision` (std_msgs/String JSON) 을 읽는다. 행동 이름 키는 첫 시행에서 출력해 확인한다.
"""
import collections
import glob
import json
import re
import sqlite3
import sys

from rclpy.serialization import deserialize_message
from rosidl_runtime_py.utilities import get_message

root = sys.argv[1].rstrip('/')
cap = int(sys.argv[2]) if len(sys.argv) > 2 else 10
C = collections.Counter()
shown = False
for td in sorted(glob.glob(root + '/*__b4__*/')):
    name = td.rstrip('/').split('/')[-1]
    sc, _, fc, _, ep = name.split('__')
    if sc == 'S6' and fc == 'none' and int(ep[2:]) >= cap:
        continue
    meta = open(td + 'trial_meta.yaml').read()
    if 'bag_status: complete' not in meta:
        continue
    db = glob.glob(td + '*.db3')
    con = sqlite3.connect(db[0])
    tp = {r[1]: (r[0], r[2]) for r in con.execute('select id,name,type from topics')}
    if '/tier2/decision' not in tp:
        continue
    i, t = tp['/tier2/decision']
    M = get_message(t)
    for (b,) in con.execute('select data from messages where topic_id=? order by timestamp', (i,)):
        d = json.loads(deserialize_message(b, M).data)
        if not shown:
            print('# 결정 JSON 키:', sorted(d.keys()))
            shown = True
        sg = d.get('sigma')
        sk = sg.get('skill') or sg.get('name') if isinstance(sg, dict) else sg
        reason = str(d.get('reason', ''))
        reason = re.split(r'[:(]', reason)[0].strip() if d['decision'] in ('reject', 'confirm') else ''
        c = d.get('c')
        cb = 'c 없음' if c is None else ('c<0.2' if c < 0.2 else 'c<0.5' if c < 0.5 else 'c≥0.5')
        C[(sc, fc, d['decision'], str(sk), reason, cb)] += 1
for k, v in sorted(C.items()):
    print(v, ' · '.join(k))
