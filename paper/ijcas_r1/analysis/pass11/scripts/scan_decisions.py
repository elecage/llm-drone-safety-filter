import os
import sqlite3, struct, glob, json, collections, sys
files = glob.glob(os.path.expanduser('~/LLM_Drone/results/runs/*/*/*/*_0.db3'))
tab = collections.Counter(); c5 = []; nbags = 0; nmsg = 0; runs = collections.Counter()
for f in files:
    try:
        con = sqlite3.connect(f'file:{f}?mode=ro', uri=True)
        r = con.execute("select id from topics where name='/tier2/decision'").fetchone()
        if r is None:
            con.close(); continue
        rows = con.execute('select data from messages where topic_id=?', (r[0],)).fetchall(); con.close()
    except Exception as e:
        continue
    nbags += 1
    run = f.split('/runs/')[1].split('/')[0]
    for (d,) in rows:
        n = struct.unpack_from('<I', d, 4)[0]
        s = d[8:8+n].rstrip(b'\x00').decode('utf-8', 'replace')
        try: j = json.loads(s)
        except Exception: continue
        nmsg += 1; runs[run] += 1
        reason = j.get('reason', '')
        tag = reason.split(':')[0][:20]
        tab[(run, j.get('sigma'), j.get('decision'), tag)] += 1
        if j.get('decision') == 'confirm' and 'contradicts' not in reason:
            c5.append((run, f.split('/')[-2], j.get('sigma'), j.get('c'), reason))
print('bags with decisions', nbags, 'decision msgs', nmsg)
print('runs with decisions:', dict(runs))
for k, v in sorted(tab.items()): print(v, k)
print('NON-Phi10 confirms:', len(c5))
for x in c5[:20]: print(x)
