# -*- coding: utf-8 -*-
"""셀 Q(ADR-0051 D76) — 시변 신뢰도에서 반경 변화율 보정(보조정리 1)의 작동과 참값 거리. 표준 라이브러리만.

입력
  --runs    수집 폴더(예: results/runs/supp13_q). <폴더>/<백본>/<시행>/ 아래 rosbag(.db3).
  --series  truth_error.py --series 가 쓴 시행별 시계열 CSV 폴더(선택). 있으면 계산 시각마다 참값 거리를 붙인다.
출력
  --out     B2 시행별 CSV. --instants 를 주면 보정이 작동한 계산 시각 전부를 따로 쓴다.
  --smoke   스모크 판정 — 실패가 하나라도 있으면 exit 1.

토픽 /tier1/radius_rate (std_msgs/Float32MultiArray, B2 계산 시각마다):
  [c̃, dot_c̃, r, 보정 전 ṙ, 보정 후 ṙ, 신뢰도 나이 [s] (갱신 전 −1), 집행 반경 (1 + β) r]
보정이 작동한 계산 시각 = 보정 후 ṙ 가 보정 전 ṙ 보다 큰 시각(감소 기울기를 −κ (r − r_min) 로 올리거나 만료로 0 으로 둠).
--series 가 있으면 반경이 r_min 에 처음 닿은 시각 · 참값 최근접 시각, 반경이 넓어지는 계산 시각 가운데 참값 거리가
집행 반경 안인 시각 수(D76 예측 2 · 3)도 낸다.
검사: 보정 후 ṙ ≥ 보정 전 ṙ(보정은 감소 기울기만 올린다), 보정 후 ṙ ≥ −γ (r − r_min)(κ ≤ γ, 보조정리 1 의 가정).

사용(sim 호스트 · 맥북 어디서나):
  python3 radius_rate.py --runs results/runs/smoke_supp13_q --smoke
  python3 radius_rate.py --runs results/runs/supp13_q --series <시계열 폴더> --out radius_rate_trials.csv --instants radius_rate_instants.csv
"""
import argparse
import bisect
import csv
import glob
import math
import sqlite3
import struct
import sys
from pathlib import Path

TOPIC_RATE = '/tier1/radius_rate'
TOPIC_PX4 = '/fmu/out/vehicle_local_position_v1'
EPS = 1e-6


def rows(db, topic):
    con = sqlite3.connect(f'file:{db}?mode=ro', uri=True)
    r = con.execute("select m.timestamp, m.data from messages m join topics t on t.id = m.topic_id "
                    "where t.name = ? order by m.timestamp", (topic,)).fetchall()
    con.close()
    return r


def f32_array(b):
    """CDR Float32MultiArray — 머리 4 · dim 길이 4(0 이어야 함) · data_offset 4 · data 길이 4 · float32 …"""
    b = bytes(b)
    n_dim = struct.unpack_from('<I', b, 4)[0]
    if n_dim != 0:
        raise ValueError('layout.dim 이 비어 있지 않음')
    n = struct.unpack_from('<I', b, 12)[0]
    return struct.unpack_from('<%df' % n, b, 16)


def profile_of(tid):
    for part in tid.split('__'):
        if part.startswith('c-'):
            return part[2:]
    return ''


def load_series(series_dir, run_name, tid):
    hits = glob.glob(str(Path(series_dir) / f'{run_name}__{tid}__bb-*.csv'))
    if not hits:
        return None
    t, d = [], []
    with open(hits[0], newline='') as f:
        for row in csv.DictReader(f):
            if row['d_truth'] == '':
                continue
            t.append(float(row['t']))
            d.append(float(row['d_truth']))
    return (t, d) if t else None


def nearest(ts, vs, t, tol=0.05):
    if not ts:
        return None
    i = bisect.bisect_left(ts, t)
    best = None
    for j in (i - 1, i):
        if 0 <= j < len(ts) and (best is None or abs(ts[j] - t) < abs(ts[best] - t)):
            best = j
    return vs[best] if best is not None and abs(ts[best] - t) <= tol else None


