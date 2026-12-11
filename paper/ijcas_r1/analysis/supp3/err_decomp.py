"""위치 추정 오차 분해 — 축별 · 성분별 (2026-12-01, 별도 권고 "β 를 키우기보다 추정 오차를 먼저 분석").

오차 e = 참값 − 추정(국부 ENU, 참값은 추정 표본 시각 timestamp_sample 로 보간). truth_error.py --series 출력에서 읽는다.
시행마다:
  - 축별 평균 · 표준편차 · 최대 |e|, 시행 시작 1 s 중앙값(시작 어긋남).
  - 최소제곱 e_axis = a + b t + k v_axis : 상수(a) · 시간 드리프트(b) · 속도 비례(k, 남은 지연 τ ≈ −k) 몫을 분산 설명률로.
  - 거리 오차 Δd = d_참값 − d_추정 과 축 기여: 수평 오차만 · 고도 오차만 넣었을 때의 Δd.
  - 최소 마진 띠(d_추정 − (1+β) r_min ≤ 0.15) 안 값만 따로.
출력: 같은 폴더 err_decomp_trials.csv · 표준 출력 요약.

실행: .venv/bin/python paper/ijcas_r1/analysis/supp3/err_decomp.py results/runs_local/supp3/series2
"""
import csv
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np

H0 = 0.15


def load(path):
    rows = [r for r in csv.DictReader(open(path)) if r['ex'] not in ('', None)]
    if not rows:
        return None
    a = {k: np.array([float(r[k]) if r[k] not in ('', 'nan') else np.nan for r in rows])
         for k in ('t', 'ex', 'ey', 'ez', 'vx', 'vy', 'vz', 'x_est', 'y_est', 'z_est', 'ux', 'uy', 'uz',
                   'd_est', 'd_truth', 'r_min', 'beta', 'epv', 'eph')}
    return a


def fit(e, t, v):
    ok = np.isfinite(e) & np.isfinite(v)
    e, t, v = e[ok], t[ok], v[ok]
    tot = np.sum((e - e.mean()) ** 2) + 1e-12
    X1 = np.c_[np.ones_like(t), t]
    r1 = e - X1 @ np.linalg.lstsq(X1, e, rcond=None)[0]
    X2 = np.c_[np.ones_like(t), t, v]
    c2 = np.linalg.lstsq(X2, e, rcond=None)[0]
    r2 = e - X2 @ c2
    # 분산 설명률: 시간 드리프트(상수 위), 속도 항(드리프트 위)
    return {'mean': float(e.mean()), 'std': float(e.std()), 'absmax': float(np.abs(e).max()),
            'drift_per_min': float(c2[1] * 60), 'k_vel': float(c2[2]),
            'R2_trend': float(1 - np.sum(r1 ** 2) / tot), 'R2_trend_vel': float(1 - np.sum(r2 ** 2) / tot),
            'rms': float(np.sqrt(np.mean(e ** 2)))}


