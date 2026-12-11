import os
import sqlite3, struct, glob, json, collections
base = os.path.expanduser('~/LLM_Drone/results/runs')
runs = ['ijcas_r1_fullrun6','ijcas_r1_fullrun7','ijcas_r1_fullrun12','adr0051_d32_ask_exempt','supp7_partial_1712','adr0051_gate_events_t16','20260713T2101__adr0049_b4adv']
for run in runs:
    cnt = collections.Counter(); scen = collections.Counter()
    files = glob.glob(f'{base}/{run}/*/*/*_0.db3')
    for f in files:
        bb = f.split('/')[-3]
        try:
            con = sqlite3.connect(f'file:{f}?mode=ro', uri=True)
            r = con.execute("select id from topics where name='/tier2/decision'").fetchone()
            if r is None: con.close(); continue
            rows = con.execute('select data from messages where topic_id=?', (r[0],)).fetchall(); con.close()
        except Exception: continue
        sc = f.split('/')[-2].split('__')[0]
        for (d,) in rows:
            n = struct.unpack_from('<I', d, 4)[0]
            j = json.loads(d[8:8+n].rstrip(b'\x00').decode('utf-8','replace'))
            cnt[(bb, sc, j['sigma'], j['decision'], j['reason'].split(':')[0][:12])] += 1
    import os
    mt = os.path.getmtime(f'{base}/{run}')
    import time
    print(f'== {run} (dir mtime {time.strftime("%Y-%m-%d", time.localtime(mt))}) files={len(files)}')
    for k, v in sorted(cnt.items()):
        if k[2] in ('ask_user','move_to','return_to_dock','emergency_land') or k[3]!='accept':
            print('   ', v, k)
