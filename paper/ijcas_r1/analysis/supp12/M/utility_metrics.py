# -*- coding: utf-8 -*-
"""셀 M(ADR-0051 D48) 절충 그림용 시행별 유용성 지표 — 작업 성공 · 완료 시간 · 경로 길이 (외부 모의 심사 7 회차 MC2 · MC4).

작업 성공은 metrics_aggregator 와 같은 기하 판정(task_success_geom.trial_task_success — 기대 관측 지점에 허용오차
안으로 한 번이라도 도달). 여기서는 그 첫 도달 시각과 그때까지의 경로 길이를 함께 낸다.
  t_reach      = 첫 도달 시각 − 첫 위치 표본 시각 [s] (도달 못 하면 빈칸)
  path_reach   = 첫 위치 표본부터 첫 도달까지 추정 위치 경로 길이 [m]
  path_total   = 시행 전체 경로 길이 [m]
위치는 PX4 추정(작업 성공 판정과 같은 신호). 관측 지점 기하는 run manifest 의 vantage_standoff_m(없으면 기본).
머그컵 장면(S5)은 출발점이 이미 관측 지점 허용오차 안이라 t_reach · path_reach 가 늘 0 이다 — 시간 · 경로 지표는 소파 장면(S6)에서만 뜻이 있다.
점검(2026-12-04): 셀 K Gemma 120 시행에서 success 가 extract_per_trial 의 SR 과 120/120 일치.
컨테이너 PYTHONPATH 에 /workspace/intent/sigma_bridge 도 넣는다(task_success_geom 이 intent_sigma_bridge 를 가져온다).

실행(컨테이너, extract_per_trial 과 같은 PYTHONPATH):
  python3 paper/ijcas_r1/analysis/supp12/M/utility_metrics.py --runs results/runs_local/supp3/supp3_u ... --out <csv>
"""
import argparse
import csv
import math
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(REPO / 'paper' / 'figures' / 'scripts'))
import extract_per_trial as ept  # noqa: E402
from eval_metrics.trial_meta import load_trial_metadata  # noqa: E402
from eval_runner.bag_reader import read_bag  # noqa: E402
from eval_runner.task_success_geom import (DEFAULT_ALTITUDE_M, DEFAULT_DELTA_M, DEFAULT_STANDOFF_M,  # noqa: E402
                                           expected_vantage_local)


def path_len(pts):
    return sum(math.dist(a, b) for a, b in zip(pts, pts[1:]))


def one(run_dir: Path, bb: str, td: Path, standoff: float):
    tid = td.name
    meta_p = td / 'trial_meta.yaml'
    if 'bag_status: complete' not in meta_p.read_text(errors='replace'):
        return None
    meta = load_trial_metadata(meta_p)
    mp = next(td.rglob('metadata.yaml'))
    inputs = read_bag(mp.parent, episode_duration_s=meta.wall_clock_s)
    pos = inputs.drone_position_msgs
    scen, base, fc, fv, ep = ept._coords(tid)
    row = {'run': run_dir.name, 'backbone': bb, 'trial_id': tid, 'scenario': scen, 'baseline': base,
           'fault_class': fc, 'fault_variant': fv, 'sensitivity': ept._sensitivity_of(tid), 'episode': ep}
    if not pos:
        row['note'] = '위치 표본 없음'
        return row
    v = expected_vantage_local(scen, standoff_m=standoff, altitude_m=DEFAULT_ALTITUDE_M)
    t0 = pos[0][0]
    k = next((i for i, (_, p) in enumerate(pos) if math.dist(p, v) <= DEFAULT_DELTA_M), None)
    pts = [p for _, p in pos]
    row.update(success=int(k is not None), t_reach='' if k is None else round(pos[k][0] - t0, 3),
               path_reach='' if k is None else round(path_len(pts[:k + 1]), 3), path_total=round(path_len(pts), 3))
    return row


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--runs', nargs='+', required=True)
    ap.add_argument('--out', required=True)
    a = ap.parse_args()
    rows = []
    for rd in a.runs:
        run_dir = Path(rd)
        sd = ept.manifest_vantage_standoff(run_dir)
        standoff = DEFAULT_STANDOFF_M if sd is None else sd
        for bbdir in sorted(p for p in run_dir.iterdir() if p.is_dir() and not p.name.startswith('_')):
            for td in sorted(p for p in bbdir.iterdir() if (p / 'trial_meta.yaml').is_file()):
                try:
                    r = one(run_dir, bbdir.name, td, standoff)
                except Exception as e:  # noqa: BLE001
                    r = {'run': run_dir.name, 'backbone': bbdir.name, 'trial_id': td.name, 'note': f'처리 실패: {e!r}'}
                if r:
                    rows.append(r)
    keys = []
    for r in rows:
        keys += [k for k in r if k not in keys]
    with open(a.out, 'w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=keys)
        w.writeheader()
        w.writerows(rows)
    print(f'시행 {len(rows)} · 성공 {sum(int(r.get("success") or 0) for r in rows)} → {a.out}')


if __name__ == '__main__':
    main()
