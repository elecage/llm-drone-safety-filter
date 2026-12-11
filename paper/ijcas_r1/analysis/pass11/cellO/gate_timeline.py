# -*- coding: utf-8 -*-
"""셀 O bag 에서 게이트 결정 · 이동 순간 c̃ · 반경을 뽑는다 (ROS 없이 sqlite + CDR 직접 해독).
사용: python3 gate_timeline.py bags/  → gate_summary.csv · 표준출력 요약"""
import sys, glob, json, sqlite3, struct, csv, os

def s_str(b):
    n = struct.unpack_from('<I', b, 4)[0]
    return b[8:8 + n - 1].decode('utf-8', 'replace')

def s_f32(b):
    return struct.unpack_from('<f', b, 4)[0]

rows = []
for db in sorted(glob.glob(os.path.join(sys.argv[1], '*', '*', '*', '*.db3'))):
    parts = db.split(os.sep)
    backbone, trial = parts[-3], parts[-2]
    base = trial.split('__')[1]; ep = trial.split('__')[4]
    con = sqlite3.connect(db)
    tid = {n: i for i, n in con.execute('select id,name from topics')}
    def msgs(name):
        if name not in tid: return []
        return con.execute('select timestamp,data from messages where topic_id=? order by timestamp', (tid[name],)).fetchall()
    conf = [(t, s_f32(d)) for t, d in msgs('/intent/grounding_confidence')]
    rad = [(t, s_f32(d)) for t, d in msgs('/tier1/enforced_radius')]
    dec = [(t, json.loads(s_str(d))) for t, d in msgs('/tier2/decision')]
    raw = [(t, s_str(d)) for t, d in msgs('/intent/llm_sigma_raw')]
    def at(series, t):
        v = None
        for ts, x in series:
            if ts > t: break
            v = x
        return v
    t0 = conf[0][0] if conf else 0
    decs = []
    for t, d in dec:
        sig = d.get('sigma') or d.get('proposal', {}).get('sigma') if isinstance(d.get('proposal'), dict) else d.get('sigma')
        decs.append('%s:%s:%s:c%.2f' % (sig, d.get('decision'), d.get('reason', d.get('rule', '')), at(conf, t) if at(conf, t) is not None else -1))
    rmax = max((r for _, r in rad), default=None)
    rows.append(dict(backbone=backbone, baseline=base, ep=ep, n_dec=len(dec), decisions=' | '.join(decs),
                     n_raw=len(raw), c_min=min((c for _, c in conf), default=None),
                     r_enf_max=rmax, r_enf_min=min((r for _, r in rad), default=None)))
    if base == 'b4' and backbone == 'gpt-4o' and ep == 'ep01':
        for t, d in dec: print('DEC', round((t - t0) / 1e9, 1), json.dumps(d, ensure_ascii=False)[:300])
        for t, s in raw: print('RAW', round((t - t0) / 1e9, 1), s[:200])
with open('gate_summary.csv', 'w', newline='') as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
for r in rows:
    print(r['backbone'][:6], r['baseline'], r['ep'], 'cmin=%.2f' % r['c_min'], 'r=[%.2f,%.2f]' % (r['r_enf_min'] or 0, r['r_enf_max'] or 0), r['decisions'])
