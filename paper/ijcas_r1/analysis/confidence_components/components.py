"""신뢰도 성분 분석 (모의 재심사 4 회차 P5, 2026-12-01).

심사자 2 · 3: "로컬 모델은 자기일관성 ρ(s2) · 로그확률 ℓ̄(s3) 이 1 이라 신뢰도가 사실상 검출기 엔트로피 1 − H(s1) 뿐".
본 수집 통합 스택 bag 의 추정기 보고(/intent/estimator/report, std_msgs/String JSON, 0.1 s 마다)를 sqlite 로 직접 읽어
  (1) 백본별 s2 · s3 분포(지시 대상이 보이는 틱, s1 부재 아님),
  (2) c = s1 만 썼을 때의 반경 — 같은 변화율 제한기로 s1 열을 다시 걸러 r̄ 를 다시 계산해 기록된 r̄ 와 비교
를 낸다. ROS 없이 돈다(rosbag2 sqlite3 · CDR 문자열 직접 해독).

실행: .venv/bin/python paper/ijcas_r1/analysis/confidence_components/components.py results/runs_local/ijcas_r1_fullrun12
출력: 같은 폴더 components_ticks_summary.csv · components_trials.csv
"""
import csv
import json
import sqlite3
import struct
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / 'intent/confidence'))
sys.path.insert(0, str(ROOT / 'sim/scenario_params'))
from intent_confidence.estimator import rate_limit_step  # noqa: E402
from scenario_params.params import tier1_cbf_params  # noqa: E402

TOPIC = '/intent/estimator/report'
BASELINES = {'b2', 'b3', 'b4'}   # 신뢰도로 반경을 정하는 기준선


def cdr_string(blob):
    n = struct.unpack_from('<I', blob, 4)[0]
    return blob[8:8 + n - 1].decode('utf-8')


def read_meta(d):
    meta = {}
    for line in (d / 'trial_meta.yaml').read_text().splitlines():
        if ':' in line and not line.startswith(' '):
            k, v = line.split(':', 1)
            meta[k.strip()] = v.strip().strip("'\"")
    return meta


def reports(db):
    con = sqlite3.connect(f'file:{db}?mode=ro', uri=True)
    try:
        tid = con.execute('select id from topics where name=?', (TOPIC,)).fetchone()
        if not tid:
            return []
        rows = con.execute('select timestamp, data from messages where topic_id=? order by timestamp', tid).fetchall()
    finally:
        con.close()
    out = []
    for ts, blob in rows:
        try:
            out.append(json.loads(cdr_string(blob)))
        except Exception:
            continue
    return out


def main(run_dir):
    run_dir = Path(run_dir)
    ticks = defaultdict(lambda: {'n': 0, 's1_present': 0, 's2_eq1': 0, 's2_vals': [], 's3_structural': 0, 's3_vals': []})
    trials = []
    for meta_path in sorted(run_dir.glob('*/*/trial_meta.yaml')):
        d = meta_path.parent
        meta = read_meta(d)
        bl = meta.get('baseline', '').lower()
        if bl not in BASELINES:
            continue
        dbs = sorted(d.glob('*.db3'))
        if not dbs:
            continue
        reps = reports(dbs[0])
        if not reps:
            continue
        bb = d.parent.name
        scen = meta.get('scenario', '')
        p = tier1_cbf_params(scen if scen in ('S5', 'S6', 'S7') else 'S6')
        r_min, r_max, cdot = p['r_min'], p['r_max'], p['dot_c_max']
        k = ticks[bb]
        c_alt, r_rec, r_alt = reps[0].get('c_tilde_prev', 0.0), [], []
        for i, rp in enumerate(reps):
            k['n'] += 1
            s1_ok = not rp.get('s1_absent', True)
            if s1_ok:
                k['s1_present'] += 1
                if not rp.get('s2_absent', True):
                    k['s2_vals'].append(rp['s2'])
                    k['s2_eq1'] += rp['s2'] >= 0.999
                if rp.get('s3_structural', False):
                    k['s3_structural'] += 1
                elif not rp.get('s3_absent', True):
                    k['s3_vals'].append(rp['s3'])
            dt = 0.1 if i == 0 else max((rp['elapsed_s'] - reps[i - 1]['elapsed_s']), 1e-3)
            c_alt = rate_limit_step(rp['s1'] if s1_ok else 0.0, c_alt, dt, cdot)
            r_rec.append(r_min + (1 - rp['c_tilde']) * (r_max - r_min))
            r_alt.append(r_min + (1 - c_alt) * (r_max - r_min))
        trials.append({'trial': d.name, 'backbone': bb, 'scenario': scen, 'baseline': bl,
                       'fault': meta.get('fault_class', ''), 'rbar_recorded': float(np.mean(r_rec)),
                       'rbar_s1_only': float(np.mean(r_alt)), 'delta': float(np.mean(r_alt) - np.mean(r_rec))})
    out_dir = Path(__file__).parent
    with (out_dir / 'components_ticks_summary.csv').open('w', newline='') as f:
        w = csv.writer(f)
        w.writerow(['backbone', 'ticks', 'ticks_referent_visible', 'share_s2_eq_1', 's2_mean', 's2_p10',
                    'share_s3_structural', 's3_median', 's3_p10'])
        for bb, k in sorted(ticks.items()):
            s2 = np.array(k['s2_vals']) if k['s2_vals'] else np.array([np.nan])
            s3 = np.array(k['s3_vals']) if k['s3_vals'] else np.array([np.nan])
            vis = max(k['s1_present'], 1)
            w.writerow([bb, k['n'], k['s1_present'], round(k['s2_eq1'] / vis, 4), round(float(np.nanmean(s2)), 4),
                        round(float(np.nanpercentile(s2, 10)), 4), round(k['s3_structural'] / vis, 4),
                        round(float(np.nanmedian(s3)), 4), round(float(np.nanpercentile(s3, 10)), 4)])
    with (out_dir / 'components_trials.csv').open('w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=list(trials[0]))
        w.writeheader()
        w.writerows(trials)
    print((out_dir / 'components_ticks_summary.csv').read_text())
    by = defaultdict(list)
    for t in trials:
        by[(t['backbone'], t['scenario'])].append(t['delta'])
    for key, v in sorted(by.items()):
        v = np.array(v)
        print(key, 'n', len(v), 'r̄(s1 만) − r̄(기록) 중앙', round(float(np.median(v)), 3), '최대 |Δ|', round(float(np.max(np.abs(v))), 3))


if __name__ == '__main__':
    main(sys.argv[1])
