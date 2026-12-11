# -*- coding: utf-8 -*-
"""H13: 참값 이상 4 시행 분석 (거동 · 중계 정렬 · 지연 분포 · 최근접 거리 상계).

입력: scratchpad 의 rosbag2 .db3 사본 (원본은 sim-host 읽기만). 출력: stdout 요약 + CSV/time series.
좌표: 참값 local = world - spawn(0.5,-0.5,0.15); PX4 ENU = (y, x, -z); 사용자 local = (-0.5, 2.0, 0.95) (3D 거리).
"""
import csv
import math
import sys
import os
import statistics as st
import bisect

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import h13_cdr as C

SCRATCH = '/tmp/scratch/h13'
OUT = os.path.dirname(os.path.abspath(__file__))
SPAWN = (0.5, -0.5, 0.15)
USER = (-0.5, 2.0, 0.95)
TRIALS = {
    'K_ep01': ('K_ep01.db3', 'cellK S6 B4 none ep01 (Gemma)'),
    'K_ep02': ('K_ep02.db3', 'cellK S6 B4 direction_toward_user ep02 (Gemma)'),
    'J_b2_ep03_right': ('J_b2_ep03_right.db3', 'cellJ S6 B2 rel-right ep03 (Gemma)'),
    'J_b4_ep02_fwd': ('J_b4_ep02_fwd.db3', 'cellJ S6 B4 rel-forward ep02 (Gemma)'),
}


def dist3(a, b):
    return math.dist(a, b)


def interp(ts, vals, q):
    i = bisect.bisect_left(ts, q)
    if i <= 0:
        return vals[0] if q >= ts[0] - 1e-9 else None
    if i >= len(ts):
        return None
    t0, t1 = ts[i - 1], ts[i]
    w = (q - t0) / (t1 - t0) if t1 > t0 else 0.0
    return tuple(a + (b - a) * w for a, b in zip(vals[i - 1], vals[i]))


def q(xs, p):
    xs = sorted(xs)
    if not xs:
        return float('nan')
    k = (len(xs) - 1) * p
    lo, hi = math.floor(k), math.ceil(k)
    return xs[lo] + (xs[hi] - xs[lo]) * (k - lo)


def load(name):
    db = os.path.join(SCRATCH, TRIALS[name][0])
    gt = [(bt, C.pose_stamped(d)) for bt, d in C.read_topic(db, '/eval/ground_truth/drone_pose')]
    rt = [(bt, C.point_stamped(d)) for bt, d in C.read_topic(db, '/eval/ground_truth/relay_timing')]
    px = []
    for bt, d in C.read_topic(db, '/fmu/out/vehicle_local_position_v1'):
        f = C.vlp_fields(d)
        px.append((bt, f))
    sc = [(bt, C.twist_stamped(d)) for bt, d in C.read_topic(db, '/cmd/trajectory_setpoint_safe')]
    return gt, rt, px, sc