def main(series_dir):
    out = []
    for p in sorted(Path(series_dir).glob('*.csv')):
        a = load(p)
        if a is None:
            continue
        run, tid = p.stem.split('__', 1)
        parts = tid.split('__')
        lev = next((x[2:] for x in parts if x.startswith('u-')), 'none')
        row = {'run': run, 'trial': tid, 'scenario': parts[0], 'baseline': parts[1], 'level': lev,
               'n': len(a['t'])}
        t0 = a['t'] <= a['t'][0] + 1.0
        for ax, v in (('x', 'vx'), ('y', 'vy'), ('z', 'vz')):
            f = fit(a['e' + ax], a['t'], a[v])
            for k, val in f.items():
                row[f'{ax}_{k}'] = round(val, 4)
            row[f'{ax}_start'] = round(float(np.nanmedian(a['e' + ax][t0])), 4)
        p_est = np.c_[a['x_est'], a['y_est'], a['z_est']]
        u = np.c_[a['ux'], a['uy'], a['uz']]
        e = np.c_[a['ex'], a['ey'], a['ez']]
        d_est = np.linalg.norm(p_est - u, axis=1)
        dd = np.linalg.norm(p_est + e - u, axis=1) - d_est
        dd_xy = np.linalg.norm(p_est + e * [1, 1, 0] - u, axis=1) - d_est
        dd_z = np.linalg.norm(p_est + e * [0, 0, 1] - u, axis=1) - d_est
        band = d_est - (1 + a['beta'][0]) * a['r_min'][0] <= H0
        row.update(e3_max=round(float(np.linalg.norm(e, axis=1).max()), 4),
                   dd_min=round(float(dd.min()), 4), dd_xy_min=round(float(dd_xy.min()), 4),
                   dd_z_min=round(float(dd_z.min()), 4), n_band=int(band.sum()),
                   band_dd_min=round(float(dd[band].min()), 4) if band.any() else '',
                   band_dd_xy_min=round(float(dd_xy[band].min()), 4) if band.any() else '',
                   band_dd_z_min=round(float(dd_z[band].min()), 4) if band.any() else '',
                   band_ez_mean=round(float(a['ez'][band].mean()), 4) if band.any() else '',
                   band_exy_max=round(float(np.hypot(a['ex'], a['ey'])[band].max()), 4) if band.any() else '',
                   band_ez_absmax=round(float(np.abs(a['ez'][band]).max()), 4) if band.any() else '',
                   epv_med=round(float(np.nanmedian(a['epv'])), 4), z_mean_est=round(float(np.nanmean(a['z_est'])), 3))
        out.append(row)
    dest = Path(__file__).with_name('err_decomp_trials.csv')
    with dest.open('w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=list(out[0]))
        w.writeheader()
        w.writerows(out)
    col = lambda k, rs=out: np.array([r[k] for r in rs if r[k] != ''], float)  # noqa: E731
    print(f'시행 {len(out)} → {dest}')
    for ax in 'xyz':
        print(f'{ax}: 평균 오차(시행별) 중앙 {np.median(col(ax + "_mean")):+.3f} 범위 [{col(ax + "_mean").min():+.3f}, '
              f'{col(ax + "_mean").max():+.3f}] · 시작 1 s [{col(ax + "_start").min():+.3f}, {col(ax + "_start").max():+.3f}] · '
              f'시행 안 표준편차 중앙 {np.median(col(ax + "_std")):.3f} · 최대 |e| 최대 {col(ax + "_absmax").max():.3f} · '
              f'드리프트 중앙 {np.median(col(ax + "_drift_per_min")):+.3f} m/min · R² 추세 중앙 {np.median(col(ax + "_R2_trend")):.2f} '
              f'→ +속도 {np.median(col(ax + "_R2_trend_vel")):.2f} · k 중앙 {np.median(col(ax + "_k_vel")):+.3f} s')
    br = [r for r in out if r['n_band']]
    print(f'띠에 들어간 시행 {len(br)}: 거리 오차 Δd 최소(가장 불리) 중앙 {np.median(col("band_dd_min", br)):+.3f} 최소 '
          f'{col("band_dd_min", br).min():+.3f} · 수평만 {np.median(col("band_dd_xy_min", br)):+.3f} / {col("band_dd_xy_min", br).min():+.3f} · '
          f'고도만 {np.median(col("band_dd_z_min", br)):+.3f} / {col("band_dd_z_min", br).min():+.3f}')
    print(f'  띠 안 고도 오차 평균 중앙 {np.median(col("band_ez_mean", br)):+.3f} · 띠 안 |e_z| 최대 {col("band_ez_absmax", br).max():.3f} · '
          f'띠 안 수평 |e_xy| 최대 {col("band_exy_max", br).max():.3f} · EKF epv 중앙 {np.median(col("epv_med")):.3f}')
    by = defaultdict(list)
    for r in out:
        by[r['run']].append(r['z_mean'])
    for k, v in by.items():
        print(f'  {k}: 시행별 평균 e_z 중앙 {np.median(v):+.3f} 범위 [{min(v):+.3f}, {max(v):+.3f}]')


if __name__ == '__main__':
    main(sys.argv[1])
