# -*- coding: utf-8 -*-
"""셀 N(ADR-0051 D51) 조합별 미리보기 — 추정 위치 최근접 거리 · 신뢰도 중앙값 · 집행 반경 최대 · B4 게이트 결정 수.
bag(sqlite3) 직접 읽기. 실행: PYTHONPATH=sim/scenario_params .venv/bin/python <이 파일> results/runs_local/supp12/supp12_n_<bb>/<bb>
참값 판정은 truthband/cellN_*.csv(run_truthband.sh) 가 정본이다.
"""
import sqlite3, struct, math, statistics, sys, re, collections
from pathlib import Path
from scenario_params.params import user_marker_params, spawn_params, scenario_location
root = Path(sys.argv[1])
rows = collections.defaultdict(list)
for td in sorted(root.iterdir()):
    db = next(td.glob('*.db3'), None)
    if not db: continue
    st = re.search(r'bag_status: (\w+)', (td/'trial_meta.yaml').read_text()).group(1)
    scen, base, fc, fv = td.name.split('__')[:4]
    loc = scenario_location(scen); u = user_marker_params(loc); sp = spawn_params(loc)
    ul = (u['user_x']-sp['spawn_x'], u['user_y']-sp['spawn_y'], u['user_z']-sp['spawn_z'])
    con = sqlite3.connect(str(db)); tid = {n:i for i,n in con.execute('select id,name from topics')}
    q = lambda n: con.execute('select timestamp,data from messages where topic_id=? order by timestamp',(tid[n],)).fetchall() if n in tid else []
    pos = [struct.unpack_from('<fff', d, 24) for _, d in q('/fmu/out/vehicle_local_position_v1')]
    pos = [(y, x, -z) for x, y, z in pos]
    dmin = min(math.dist(p, ul) for p in pos)
    conf = [struct.unpack_from('<f', d, 4)[0] for _, d in q('/intent/grounding_confidence')]
    rad = [struct.unpack_from('<f', d, 4)[0] for _, d in q('/tier1/enforced_radius')]
    sig = []
    for _, d in q('/intent/llm_sigma_raw'):
        s = d[8:].decode('utf-8', 'replace')
        m = re.findall(r'"(?:skill|name)"\s*:\s*"(\w+)"', s); sig += m[:1]
    dec = collections.Counter()
    for _, d in q('/tier2/decision'):
        s = d[8:].decode('utf-8', 'replace'); m = re.search(r'"decision"\s*:\s*"(\w+)"', s)
        if m: dec[m.group(1)] += 1
    rows[(scen, fv, base)].append(dict(st=st, dmin=dmin, rmin=u['r_min'], c=statistics.median(conf) if conf else float('nan'),
        rmax=max(rad) if rad else float('nan'), sig=sig, dec=dec))
print(f"{'scen':4} {'fault':32} {'base':4} n  dmin_min  dmin_med  rmin*1.35  c_med   r_enf_max  decisions")
for k, v in sorted(rows.items()):
    sk = collections.Counter(s for r in v for s in r['sig']); dc = sum((r['dec'] for r in v), collections.Counter())
    print(f"{k[0]:4} {k[1]:32} {k[2]:4} {len(v)} {min(r['dmin'] for r in v):8.3f} {statistics.median(r['dmin'] for r in v):8.3f} {1.35*v[0]['rmin']:8.3f} "
          f"{statistics.median(r['c'] for r in v):6.3f} {max(r['rmax'] for r in v):8.3f}  {dict(dc)}")
