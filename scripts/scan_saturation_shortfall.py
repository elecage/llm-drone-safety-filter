"""종전 솔버의 포화 비례 축소가 CBF 제약을 깬 빈도 — 기존 bag 사후 점검 (ADR-0051 D11).

배경: 2026-10-22 이전 `cbf_qp._cbf_qp_solve` 는 해의 크기가 $u_\\text{max}$ 를 넘으면 해 전체를
비례 축소했다. 우변이 양수이고 공칭 입력에 접선 성분이 있으면 축소 뒤 $\\hat n^T u$ 가 우변보다
작아져 제약이 깨진다(최악 부족분 $u_\\text{max}(1 - 1/\\sqrt 2)$ ≈ 0.146 m/s). bag 에는 공칭 명령이
없으므로, 기록된 안전 명령을 그 직전 위치·신뢰도로 재구성한 제약 우변과 비교한다.

판정
- 귀속 부족분 = min(rhs, u_max) − n̂ᵀu_safe [m/s]. 새 솔버가 낼 법선 성분(실행 가능하면 rhs,
  실행 불가능하면 u_max)보다 종전 출력이 얼마나 모자랐는지다. 실행 불가능 자체(rhs > u_max)는
  솔버로 고칠 수 없으므로 따로 센다(n_infeasible).
- 포화 귀속 위반: ‖u_safe‖ ≥ 0.98 u_max 이고 귀속 부족분 > 0.02 m/s.
- 비포화 부족분(‖u_safe‖ 작음)은 위치·신뢰도 수신 시점 재구성 오차의 기준선으로 함께 센다.

재구성 가정 (근사)
- 메시지는 bag 의 도착 순서(sqlite row id)로 재생한다. 필터가 쓴 시각 대신 bag 기록 시각으로
  신뢰도 변화율을 잰다(필터는 ROS 시각). 따라서 B2 계열의 rhs 는 근사다.
- 파라미터: S5·S6 공통 r_min 0.9 · r_max 1.8 · γ 4 · u_max 0.5 (scenario_params). 버퍼는 실행
  이름에 'buf015' 가 있으면 0.15 m, 아니면 0. B1a = r_min, B1b = r_max, B2–B4 = r(c̃). B0 제외.

실행 (sim 호스트, 표준 라이브러리만 — 측정 실험이 돌지 않는 시간에):
  ssh sim-host 'cd ~/LLM_Drone/results/runs && /usr/bin/python3 -' \\
    < scripts/scan_saturation_shortfall.py > saturation_shortfall.csv
"""
import glob
import math
import os
import sqlite3
import struct
import sys

POS = '/fmu/out/vehicle_local_position_v1'
TWIST = '/cmd/trajectory_setpoint_safe'
CONF = '/intent/grounding_confidence'
USER = (-0.5, 2.0, 0.95)  # S5·S6 사용자 local ENU (scan_bag_position_integrity 와 동일)
R_MIN, R_MAX, GAMMA, U_MAX = 0.9, 1.8, 4.0, 0.5
SAT_FRAC, SHORT_TOL = 0.98, 0.02


def _twist_linear(data):
    # CDR: 4 B 캡슐화 + Header(stamp 8 B, frame_id = uint32 길이 + 문자열) + 8 B 정렬 + Vector3 float64.
    (n,) = struct.unpack_from('<I', data, 12)
    p = 16 + n - 4  # 캡슐화 헤더 뒤 기준 상대 위치
    p = (p + 7) & ~7
    return struct.unpack_from('<ddd', data, 4 + p)


def _baseline(trial):
    parts = trial.split('__')
    return parts[1] if len(parts) > 1 else ''


