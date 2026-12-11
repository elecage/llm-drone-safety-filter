# -*- coding: utf-8 -*-
"""사용자-휠체어 정적 메시(visual only) 파싱 · SDF 포즈 적용 · 점-삼각형 정확 최근접점/거리.

좌표계: gz world ENU (PX4 local 아님). SDF include 포즈 (x y z roll pitch yaw) = (0, 1.5, 0, 0, 0, -1.5708)
(sim/worlds/livingroom_base.sdf). 메시 단위는 OBJ 원본 그대로 m 으로 가정(SDF <scale> 없음, 머리 높이 검증).
정확도: 최근접점은 Ericson (Real-Time Collision Detection, 5.1.5) 영역 분기, 후보 축소는 삼각형 무게중심 기준
하계(lower bound) 가지치기로 결과를 바꾸지 않는다(검증 함수 selfcheck() 가 전수 탐색과 대조).
"""
from __future__ import annotations

import math
from pathlib import Path

import numpy as np
from scipy.spatial import cKDTree

REPO = Path(__file__).resolve().parents[4]
MESH = REPO / 'sim/models/PatientWheelChair_visual/meshes/PatientWheelChair.obj'
MODEL_POSE = (0.0, 1.5, 0.0, 0.0, 0.0, -1.5708)  # livingroom_base.sdf include pose (x y z r p y)


def load_obj(path: Path = MESH):
    verts, faces = [], []
    for line in path.read_text(errors='replace').splitlines():
        if line.startswith('v '):
            s = line.split()
            verts.append([float(s[1]), float(s[2]), float(s[3])])
        elif line.startswith('f '):
            idx = [int(tok.split('/')[0]) - 1 for tok in line.split()[1:]]
            for k in range(1, len(idx) - 1):  # 부채꼴 삼각분할
                faces.append([idx[0], idx[k], idx[k + 1]])
    return np.asarray(verts, float), np.asarray(faces, int)


def pose_matrix(x, y, z, roll, pitch, yaw):
    """SDF 포즈 → 4x4. 회전 R = Rz(yaw)·Ry(pitch)·Rx(roll) (SDF 관례)."""
    cr, sr, cp, sp, cy, sy = math.cos(roll), math.sin(roll), math.cos(pitch), math.sin(pitch), math.cos(yaw), math.sin(yaw)
    rx = np.array([[1, 0, 0], [0, cr, -sr], [0, sr, cr]])
    ry = np.array([[cp, 0, sp], [0, 1, 0], [-sp, 0, cp]])
    rz = np.array([[cy, -sy, 0], [sy, cy, 0], [0, 0, 1]])
    m = np.eye(4)
    m[:3, :3] = rz @ ry @ rx
    m[:3, 3] = [x, y, z]
    return m


def world_triangles(path: Path = MESH, pose=MODEL_POSE):
    v, f = load_obj(path)
    m = pose_matrix(*pose)
    vw = (np.c_[v, np.ones(len(v))] @ m.T)[:, :3]
    tri = vw[f]  # (F,3,3)
    return vw, tri[:, 0], tri[:, 1], tri[:, 2]