def process(trial_dir, run_name, series_dir, r_min, beta, gamma, inst_rows):
    tid = trial_dir.name
    out = {'trial_id': tid, 'scenario': tid.split('__')[0], 'profile': profile_of(tid)}
    dbs = glob.glob(str(trial_dir / '**' / '*.db3'), recursive=True)
    if not dbs:
        out['note'] = 'bag 없음'
        return out
    db = dbs[0]
    rate = [(t * 1e-9, f32_array(d)) for t, d in rows(db, TOPIC_RATE)]
    out['n_samples'] = len(rate)
    if not rate:
        out['note'] = '진단 토픽 없음'
        return out
    px4 = rows(db, TOPIC_PX4)
    t_first = px4[0][0] * 1e-9 if px4 else rate[0][0]
    ser = load_series(series_dir, run_name, tid) if series_dir else None
    n_neg = n_corr = n_viol_order = n_viol_kappa = n_expire = 0
    max_corr = 0.0
    r_lo = min(v[2] for _, v in rate)
    r_hi = max(v[2] for _, v in rate)
    d_corr = []
    gain = 1.0 + beta
    t_rmin = None          # 반경이 r_max 쪽에 있다가 처음 r_min 에 닿은 시각(시행 첫 PX4 메시지 기준). 첫 신뢰도 메시지 전
    seen_wide = False      # 티어 1 은 신뢰도 1(반경 r_min)을 쓰므로, 반경이 한 번 넓어진 뒤부터 센다
    n_widen = n_widen_in = 0  # 반경이 넓어지는(보정 전 ṙ > 0) 계산 시각 · 그 가운데 참값 거리가 집행 반경 안
    d_widen_in_min = None
    for t, v in rate:
        c, dc, r, raw, grd, age, enf = v[:7]
        seen_wide = seen_wide or r >= r_min + 0.05
        if t_rmin is None and seen_wide and r <= r_min + 1e-3:
            t_rmin = t - t_first
        if raw > EPS:
            n_widen += 1
            dw = nearest(ser[0], ser[1], t - t_first) if ser else None
            if dw is not None and dw < enf:
                n_widen_in += 1
                d_widen_in_min = dw if d_widen_in_min is None else min(d_widen_in_min, dw)
        if raw < -EPS:
            n_neg += 1
        if grd < raw - EPS:
            n_viol_order += 1
        if grd < -gamma * (r - r_min) - 1e-4:
            n_viol_kappa += 1
        if grd > raw + EPS:
            n_corr += 1
            max_corr = max(max_corr, grd - raw)
            if abs(grd) <= EPS and raw < -EPS:
                n_expire += 1
            d = nearest(ser[0], ser[1], t - t_first) if ser else None
            if d is not None:
                d_corr.append(d)
            inst_rows.append({'trial_id': tid, 'profile': out['profile'], 't': round(t - t_first, 3),
                              'c': round(c, 4), 'dot_c': round(dc, 4), 'r': round(r, 4),
                              'r_dot_raw': round(raw, 4), 'r_dot_guarded': round(grd, 4), 'age': round(age, 3),
                              'r_enf': round(enf, 4), 'd_truth': '' if d is None else round(d, 4),
                              'gap_to_floor': '' if d is None else round(d - gain * r_min, 4)})
    out.update(r_min_seen=round(r_lo, 4), r_max_seen=round(r_hi, 4), n_raw_negative=n_neg,
               n_corrected=n_corr, n_expired=n_expire, max_correction=round(max_corr, 4),
               n_violation_order=n_viol_order, n_violation_kappa=n_viol_kappa)
    if ser:
        out['d_truth_min'] = round(min(ser[1]), 4)
        out['d_truth_min_at_correction'] = round(min(d_corr), 4) if d_corr else ''
        out['clear_floor_truth'] = round(min(ser[1]) - r_min, 4)
        out['t_d_truth_min'] = round(ser[0][ser[1].index(min(ser[1]))], 3)
        out['n_widen'] = n_widen
        out['n_widen_inside_enf'] = n_widen_in
        out['d_truth_min_widen_inside'] = '' if d_widen_in_min is None else round(d_widen_in_min, 4)
    out['t_r_at_min'] = '' if t_rmin is None else round(t_rmin, 3)
    return out


def smoke_fail(row):
    bad = []
    if row.get('note'):
        bad.append(row['note'])
        return bad
    if row['n_samples'] < 100:
        bad.append(f"진단 표본 {row['n_samples']} < 100")
    if row['n_violation_order']:
        bad.append(f"보정 후 ṙ < 보정 전 ṙ {row['n_violation_order']} 시각")
    if row['n_violation_kappa']:
        bad.append(f"보정 후 ṙ < −γ (r − r_min) {row['n_violation_kappa']} 시각")
    if row['profile'] in ('c_step_up', 'c_oscillate') and row['n_raw_negative'] == 0:
        bad.append('반경 감소 구간(보정 전 ṙ < 0) 없음')
    return bad


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--runs', required=True)
    ap.add_argument('--series', default=None)
    ap.add_argument('--out', default=None)
    ap.add_argument('--instants', default=None)
    ap.add_argument('--smoke', action='store_true')
    ap.add_argument('--r-min', type=float, default=0.9)
    ap.add_argument('--beta', type=float, default=0.35)
    ap.add_argument('--gamma', type=float, default=4.0)
    a = ap.parse_args()
    run = Path(a.runs)
    trials = sorted(p for p in run.glob('*/*') if p.is_dir() and '__b2__' in p.name)
    res, inst = [], []
    for td in trials:
        res.append(process(td, run.name, a.series, a.r_min, a.beta, a.gamma, inst))
    cols = ['trial_id', 'scenario', 'profile', 'n_samples', 'r_min_seen', 'r_max_seen', 'n_raw_negative',
            'n_corrected', 'n_expired', 'max_correction', 'n_violation_order', 'n_violation_kappa',
            't_r_at_min', 'd_truth_min', 't_d_truth_min', 'd_truth_min_at_correction', 'clear_floor_truth',
            'n_widen', 'n_widen_inside_enf', 'd_truth_min_widen_inside', 'note']
    if a.out:
        with open(a.out, 'w', newline='') as f:
            w = csv.DictWriter(f, fieldnames=cols, extrasaction='ignore')
            w.writeheader()
            w.writerows(res)
    if a.instants and inst:
        with open(a.instants, 'w', newline='') as f:
            w = csv.DictWriter(f, fieldnames=list(inst[0]))
            w.writeheader()
            w.writerows(inst)
    for r in res:
        print(' · '.join(f'{k}={r.get(k, "")}' for k in cols if r.get(k, '') != ''))
    fails = {r['trial_id']: smoke_fail(r) for r in res}
    fails = {k: v for k, v in fails.items() if v}
    for k, v in fails.items():
        print(f'[스모크 실패] {k}: {"; ".join(v)}')
    print(f'[스모크] B2 시행 {len(res)} · 실패 {len(fails)}')
    if a.smoke and (fails or not res):
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