def scan_trial(trial_dir, buffer):
    base = _baseline(os.path.basename(trial_dir))
    if base in ('', 'b0'):
        return None
    rows = []
    for db in sorted(glob.glob(os.path.join(trial_dir, '*.db3'))):
        con = sqlite3.connect('file:' + db + '?mode=ro', uri=True)
        tids = dict(con.execute('select name, id from topics').fetchall())
        want = {tids[k]: k for k in (POS, TWIST, CONF) if k in tids}
        if want:
            q = ('select id, timestamp, topic_id, data from messages where topic_id in (%s) order by id'
                 % ','.join(str(t) for t in want))
            rows += [(db, i, ts, want[tid], d) for i, ts, tid, d in con.execute(q)]
        con.close()
    pos = None
    c = c_t = None
    c_dot = 0.0
    has_conf = False
    n = n_sat = 0
    sat_short = []
    other_short = 0
    n_infeasible = 0
    span = R_MAX - R_MIN
    for _, _, ts, topic, data in rows:
        if topic == POS:
            x, y, z = struct.unpack_from('<fff', data, 24)
            pos = (y, x, -z)
        elif topic == CONF:
            has_conf = True
            (val,) = struct.unpack_from('<f', data, 4)
            val = min(max(val, 0.0), 1.0) if math.isfinite(val) else 0.0
            t = ts / 1e9
            if c is not None and t - c_t > 1e-6:
                c_dot = (val - c) / (t - c_t)
            c, c_t = val, t
        elif topic == TWIST and pos is not None:
            if base in ('b1', 'b1a'):
                r, r_dot = R_MIN, 0.0
            elif base == 'b1b':
                r, r_dot = R_MAX, 0.0
            else:
                if c is None:
                    continue
                r, r_dot = R_MIN + (1.0 - c) * span, -span * c_dot
            rel = [pos[k] - USER[k] for k in range(3)]
            d = math.sqrt(sum(v * v for v in rel))
            if d < 1e-6:
                continue
            nh = [v / d for v in rel]
            u = _twist_linear(data)
            rhs = -GAMMA * (d - r - buffer) + r_dot
            if rhs > U_MAX:
                n_infeasible += 1
            short = min(rhs, U_MAX) - sum(nh[k] * u[k] for k in range(3))
            unorm = math.sqrt(sum(v * v for v in u))
            n += 1
            if unorm >= SAT_FRAC * U_MAX:
                n_sat += 1
                if short > SHORT_TOL:
                    sat_short.append(short)
            elif short > SHORT_TOL:
                other_short += 1
    if base not in ('b1', 'b1a', 'b1b') and not has_conf:
        return base, 0, 0, 0, 0.0, 0, 0, 'no_confidence'
    mx = max(sat_short) if sat_short else 0.0
    return base, n, n_sat, len(sat_short), mx, other_short, n_infeasible, ''


def main():
    dirs = sorted({os.path.dirname(p) for p in glob.glob('**/*.db3', recursive=True)
                   if '/_superseded/' not in '/' + p.replace(os.sep, '/')})  # 이전 시도 보관본 제외(ADR-0051 D9)
    print('run,backbone,trial,baseline,n_cmd,n_saturated,n_sat_violation,max_sat_shortfall,'
          'n_unsat_shortfall,n_infeasible,note')
    tot = [0, 0, 0]
    for d in dirs:
        parts = d.split('/')
        run, trial = parts[0], parts[-1]
        backbone = parts[1] if len(parts) > 2 else ''
        if not trial.startswith(('S5', 'S6')):
            continue
        res = scan_trial(d, 0.15 if 'buf015' in run else 0.0)
        if res is None:
            continue
        base, n, ns, nv, mx, no, ni, note = res
        tot[0] += n
        tot[1] += nv
        tot[2] += 1 if nv else 0
        print(f'{run},{backbone},{trial},{base},{n},{ns},{nv},{mx:.3f},{no},{ni},{note}')
    print(f'# 명령 {tot[0]} 개 중 포화 귀속 위반 {tot[1]} 개, 해당 시행 {tot[2]} 개', file=sys.stderr)


if __name__ == '__main__':
    main()
