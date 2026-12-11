# -*- coding: utf-8 -*-
"""시행별 드론 구(외반경 0.27 m) — 사용자·휠체어 메시 표면 최단 여유 계산 (호스트 .venv).

입력: trial_index.csv · gt_poses.npz (extract_gt.py 산출, 컨테이너에서 생성).
출력: body_clearance.csv (시행별). 요약은 summary.md 에 손으로 옮긴다.
  surface clearance = min_i ( dist(p_i, 메시 표면) ) − 0.27 m,  p_i = 참값 드론 위치(world ENU).
  center_to_head_ref = min_i |p_i − 사용자 기준점(world)|.
"""
from __future__ import annotations

import csv
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import mesh_geom as M  # noqa: E402

DRONE_R = 0.27
OUT = HERE / 'body_clearance.csv'


def region(z: float) -> str:
    if z < 0.3:
        return 'low_0-0.3m'
    if z < 0.6:
        return 'seat_lap_0.3-0.6m'
    if z < 1.0:
        return 'torso_0.6-1.0m'
    if z < 1.3:
        return 'head_1.0-1.3m'
    return 'upper_gt1.3m_nonhead'


def trial_min(body: M.Body, P: np.ndarray):
    """전체 점 중 최단 거리 (정확, 전수 삼각형). 점 i 는 d_ub 상계 이상이면 최소가 될 수 없어 제외(정확)."""
    d_ub, _ = body.tree_V.query(P)
    m_ub = float(d_ub.min())
    dc, _ = body.tree_G.query(P)
    keep = np.where(dc - body.Rmax <= m_ub + 1e-12)[0]
    best_d, best_q, best_t, best_p = np.inf, None, -1, None
    F = len(body.A)
    chunk = max(1, 300000 // F)
    for s0 in range(0, keep.size, chunk):
        ids = keep[s0:s0 + chunk]
        pp = np.repeat(P[ids], F, axis=0)                      # (n*F, 3)
        aa = np.tile(body.A, (len(ids), 1))
        bb = np.tile(body.B, (len(ids), 1))
        cc = np.tile(body.C, (len(ids), 1))
        q = M.closest_point_on_triangles(pp, aa, bb, cc)
        dd = np.linalg.norm(pp - q, axis=1).reshape(len(ids), F)
        jj = np.argmin(dd, axis=1)
        dmin = dd[np.arange(len(ids)), jj]
        k = int(np.argmin(dmin))
        if dmin[k] < best_d:
            best_d = float(dmin[k])
            best_t = int(jj[k])
            best_q = q.reshape(len(ids), F, 3)[k, best_t].copy()
            best_p = P[ids[k]].copy()
    return best_d, best_p, best_q, best_t, keep.size


def main():
    body = M.Body()
    idx = list(csv.DictReader((HERE / 'trial_index.csv').open()))
    npz = np.load(HERE / 'gt_poses.npz')
    rows = []
    n_done = 0
    for r in idx:
        if not r['row_key'] or r['excluded_reason'] and r['excluded_reason'] != 'B0_no_filter':
            continue
        P = npz[r['row_key']].astype(float)
        user = np.array([float(r['user_world_x']), float(r['user_world_y']), float(r['user_world_z'])])
        d_head = float(np.linalg.norm(P - user, axis=1).min())
        d_surf, p_at, q_at, tri, n_cand = trial_min(body, P)
        zq = float(q_at[2])
        in_box = int(np.sum((P[:, 0] >= body.verts[:, 0].min()) & (P[:, 0] <= body.verts[:, 0].max()) &
                            (P[:, 1] >= body.verts[:, 1].min()) & (P[:, 1] <= body.verts[:, 1].max()) &
                            (P[:, 2] <= body.verts[:, 2].max())))
        rows.append({
            'cell': r['cell'], 'run': r['run'], 'backbone': r['backbone'], 'trial_id': r['trial_id'],
            'baseline': r['baseline'], 'scenario': r['scenario'], 'n_gt': len(P),
            'min_center_to_head_ref_m': round(d_head, 4),
            'min_surface_clearance_body_chair_m': round(d_surf - DRONE_R, 4),
            'min_surface_distance_m': round(d_surf, 4),
            'drone_x_at_min': round(p_at[0], 4), 'drone_y_at_min': round(p_at[1], 4), 'drone_z_at_min': round(p_at[2], 4),
            'closest_mesh_x': round(q_at[0], 4), 'closest_mesh_y': round(q_at[1], 4), 'closest_mesh_z': round(zq, 4),
            'closest_region': region(zq), 'closest_triangle': tri,
            'n_gt_in_mesh_box': in_box, 'n_candidates_checked': n_cand,
        })
        n_done += 1
        if n_done % 100 == 0:
            print('done', n_done, flush=True)
    keys = list(rows[0].keys())
    with open(OUT, 'w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=keys)
        w.writeheader()
        w.writerows(rows)
    print('wrote', OUT, len(rows), 'rows')


if __name__ == '__main__':
    main()
