"""실험 F 분석 — PX4 속도 계단 응답 (별도 모의 의견서 M7, 2026-12-01).

입력 = scripts/px4_velocity_char.py 의 CSV. 단계마다 명령 축의 응답에서
  - 시정수 τ: 계단 시작부터 변화량의 63 % 에 처음 닿는 시간(1 차 지연이면 τ)
  - 오버슈트: 목표를 넘은 최대치 / 계단 크기
  - 최대 추종 오차: 단계 동안 |명령 − 추정 속도|(세 축 노름)의 최대
  - 정지 거리: 정지 단계(x0 · y0 · z0)에서 명령 0 이후 이동한 거리
  - 지연: 변화량의 10 % 에 처음 닿는 시간(순수 지연 + 초기 응답)
  주의: 1 차 형식은 기록 주기가 20 Hz(tick)라 시간 분해능 0.05 s, 2 차 형식(nav_state 열)은 위치 메시지마다 기록한다. τ(63 %)는 순수 지연을 포함한다.
  가짜 1 차 지연 자료(τ 0.30 s · 지연 0.05 s)로 점검하면 τ 0.30 · 10 % 지연 0.05 s 로, ±1 기록 주기 안에서 되찾는다.
  - 계단 뒤 0.25 · 0.5 s 의 추종 오차 |명령 − 추정 속도|(명령 축) — 따름정리 5 의 ē 가 계단 직후 어디까지 큰지
를 내고, 1 차 지연 모델(τ = 1/γ = 0.25 s)과 비교한다.
실행: .venv/bin/python paper/ijcas_r1/analysis/expF/analyze_velocity_char.py <char.csv>
"""
import csv
import sys
from collections import defaultdict

import numpy as np

AX = {'x': 'vx', 'y': 'vy', 'z': 'vz'}


def main(path):
    rows = list(csv.DictReader(open(path)))
    # 2026-12-01 1 차 실행: 2 회째 반복부터 Tier 0 고도 상한 근처에서 offboard 명령이 먹지 않았다 — nav_state 열이 있으면
    # offboard(14)가 아닌 표본이 들어간 단계 전체를 뺀다(없으면 1 차 형식, 모든 표본 사용).
    if rows and 'nav_state' in rows[0]:
        bad_steps = set()
        rep = 0
        for i, r in enumerate(rows):
            if i and r['step'] == 'hold' and rows[i - 1]['step'] != 'hold':
                rep += 1
            r['_rep'] = rep
            if r['nav_state'] != '14':
                bad_steps.add((rep, r['step']))
        n0 = len(rows)
        rows = [r for r in rows if (r['_rep'], r['step']) not in bad_steps]
        print(f'offboard 아닌 표본이 든 단계 {len(bad_steps)} 개 제외({n0 - len(rows)} 표본): {sorted(bad_steps)[:8]}')
    segs, cur, key = [], [], None
    for r in rows:
        if r['step'] != key and cur:
            segs.append((key, cur)); cur = []
        key = r['step']; cur.append(r)
    if cur:
        segs.append((key, cur))
    stats = defaultdict(lambda: defaultdict(list))
    prev_last = None
    for name, seg in segs:
        t = np.array([float(r['t']) for r in seg]); t -= t[0]
        cmd = np.array([[float(r[k]) for k in ('cmd_vx', 'cmd_vy', 'cmd_vz')] for r in seg])
        vel = np.array([[float(r[k]) for k in ('vx', 'vy', 'vz')] for r in seg])
        pos = np.array([[float(r[k]) for k in ('x', 'y', 'z')] for r in seg])
        stats[name]['max_err'].append(float(np.max(np.linalg.norm(cmd - vel, axis=1))))
        if name != 'hold':
            ax = name[0]; j = 'xyz'.index(ax)
            v0, v1 = vel[0, j], cmd[0, j]
            dv = v1 - v0
            if abs(dv) > 0.1:
                frac = (vel[:, j] - v0) / dv
                hit = np.where(frac >= 0.632)[0]
                stats[name]['tau'].append(float(t[hit[0]]) if hit.size else np.nan)
                h10 = np.where(frac >= 0.1)[0]
                stats[name]['delay'].append(float(t[h10[0]]) if h10.size else np.nan)
                for tq in (0.25, 0.5):
                    k = np.searchsorted(t, tq)
                    if k < len(t):
                        stats[name][f'err{tq}'].append(float(abs(cmd[k, j] - vel[k, j])))
                stats[name]['overshoot'].append(float(max(0.0, np.max(frac) - 1.0)))
            if name.endswith('0'):
                start = prev_last if prev_last is not None else pos[0]
                stats[name]['stop_dist'].append(float(np.linalg.norm(pos[-1] - start)))
        prev_last = pos[-1]
    print('단계 · 반복 · τ 중앙[s](최소–최대) · 10 % 지연 중앙[s] · 오버슈트 최대 · 최대 추종 오차 중앙/최대[m/s] · '
          '0.25 s · 0.5 s 뒤 오차 중앙[m/s] · 정지 거리 중앙/최대[m]')
    for name in ('x+', 'x-', 'x0', 'y-', 'y+', 'y0', 'z+', 'z-', 'z0'):
        s = stats[name]
        tau = np.array(s['tau']) if s['tau'] else np.array([np.nan])
        sd = np.array(s['stop_dist']) if s['stop_dist'] else np.array([np.nan])
        md = lambda k: float(np.nanmedian(s[k])) if s[k] else float('nan')  # noqa: E731
        print(f"{name} · {len(s['max_err'])} · {np.nanmedian(tau):.3f}({np.nanmin(tau):.3f}–{np.nanmax(tau):.3f}) · "
              f"{md('delay'):.3f} · {max(s['overshoot']) if s['overshoot'] else float('nan'):.3f} · "
              f"{np.median(s['max_err']):.3f}/{np.max(s['max_err']):.3f} · {md('err0.25'):.3f} · {md('err0.5'):.3f} · "
              + (f"{np.nanmedian(sd):.3f}/{np.nanmax(sd):.3f}" if np.isfinite(sd).any() else '--'))


if __name__ == '__main__':
    main(sys.argv[1])
