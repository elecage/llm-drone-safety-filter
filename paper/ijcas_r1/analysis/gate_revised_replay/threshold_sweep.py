"""게이트 문턱 민감도 — 본 수집 B4 결정을 수정 게이트 코드로 문턱만 바꿔 재생 (별도 모의 의견서 Minor 9, 2026-12-01).

문턱 c_lo = 0.4 · c_hi = 0.7 은 ADR-0013 D4(2026-05-25)가 설계 단계 1 차 시안으로 정했다. 같은 ADR 이 남긴 격자
c_lo ∈ {0.3, 0.4, 0.5} × c_hi ∈ {0.6, 0.7, 0.8} 로 기록 입력(replay_gate.py 와 같은 규칙)을 재생해 결정이 명목 문턱과
달라지는 수를 센다. 비행을 다시 하지 않으므로 결정이 달라진 뒤의 비행 결과는 이 재생이 말하지 않는다.

실행: .venv/bin/python paper/ijcas_r1/analysis/gate_revised_replay/threshold_sweep.py results/runs_local/ijcas_r1_fullrun12
"""
import dataclasses
import json
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
sys.path.insert(0, str(HERE))
import replay_gate as RG  # noqa: E402

sys.path.insert(0, str(ROOT / 'safety/tier2_gate'))
from tier2_gate.catalog import Geofence  # noqa: E402
from tier2_gate.contradicts import Activity  # noqa: E402
from tier2_gate.gate import gate  # noqa: E402
from tier2_gate.state import GateSession  # noqa: E402
from tier2_gate.thresholds import DEFAULT  # noqa: E402


def run(trials, params, th):
    out = []
    for tr in trials:
        p = params[tr['scenario']]
        gf = Geofence(xmin=p['geofence_xmin'], xmax=p['geofence_xmax'], ymin=p['geofence_ymin'],
                      ymax=p['geofence_ymax'], zmin=p['geofence_zmin'], zmax=p['geofence_zmax'])
        known = frozenset(json.loads(p['known_objects_json']))
        tp = {k: tuple(float(x) for x in v) for k, v in json.loads(p['target_poses_json']).items()}
        s = GateSession(target_poses=tp, dock_pos_enu=tuple(float(x) for x in json.loads(p['dock_pos_json'])))
        res = []
        for d in tr['decisions']:
            sigma, theta, c = d.get('sigma'), d.get('theta'), d.get('c')
            if sigma is None or c is None or not isinstance(theta, dict):
                res.append(None)
                continue
            if d.get('activity'):
                s.activity = Activity[d['activity']]
            r = gate(sigma, theta, float(c), sigma_prev=s.sigma_prev, theta_prev=s.theta_prev, activity=s.activity,
                     geofence=gf, known_objects=known, state=s.to_gate_state(now=d['t']), thresholds=th)
            if r.decision.value == 'accept':
                s.on_accept(sigma, theta)
            elif r.decision.value == 'confirm':
                s.on_confirm(now=d['t'])
            res.append((r.decision.value, sigma))
        out.append(res)
    return out


def main(run_dir):
    trials = RG.collect(run_dir)
    params = RG.gate_params()
    base = run(trials, params, DEFAULT)
    n = sum(len(r) for r in base)
    print(f'시행 {len(trials)} · 결정 {n} · 명목 c_lo {DEFAULT.c_lo} · c_hi {DEFAULT.c_hi}')
    for lo in (0.3, 0.4, 0.5):
        for hi in (0.6, 0.7, 0.8):
            th = dataclasses.replace(DEFAULT, c_lo=lo, c_hi=hi)
            alt = run(trials, params, th)
            ch = Counter()
            for tr, b, a in zip(trials, base, alt):
                for x, y in zip(b, a):
                    if x and y and x[0] != y[0]:
                        ch[(tr['backbone'], x[1], x[0], y[0])] += 1
            print(f'c_lo {lo} · c_hi {hi}: 바뀐 결정 {sum(ch.values())}', dict(ch) if ch else '')


if __name__ == '__main__':
    main(sys.argv[1])