def closest_point_on_triangles(p, a, b, c):
    """쌍 단위 (M,3) 입력: 각 p_i 와 삼각형 i 의 최근접점. 반환 (M,3)."""
    ab, ac = b - a, c - a
    ap = p - a
    d1 = np.einsum('ij,ij->i', ab, ap)
    d2 = np.einsum('ij,ij->i', ac, ap)
    bp = p - b
    d3 = np.einsum('ij,ij->i', ab, bp)
    d4 = np.einsum('ij,ij->i', ac, bp)
    cp = p - c
    d5 = np.einsum('ij,ij->i', ab, cp)
    d6 = np.einsum('ij,ij->i', ac, cp)
    vc = d1 * d4 - d3 * d2
    vb = d5 * d2 - d1 * d6
    va = d3 * d6 - d5 * d4

    def sdiv(num, den):
        den = np.where(np.abs(den) < 1e-30, 1.0, den)
        return num / den

    v_ab = sdiv(d1, d1 - d3)[:, None]
    w_ac = sdiv(d2, d2 - d6)[:, None]
    w_bc = sdiv(d4 - d3, (d4 - d3) + (d5 - d6))[:, None]
    denom = va + vb + vc
    vi = sdiv(vb, denom)[:, None]
    wi = sdiv(vc, denom)[:, None]
    conds = [
        (d1 <= 0) & (d2 <= 0),                       # 꼭짓점 A
        (d3 >= 0) & (d4 <= d3),                      # 꼭짓점 B
        (vc <= 0) & (d1 >= 0) & (d3 <= 0),           # 변 AB
        (d6 >= 0) & (d5 <= d6),                      # 꼭짓점 C
        (vb <= 0) & (d2 >= 0) & (d6 <= 0),           # 변 AC
        (va <= 0) & ((d4 - d3) >= 0) & ((d5 - d6) >= 0),  # 변 BC
    ]
    choices = [
        a,
        b,
        a + v_ab * ab,
        c,
        a + w_ac * ac,
        b + w_bc * (c - b),
    ]
    conds = [cd[:, None] for cd in conds]
    return np.select(conds, choices, default=a + ab * vi + ac * wi)


def point_triangle_distance(p, a, b, c):
    q = closest_point_on_triangles(p, a, b, c)
    return np.linalg.norm(p - q, axis=1), q


class Body:
    """메시 삼각형 + 가지치기용 무게중심 KD-tree. nearest(P) → (거리, 최근접점, 삼각형 인덱스)."""

    def __init__(self, path: Path = MESH, pose=MODEL_POSE):
        self.verts, self.A, self.B, self.C = world_triangles(path, pose)
        self.G = (self.A + self.B + self.C) / 3.0
        rt = np.max(np.stack([np.linalg.norm(self.G - x, axis=1) for x in (self.A, self.B, self.C)]), axis=0)
        self.Rmax = float(rt.max())
        self.tree_G = cKDTree(self.G)
        self.tree_V = cKDTree(self.verts)

    def nearest(self, P):
        """정확 최단 거리. 점 i 마다 후보 = |G_t − p_i| ≤ d_ub_i + R_max 인 삼각형(하계 가지치기, 결과 불변)."""
        P = np.asarray(P, float)
        d_ub, _ = self.tree_V.query(P)           # 정점은 면 위에 있으므로 상계
        out_d = np.empty(len(P))
        out_q = np.empty((len(P), 3))
        out_t = np.empty(len(P), dtype=int)
        for i in range(len(P)):
            cand = np.asarray(self.tree_G.query_ball_point(P[i], d_ub[i] + self.Rmax), dtype=int)
            if cand.size == 0:
                cand = np.asarray([self.tree_G.query(P[i])[1]], dtype=int)
            pp = np.broadcast_to(P[i], (cand.size, 3))
            dd, qq = point_triangle_distance(pp, self.A[cand], self.B[cand], self.C[cand])
            j = int(np.argmin(dd))
            out_d[i], out_q[i], out_t[i] = dd[j], qq[j], cand[j]
        return out_d, out_q, out_t


def selfcheck(n: int = 300, seed: int = 0) -> float:
    """가지치기 거리 == 전수 탐색 거리 확인. 최대 절대 오차 반환."""
    body = Body()
    rng = np.random.default_rng(seed)
    P = np.c_[rng.uniform(-0.8, 0.8, n), rng.uniform(0.5, 2.5, n), rng.uniform(-0.2, 2.0, n)]
    d_fast, _, _ = body.nearest(P)
    best = np.full(n, np.inf)
    for i in range(n):
        dd, _ = point_triangle_distance(np.broadcast_to(P[i], (len(body.A), 3)), body.A, body.B, body.C)
        best[i] = dd.min()
    return float(np.abs(d_fast - best).max())
