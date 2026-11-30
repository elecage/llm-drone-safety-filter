"""supp2 참값으로 EKF 수직 추정 오차와 원점 고도 ref_alt 의 관계 점검 (ADR-0051 D35 결과, 2026-11-30).

1. 시행별 ref_alt(첫 위치 메시지) · 시작 오프셋 z(`truth_trials.csv` 의 ``start_off_z``) · 참값 · 추정 최근접.
2. 수직 오차 e_z = 참값 z − 추정 z 를 [1, ref_alt, 추정 z] (``--interaction`` 이면 ref_alt × 추정 z 항 추가, 사용자
   1.2 m 안 표본만)로 최소제곱 회귀하고, 시행 하나씩 빼고 맞춘 계수로 그 시행의 보정 최근접을 계산해 참값과 대조한다.
   보정이 침범(< r_min)을 가를 만큼 정확한지 보는 점검이며, 정확하지 않으면 ref_alt 는 분류 기준으로만 쓴다.

사용(컨테이너 안, `run_supp2.sh` 의 truth() 와 같은 PYTHONPATH):
    python3 paper/ijcas_r1/analysis/supp2/refalt_fit.py results/runs/adr0051_supp2 \
        results/runs/adr0051_supp2/truth_trials.csv [--interaction] > refalt_fit.txt
"""
import csv
import math
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import truth_error as TE  # noqa: E402

L, x14 = TE.L, TE.x14
BB = 'gemma-4-e4b'
NEAR_M = 1.2
R_MIN = 0.9


def first_ref_alt(bag_dir):
    rb = x14.rosbag2_py
    reader = rb.SequentialReader()
    reader.open(rb.StorageOptions(uri=str(bag_dir), storage_id='sqlite3'),
                rb.ConverterOptions(input_serialization_format='cdr', output_serialization_format='cdr'))
    types = {t.name: t.type for t in reader.get_all_topics_and_types()}
    reader.set_filter(rb.StorageFilter(topics=[x14.TOPIC_POSITION]))
    while reader.has_next():
        _, data, _ = reader.read_next()
        m = x14.deserialize_message(data, x14.get_message(types[x14.TOPIC_POSITION]))
        return float(m.ref_alt)
    return None


def load_trial(run: Path, tid: str):
    """(추정 위치, 참값 위치, 사용자 위치) 표본 — truth_error.process 와 같은 시계 · 좌표 경로."""
    from scenario_params.params import scenario_location, spawn_params
    td = run / BB / tid
    mp = x14.find_rosbag_metadata(td)
    if mp is None:
        return None
    meta = x14.load_trial_metadata(td / 'trial_meta.yaml')
    px4, gt, tm, _ = TE.read_truth(mp.parent)
    g_stamp = [s for _, s, _, _ in gt]
    if len(gt) < 3 or any(b < a for a, b in zip(g_stamp, g_stamp[1:])):
        return None
    sp = spawn_params(scenario_location(x14.ept._coords(tid)[0]))
    spawn = (sp['spawn_x'], sp['spawn_y'], sp['spawn_z'])
    g_loc = [L.world_to_local(p, spawn) for _, _, p, _ in gt]
    kind = L.px4_clock_kind([t for t, _, _, _ in px4], [ts for _, ts, _, _ in px4], g_stamp)
    if kind == 'wall':
        cmap = L.wall_to_sim_map([s for _, s, _, _ in tm], [hw for _, _, hw, _ in tm])
        if cmap is None:
            return None
        a, k = cmap
        px4 = [(t, (ts - a) / k, (tsam - a) / k, p) for t, ts, tsam, p in px4]
    elif kind != 'sim':
        return None
    inputs = x14.read_bag(mp.parent, episode_duration_s=meta.wall_clock_s)
    _, user_pos, _, _ = x14._resolve_trial_params(meta, tid)
    user_at = x14.user_position_lookup(user_pos, inputs.user_position_msgs)
    rows = []
    for t, _, tsam, p in px4:
        q = L.interp_at(g_stamp, g_loc, tsam)
        if q is not None:
            rows.append((p, q, user_at(t)))
    return {'tid': tid, 'ref_alt': first_ref_alt(mp.parent), 'rows': rows} if rows else None


def main() -> None:
    run, csv_path = Path(sys.argv[1]), sys.argv[2]
    inter = '--interaction' in sys.argv
    info = {r['trial_id']: r for r in csv.DictReader(open(csv_path, encoding='utf-8'))}
    trials = [tr for tr in (load_trial(run, tid) for tid in sorted(info)) if tr]

    def x_of(tr, p):
        v = [1.0, tr['ref_alt'], p[2]]
        return v + [tr['ref_alt'] * p[2]] if inter else v

    def sel(tr):
        return [r for r in tr['rows'] if math.dist(r[0], r[2]) < NEAR_M] if inter else tr['rows'][::5]

    def fit(ts):
        X = np.array([x_of(tr, p) for tr in ts for p, _, _ in sel(tr)])
        y = np.array([q[2] - p[2] for tr in ts for p, q, _ in sel(tr)])
        return np.linalg.lstsq(X, y, rcond=None)[0]

    def corrected_min(tr, c):
        return min(math.dist((p[0], p[1], p[2] + float(np.dot(c, x_of(tr, p)))), u) for p, _, u in tr['rows'])

    print('# 1. 시행별 ref_alt · 시작 오프셋 z · 참값 최근접 · 추정 최근접 (ref_alt 오름차순)')
    for tr in sorted(trials, key=lambda tr: tr['ref_alt']):
        r = info[tr['tid']]
        print(f"{tr['tid']} | ref_alt {tr['ref_alt']:.4f} | start_off_z {r['start_off_z']} | "
              f"truth {r['min_dist_truth']} | est {r['min_dist_est']}")
    coef = fit(trials)
    print(f"\n# 2. 회귀 e_z ~ {'[1, ref_alt, z, ref_alt·z] (사용자 1.2 m 안 표본)' if inter else '[1, ref_alt, z] (5 표본마다)'}")
    print('계수', [round(float(c), 5) for c in coef])
    res = []
    for i, tr in enumerate(trials):
        c = fit(trials[:i] + trials[i + 1:])
        res.append((tr, min(math.dist(q, u) for _, q, u in tr['rows']),
                    min(math.dist(p, u) for p, _, u in tr['rows']), corrected_min(tr, c)))
    raw = [e - t for _, t, e, _ in res]
    cor = [k - t for _, t, _, k in res]
    print(f'시행 {len(res)} · 추정 − 참값 최근접: 평균 {np.mean(raw):.4f} · 최대 {max(raw):.4f}')
    print(f'시행 하나씩 뺀 보정 − 참값: 평균 {np.mean(cor):.4f} · 표준편차 {np.std(cor):.4f} · '
          f'최소 {min(cor):.4f} · 최대 {max(cor):.4f}')
    print(f'참값 < r_min {sum(t < R_MIN for _, t, _, _ in res)} · 보정 < r_min {sum(k < R_MIN for _, _, _, k in res)} · '
          f'둘 다 {sum(t < R_MIN and k < R_MIN for _, t, _, k in res)}')
    th = 0.015
    low = [x for x in res if x[0]['ref_alt'] < th]
    print(f'ref_alt < {th}: 시행 {len(low)} · 그 가운데 참값 < r_min {sum(t < R_MIN for _, t, _, _ in low)} · '
          f'참값 < r_min 시행 중 ref_alt < {th} {sum(x[0]["ref_alt"] < th for x in res if x[1] < R_MIN)}')


if __name__ == '__main__':
    main()