def analyze(name):
    gt, rt, px, sc = load(name)
    out = {'trial': name, 'desc': TRIALS[name][1]}
    # --- truth: sim time vs bag time
    sim = [g[1][0] for g in gt]
    bag = [g[0] for g in gt]
    loc = [tuple(a - b for a, b in zip(g[1][1], SPAWN)) for g in gt]
    n = len(gt)
    # linear fit bag = a + b*sim
    ms, mb = st.fmean(sim), st.fmean(bag)
    b = sum((s - ms) * (t - mb) for s, t in zip(sim, bag)) / sum((s - ms) ** 2 for s in sim)
    a = mb - b * ms
    res = [t - (a + b * s) for s, t in zip(sim, bag)]
    out['truth_n'] = n
    out['truth_bag_rate_hz'] = (n - 1) / (bag[-1] - bag[0])
    out['truth_sim_dt_min_ms'] = 1000 * min(sim[i + 1] - sim[i] for i in range(n - 1))
    out['truth_sim_dt_max_ms'] = 1000 * max(sim[i + 1] - sim[i] for i in range(n - 1))
    out['truth_bag_dt_max_ms'] = 1000 * max(bag[i + 1] - bag[i] for i in range(n - 1))
    out['truth_bag_dt_min_ms'] = 1000 * min(bag[i + 1] - bag[i] for i in range(n - 1))
    out['sim_to_bag_slope'] = b
    out['sim_to_bag_resid_p50_ms'] = 1000 * q(res, .5) - 1000 * q(res, .5)  # placeholder 0
    res_c = [r - q(res, .5) for r in res]
    out['sim_to_bag_resid_min_ms'] = 1000 * min(res_c)
    out['sim_to_bag_resid_max_ms'] = 1000 * max(res_c)
    # --- relay timing
    hr = [r[1][1] for r in rt]
    pub = [r[1][2] for r in rt]
    rb = [r[0] for r in rt]
    d_pub_host = [p - h for p, h in zip(pub, hr)]
    d_bag_pub = [bb - p for bb, p in zip(rb, pub)]
    d_bag_host = [bb - h for bb, h in zip(rb, hr)]
    for lbl, xs in [('host_recv_to_container_pub', d_pub_host), ('container_pub_to_bag', d_bag_pub), ('host_recv_to_bag', d_bag_host)]:
        out[f'relay_{lbl}_med_ms'] = 1000 * q(xs, .5)
        out[f'relay_{lbl}_p99_ms'] = 1000 * q(xs, .99)
        out[f'relay_{lbl}_max_ms'] = 1000 * max(xs)
        out[f'relay_{lbl}_min_ms'] = 1000 * min(xs)
    # truth sample vs relay record: header stamp equality
    out['relay_n'] = len(rt)
    # host recv wall vs truth bag time: (bag - host) per truth sample
    # --- PX4 position / velocity (ENU)
    pts = [p[0] for p in px]
    pen = [(f['y'], f['x'], -f['z']) for _, f in px]
    pvel = [(f['vy'], f['vx'], -f['vz']) for _, f in px]
    px_wall = [f['timestamp'] * 1e-6 for _, f in px]
    lag_ms = [1000 * (bt - w) for (bt, f), w in zip(px, px_wall)]
    out['px4_bag_minus_timestamp_med_ms'] = q(lag_ms, .5)
    out['px4_bag_minus_timestamp_p99_ms'] = q(lag_ms, .99)
    out['px4_bag_minus_timestamp_max_ms'] = max(lag_ms)
    out['px4_rate_hz'] = (len(px) - 1) / (pts[-1] - pts[0])
    out['px4_xy_reset_changes'] = sum(1 for i in range(1, len(px)) if px[i][1]['xy_reset_counter'] != px[i - 1][1]['xy_reset_counter'])
    out['px4_z_reset_changes'] = sum(1 for i in range(1, len(px)) if px[i][1]['z_reset_counter'] != px[i - 1][1]['z_reset_counter'])
    out['px4_xy_valid_false'] = sum(1 for _, f in px if not f['xy_valid'])
    out['px4_z_valid_false'] = sum(1 for _, f in px if not f['z_valid'])
    # --- error: truth (bag-time interpolated) vs PX4 at PX4 bag time
    err = []
    for (bt, f), pe in zip(px, pen):
        tp = interp(bag, loc, bt)
        if tp is None:
            continue
        err.append((bt, dist3(tp, pe), tp, pe))
    out['est_err_max_m'] = max(e[1] for e in err)
    out['est_err_med_m'] = q([e[1] for e in err], .5)
    emax = max(err, key=lambda e: e[1])
    out['est_err_max_at_rel_s'] = emax[0] - bag[0]
    # --- truth speed (sim time and bag time finite differences)
    vt_sim = []
    vt_bag = []
    for i in range(1, n):
        ds = sim[i] - sim[i - 1]
        db = bag[i] - bag[i - 1]
        dp = dist3(loc[i], loc[i - 1])
        if ds > 0:
            vt_sim.append((bag[i] - bag[0], dp / ds))
        if db > 0:
            vt_bag.append((bag[i] - bag[0], dp / db))
    # smooth over 0.5 s windows (rolling mean of displacement / elapsed)
    def win_speed(series_t, tsrc, pos):
        res = []
        for i in range(len(tsrc)):
            t0 = tsrc[i] - 0.25
            t1 = tsrc[i] + 0.25
            j0 = bisect.bisect_left(tsrc, t0)
            j1 = bisect.bisect_right(tsrc, t1) - 1
            if j1 > j0:
                res.append((tsrc[i] - bag[0], dist3(pos[j1], pos[j0]) / (tsrc[j1] - tsrc[j0])))
        return res
    tsim_win = win_speed(None, sim, loc) if False else None
    # bag-time window speed
    wv = win_speed(None, bag, loc)
    out['truth_speed_bag_0p5s_max'] = max(v for _, v in wv)
    out['truth_speed_bag_0p5s_max_at_s'] = max(wv, key=lambda x: x[1])[0]
    out['truth_speed_fd_max_bag'] = max(v for _, v in vt_bag)
    out['truth_speed_fd_max_sim'] = max(v for _, v in vt_sim)
    # PX4 speed (3D velocity estimate) and PX4 position-difference speed
    pv = [(bt - bag[0], math.hypot(*v)) for (bt, f), v in zip(px, pvel)]
    out['px4_vel_max'] = max(v for _, v in pv)
    out['px4_vel_max_at_s'] = max(pv, key=lambda x: x[1])[0]
    # safe command magnitude
    sv = [(bt - bag[0], math.sqrt(l[0] ** 2 + l[1] ** 2 + l[2] ** 2)) for bt, (_, l, _a) in sc]
    out['cmd_safe_lin_max'] = max(v for _, v in sv)
    out['cmd_safe_lin_max_at_s'] = max(sv, key=lambda x: x[1])[0]
    return out, dict(gt=gt, rt=rt, px=px, sc=sc, bag=bag, sim=sim, loc=loc, pen=pen, pvel=pvel, err=err, res=res_c)


if __name__ == '__main__':
    import json
    names = sys.argv[1:] or list(TRIALS)
    allout = {}
    for nm in names:
        o, _ = analyze(nm)
        allout[nm] = o
        print('==', nm, o['desc'])
        for k, v in o.items():
            if k in ('trial', 'desc'):
                continue
            print(f'  {k}: {v:.4f}' if isinstance(v, float) else f'  {k}: {v}')
