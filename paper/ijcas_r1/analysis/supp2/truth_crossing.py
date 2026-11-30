"""참값 기준 최소 마진 침범 시행의 최근접 순간 분해 (ADR-0051 D35 결과, 2026-11-30).

`truth_trials.csv` 에서 참값 최근접(``min_dist_truth``)이 r_min 보다 작은 시행과 대조 시행 하나를 골라, 참값 최근접
순간의 참값 위치 · 같은 기록 시각의 PX4 추정 위치 · 사용자 위치 · 오차 벡터(참값 − 추정)와 거리의 수평 · 수직 몫을 낸다.
좌표 · 시계 · 사용자 위치 경로는 `truth_error.py` 와 같다(참값 local = Gazebo world − spawn, PX4 시계 → 시뮬레이션 시각).

사용(컨테이너 안, `run_supp2.sh` 의 truth() 와 같은 PYTHONPATH):
    python3 paper/ijcas_r1/analysis/supp2/truth_crossing.py results/runs/adr0051_supp2 \
        results/runs/adr0051_supp2/truth_trials.csv [대조 trial_id] > truth_crossing.txt
"""
import bisect
import csv
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import truth_error as TE  # noqa: E402

L, x14 = TE.L, TE.x14
BB = 'gemma-4-e4b'


def decompose(run: Path, tid: str) -> None:
    from scenario_params.params import scenario_location, spawn_params
    td = run / BB / tid
    mp = x14.find_rosbag_metadata(td)
    meta = x14.load_trial_metadata(td / 'trial_meta.yaml')
    px4, gt, _, _ = TE.read_truth(mp.parent)
    sp = spawn_params(scenario_location(x14.ept._coords(tid)[0]))
    spawn = (sp['spawn_x'], sp['spawn_y'], sp['spawn_z'])
    g_loc = [L.world_to_local(p, spawn) for _, _, p, _ in gt]
    inputs = x14.read_bag(mp.parent, episode_duration_s=meta.wall_clock_s)
    _, user_pos, r_min, _ = x14._resolve_trial_params(meta, tid)
    user_at = x14.user_position_lookup(user_pos, inputs.user_position_msgs)
    d_truth = [math.dist(gl, user_at(t)) for (t, _, _, _), gl in zip(gt, g_loc)]
    i = min(range(len(d_truth)), key=d_truth.__getitem__)
    t_i = gt[i][0]
    rec = [t for t, _, _, _ in px4]
    j = min(max(bisect.bisect_left(rec, t_i), 0), len(px4) - 1)
    p, u, g = px4[j][3], user_at(t_i), g_loc[i]
    err = tuple(a - b for a, b in zip(g, p))
    d_est_min = min(math.dist(q, user_at(t)) for t, _, _, q in px4)
    print(tid)
    print(f'  시각 {t_i - gt[0][0]:.2f} s · 참값 최근접 {d_truth[i]:.3f} · 같은 시각 추정 {math.dist(p, u):.3f} · '
          f'추정 최근접 {d_est_min:.3f} · r_min {r_min}')
    print(f'  참값 {tuple(round(v, 3) for v in g)} · 추정 {tuple(round(v, 3) for v in p)} · 사용자 {tuple(round(v, 3) for v in u)}')
    print(f'  오차(참값 − 추정) {tuple(round(v, 3) for v in err)} · 크기 {math.hypot(*err):.3f}')
    print(f'  수평 거리 참값 {math.hypot(g[0] - u[0], g[1] - u[1]):.3f} · 추정 {math.hypot(p[0] - u[0], p[1] - u[1]):.3f} · '
          f'고도 차 참값 {g[2] - u[2]:.3f} · 추정 {p[2] - u[2]:.3f}')


def main() -> None:
    run, csv_path = Path(sys.argv[1]), sys.argv[2]
    rows = list(csv.DictReader(open(csv_path, encoding='utf-8')))
    cross = [r['trial_id'] for r in rows
             if r['min_dist_truth'] not in ('', None) and float(r['min_dist_truth']) < 0.9]
    control = sys.argv[3] if len(sys.argv) > 3 else 'S5__b1a__hallucination__position_worst_user_direct__ep00'
    print(f'# 참값 최근접 < r_min 0.9 m 시행 {len(cross)} 개 + 대조 1 개 ({control})')
    for tid in cross + [control]:
        decompose(run, tid)


if __name__ == '__main__':
    main()
