# -*- coding: utf-8 -*-
"""본 수집 안전 명령 간격과 따름정리 5 의 간격 조건(H5) — 외부 모의 심사 7 회차 MC6 (2026-12-04).

H5: 띠(g ≤ η = 0.15 m) 안에서 시작하는 계산 구간은 γ T_k ≤ 1(γ = 4 → 0.25 s), 밖은 g(t_k) ≥ T_k (v̄_drone + v̄_user).
본 수집은 참값을 기록하지 않아 g 는 PX4 추정 위치로 잰다(추정 띠). 간격은 안전 명령 머리표(시뮬레이션 시각)와
bag 기록 시각 두 가지로 잰다 — 머리표 간격은 필터가 명령을 낸 간격, 기록 간격은 그 명령이 기록(= 발행 경로)을 지난 간격.
PX4 가 명령을 적용한 시각은 기록되지 않는다(한계).

출력(시행마다): 명령 수 · 머리표 간격 최대 · 0.1 s 초과 수 · 0.25 s 초과 수 · 그 가운데 추정 띠 안에서 시작한 수 ·
띠 밖 조건 위반 수(v̄_drone = 그 시행 PX4 추정 속력 최대) · 0.25 s 초과 구간 시작 시 추정 g 최소.
실행(컨테이너, truth_error 와 같은 PYTHONPATH): python3 mc6_intervals.py <run_dir>[:r=β] <out.csv>
  본 수집: results/runs_local/ijcas_r1_fullrun12:r=0.16666667
"""
import csv
import math
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / 'supp2'))
import truth_error as TE  # noqa: E402

x14 = TE.x14
H0, GAMMA = 0.15, 4.0


def one(run_dir: Path, bb: str, td: Path, spec: str):
    tid = td.name
    meta_p = td / 'trial_meta.yaml'
    if 'bag_status: complete' not in meta_p.read_text(errors='replace'):
        return None
    mp = x14.find_rosbag_metadata(td)
    meta = x14.load_trial_metadata(meta_p)
    inputs = x14.read_bag(mp.parent, episode_duration_s=meta.wall_clock_s)
    mode, user_pos, r_min, _ = x14._resolve_trial_params(meta, tid)
    user_at = x14.user_position_lookup(user_pos, inputs.user_position_msgs)
    scen = tid.split('__')[0]
    path, _, explicit = spec.partition(':')
    delta, ratio, _ = x14.resolve_buffer(path, explicit or None)
    beta = x14._trial_buffer_ratio(scen, x14.ept._sensitivity_of(tid), ratio)
    gain = 1.0 + beta
    ex = x14.read_extra(mp.parent)
    pos, sp, stamp = ex['pos'], ex['sp'], ex['sp_stamp']
    row = {'run': run_dir.name, 'backbone': bb, 'trial_id': tid, 'baseline': tid.split('__')[1]}
    if not pos or len(stamp) < 2:
        row['note'] = '명령 · 위치 부족'
        return row
    v_drone = max(math.hypot(*v) for _, _, v in pos)
    v_u = TE.L.LEVEL_V_USER.get(x14.ept._disturbance_of(tid), 0.0)
    pt = [t for t, _, _ in pos]

    def g_at(t):
        i = max(0, min(len(pt) - 1, TE.bisect.bisect_left(pt, t)))
        return math.dist(pos[i][1], user_at(pos[i][0])) - gain * r_min - delta
    n01 = n025 = n025_band = out_bad = 0
    g_min_long = None
    tmax_stamp = tmax_rec = 0.0
    for (r0, s0), (r1, s1) in zip(stamp, stamp[1:]):
        T = s1 - s0
        tmax_stamp = max(tmax_stamp, T)
        tmax_rec = max(tmax_rec, r1 - r0)
        g0 = g_at(r0)
        n01 += T > 0.1
        if T > 1.0 / GAMMA:
            n025 += 1
            n025_band += g0 <= H0
            g_min_long = g0 if g_min_long is None else min(g_min_long, g0)
        if g0 > H0 and g0 < T * (v_drone + v_u):
            out_bad += 1
    row.update(n_cmd=len(stamp), t_max_stamp=round(tmax_stamp, 4), t_max_rec=round(tmax_rec, 4), n_gt_0p1=n01,
               n_gt_0p25=n025, n_gt_0p25_band=n025_band, h5_out_viol=out_bad,
               g_min_at_long='' if g_min_long is None else round(g_min_long, 3), v_max_est=round(v_drone, 3))
    return row


def main():
    spec, out = sys.argv[1], sys.argv[2]   # <run_dir>[:r=β] — 본 수집은 manifest 에 β 가 없어 r=1/6 을 붙인다
    run_dir = Path(spec.split(':')[0])
    rows = []
    for bbdir in sorted(p for p in run_dir.iterdir() if p.is_dir() and not p.name.startswith('_')):
        for td in sorted(p for p in bbdir.iterdir() if (p / 'trial_meta.yaml').is_file()):
            try:
                r = one(run_dir, bbdir.name, td, spec)
            except Exception as e:  # noqa: BLE001
                r = {'run': run_dir.name, 'backbone': bbdir.name, 'trial_id': td.name, 'note': f'처리 실패: {e!r}'}
            if r:
                rows.append(r)
    keys = []
    for r in rows:
        keys += [k for k in r if k not in keys]
    with open(out, 'w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=keys)
        w.writeheader()
        w.writerows(rows)
    ok = [r for r in rows if 'n_cmd' in r]
    print(f'시행 {len(ok)} · 0.1 s 초과 간격이 있는 시행 {sum(1 for r in ok if r["n_gt_0p1"])} · '
          f'0.25 s 초과 {sum(r["n_gt_0p25"] for r in ok)} 개(시행 {sum(1 for r in ok if r["n_gt_0p25"])}) · '
          f'그 가운데 추정 띠 안 시작 {sum(r["n_gt_0p25_band"] for r in ok)} · 띠 밖 조건 위반 {sum(r["h5_out_viol"] for r in ok)} · '
          f'처리 실패 {len(rows) - len(ok)}')


if __name__ == '__main__':
    main()
