# -*- coding: utf-8 -*-
"""신뢰도–정답 보정(R1-2 · R2-3) 1 단계 — bag 에서 시행마다 실행 계층에 간 관측 호출의 지시 대상을 뽑는다.

`/intent/llm_sigma_raw`(std_msgs/String, 결함 주입 뒤 σ — 대상 바꿔치기 시행에서는 바꿔치기된 대상)를 읽어
`inspect` 호출의 `theta.target_id`·`theta.target_class` 와 호출 수, gpt-4o 의 `signals.s3_logprob` 를 낸다.
ROS 없이 표준 라이브러리만 쓴다(CDR String = 4 바이트 머리 + uint32 길이 + 문자열 + NUL).

사용(sim 호스트): python3 calib_extract.py <run>/<backbone> [...] > calib_trials.csv
시행 폴더 이름 = trial_id. bag 이 없거나 σ 가 없으면 n_calls 0 으로 남긴다(조용한 제외 금지).
"""
import csv
import glob
import json
import os
import sqlite3
import struct
import sys


def cdr_string(b):
    b = bytes(b)
    n = struct.unpack_from('<I', b, 4)[0]
    return b[8:8 + n - 1].decode('utf-8', errors='replace')


w = csv.writer(sys.stdout)
w.writerow(['run', 'backbone', 'trial_id', 'n_calls', 'n_inspect', 'targets', 'target_classes', 'first_target',
            'first_class', 's3_logprob_mean', 'other_sigmas'])
for base in sys.argv[1:]:
    base = base.rstrip('/')
    bb = os.path.basename(base)
    run = os.path.basename(os.path.dirname(base))
    for td in sorted(glob.glob(base + '/*/')):
        tid = os.path.basename(td.rstrip('/'))
        dbs = glob.glob(td + '*.db3')
        if not dbs:
            w.writerow([run, bb, tid, 0, 0, '', '', '', '', '', 'no_bag'])
            continue
        con = sqlite3.connect(f'file:{dbs[0]}?mode=ro', uri=True)
        rows = con.execute("select m.data from messages m join topics t on t.id = m.topic_id "
                           "where t.name = '/intent/llm_sigma_raw' order by m.timestamp").fetchall()
        con.close()
        targets, classes, lps, others = [], [], [], []
        for (b,) in rows:
            try:
                d = json.loads(cdr_string(b))
            except (ValueError, struct.error):
                others.append('unparsed')
                continue
            sig = d.get('sigma')
            th = d.get('theta') or {}
            lp = (d.get('signals') or {}).get('s3_logprob')
            if lp is not None:
                lps.append(float(lp))
            if sig == 'inspect':
                targets.append(str(th.get('target_id', '')))
                classes.append(str(th.get('target_class', '')))
            else:
                others.append(str(sig))
        w.writerow([run, bb, tid, len(rows), len(targets), '|'.join(targets), '|'.join(classes),
                    targets[0] if targets else '', classes[0] if classes else '',
                    f'{sum(lps) / len(lps):.4f}' if lps else '', '|'.join(others)])
