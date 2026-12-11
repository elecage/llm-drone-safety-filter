# -*- coding: utf-8 -*-
"""B4 · B1a 집행 반경(/tier1/enforced_radius)과 게이트 신뢰도(/tier2/decision c) 분포 — 셀별 한 줄 요약.
목적: 셀 K · N 의 B4 가 '신뢰도 변조'로 반경을 바꿨는지(c 가 0 또는 1 쏠림), 아니면 게이트 거부만 작동했는지 확인.
실행: ~/LLM_Drone/.venv/bin/python paper/ijcas_r1/analysis/pass11/radius_check.py > radius_check.txt
"""
import os
import sqlite3, struct, glob, json, statistics
from collections import Counter, defaultdict
from pathlib import Path
RUNS = Path(os.path.expanduser('~/LLM_Drone/results/runs_local/supp12'))
def cdr_str(b):
    n = struct.unpack_from('<I', b, 4)[0]; return b[8:8 + n - 1].decode('utf-8', 'replace')
rad = defaultdict(Counter); cs = defaultdict(list); dec = defaultdict(Counter)
for run in sorted(RUNS.glob('supp12_[kn]_*')) + sorted(RUNS.glob('supp12_j_*')):
    cell = run.name.split('_')[1].upper()
    for bb in run.iterdir():
        if not bb.is_dir() or bb.name.startswith('_'): continue
        for td in bb.iterdir():
            db = next(td.glob('*.db3'), None)
            if not db or 'bag_status: complete' not in (td / 'trial_meta.yaml').read_text(): continue
            base = td.name.split('__')[1]; fc = td.name.split('__')[2]
            con = sqlite3.connect(f'file:{db}?mode=ro', uri=True)
            tid = {n: i for i, n in con.execute('select id, name from topics')}
            key = (cell, base, fc)
            if '/tier1/enforced_radius' in tid:
                for (d,) in con.execute('select data from messages where topic_id=?', (tid['/tier1/enforced_radius'],)):
                    rad[key][round(struct.unpack_from('<f', d, 4)[0], 3)] += 1
            if base == 'b4' and '/tier2/decision' in tid:
                for (d,) in con.execute('select data from messages where topic_id=?', (tid['/tier2/decision'],)):
                    r = json.loads(cdr_str(d)); dec[key][r['decision']] += 1
                    if r.get('sigma') is not None and r.get('c') is not None: cs[key].append(float(r['c']))
            con.close()
for key in sorted(rad):
    if key[1] not in ('b1a', 'b4'): continue
    top = rad[key].most_common(4)
    line = f'{key[0]} {key[1]} {key[2]:24s} 집행 반경 최빈 {top}'
    if key in cs and cs[key]:
        c = cs[key]; mid = sum(0.4 <= x < 0.7 for x in c)
        line += f' | B4 c 중앙 {statistics.median(c):.3f}, 중간대(0.4–0.7) {mid}/{len(c)} | 결정 {dict(dec[key])}'
    print(line)
