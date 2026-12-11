# -*- coding: utf-8 -*-
"""머리 기준점에서 몸 · 휠체어 메시까지 방향별 범위 (모의 10 회차 결정 C (가), 2026-12-06).

질문: 드론 중심이 머리 기준점 H = (0, 1.5, 1.1) 에서 반경 r 구 위에 있을 때, 반경 0.27 m 드론 몸체가
사용자 · 휠체어 메시에 닿을 수 있는 방향은 어디인가. r = r_min 0.9 m 와 측정 버퍼 (1+β) r_min = 1.215 m.
방향: 피보나치 구 20,000 방향(단위 구 면적 등분). 바닥(z = 0) 아래 점은 제외해 따로 센다.
또 메시 꼭짓점의 H 거리 분포(최대 · 0.9 m · 1.215 m 밖 비율 · 부위)를 낸다.
실행: .venv/bin/python paper/ijcas_r1/analysis/body_clearance/body_extent.py > .../body_extent.md
"""
import numpy as np
import mesh_geom as M

H = np.array([0.0, 1.5, 1.1])
DRONE_R = 0.27
N = 20000


def fib(n):
    i = np.arange(n) + 0.5
    phi = np.arccos(1 - 2 * i / n)
    th = np.pi * (1 + 5 ** 0.5) * i
    return np.c_[np.cos(th) * np.sin(phi), np.sin(th) * np.sin(phi), np.cos(phi)]


def main():
    body = M.Body()
    v = body.verts
    dv = np.linalg.norm(v - H, axis=1)
    print('# 머리 기준점에서 몸 · 휠체어 메시까지 방향별 범위\n')
    print(f'메시 꼭짓점 {len(v)} · H 거리 최대 {dv.max():.3f} m (그 점 z {v[dv.argmax(), 2]:.2f} m, 세계 {np.round(v[dv.argmax()], 2).tolist()})')
    for r in (0.9, 1.215):
        out = dv > r
        zr = f'{v[out, 2].min():.2f}–{v[out, 2].max():.2f} m' if out.any() else '--'
        print(f'- H 에서 {r} m 밖 꼭짓점 {np.mean(out) * 100:.1f} % · 그 z 범위 {zr}')
    D = fib(N)
    # 사용자 정면 방향: 메시 꼭짓점 무게중심의 수평 방향과 반대가 아닌, 발판(낮은 z) 꼭짓점의 수평 평균 방향
    low = v[v[:, 2] < 0.3]
    fwd = (low.mean(axis=0) - H)[:2]
    fwd = fwd / np.linalg.norm(fwd)
    print(f'정면(발판 쪽) 수평 방향 (세계 x, y) = {np.round(fwd, 2).tolist()}\n')
    print('| 구 반경 [m] | 바닥 위 방향 | 접촉 가능 방향(표면 여유 < 0) | 비율 | 그 방향 고도각 범위 [°] | 정면과 수평 각 범위 [°] | 가장 깊은 겹침 [m] · 고도각 |')
    print('|---|---|---|---|---|---|---|')
    for r in (0.9, 1.215):
        P = H + r * D
        above = P[:, 2] > 0.0
        d, q, t = body.nearest(P[above])
        gap = d - DRONE_R
        Da = D[above]
        el = np.degrees(np.arcsin(Da[:, 2]))
        az = np.degrees(np.arccos(np.clip((Da[:, :2] @ fwd) / np.maximum(np.linalg.norm(Da[:, :2], axis=1), 1e-9), -1, 1)))
        c = gap < 0
        rng = lambda x: f'{x.min():.0f} – {x.max():.0f}' if x.size else '--'
        deep = f'{gap.min():.3f} · {el[gap.argmin()]:.0f}°' if c.any() else f'(최소 여유 {gap.min():.3f})'
        print(f'| {r} | {above.sum()} | {c.sum()} | {c.mean() * 100:.1f} % | {rng(el[c])} | {rng(az[c])} | {deep} |')
        # 고도각 띠별 접촉 비율
        for lo, hi in ((-90, -45), (-45, -20), (-20, 0), (0, 30), (30, 90)):
            m = (el >= lo) & (el < hi)
            if m.any():
                print(f'|  | 고도각 {lo}–{hi}° | {np.sum(c & m)}/{m.sum()} | {np.mean(c[m]) * 100:.1f} % | | | |')
    print('\n표면 여유 = 드론 중심 – 메시 최근접 거리 − 0.27 m. 고도각은 H 기준(위 +). 정면 = 발판 꼭짓점(z < 0.3 m)의 수평 평균 방향.')


if __name__ == '__main__':
    main()
