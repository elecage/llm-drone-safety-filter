"""사용자 거리 d(t) 궤적을 bag 에서 추출 → CSV (그림 3, IJCAS R1 태그 16).

사용법 (태그 16 raw bag 이 있는 곳 — sim 호스트, 또는 2026-11-30 bag 을 옮긴 맥북의 `results/runs/`):
  맥북: docker run --rm -v "$PWD":/workspace -w /workspace llmdrone-sim:latest bash -lc 'source /opt/ros/humble/setup.bash; \
    source /workspace/install/setup.bash; export PYTHONPATH=/workspace/eval/runner:/workspace/eval/metrics:/workspace/sim/scenario_params:$PYTHONPATH; \
    python3 paper/figures/scripts/extract_htraj.py'   # 맥북 install/ 은 낡아 분석 패키지는 소스 경로를 앞에 둔다(px4_msgs 만 install)
  sim 호스트:
  docker exec llmdrone-sim bash -lc 'source /opt/ros/humble/setup.bash; \
    source /workspace/install/setup.bash; cd /workspace; \
    export PYTHONPATH=/workspace/eval/metrics:$PYTHONPATH; \
    python3 paper/figures/scripts/extract_htraj.py'
  선택 인자: --run-root results/runs/ijcas_r1_fullrun12 --backbone llama-3.2-11b-vision --scenario S5
            --out paper/figures/revision_r1/data/htraj_t16.csv
  --submitted 를 주면 투고본(77c61dd) 그림의 입력(옛 run · B0/B2 · h 기준 · paper/figures/data/htraj.csv)을 그대로 만든다.
그림: `make_figures.py`(태그 16 모드)가 출력 CSV 를 읽어 `paper/figures/revision_r1/r1_dist_traj.{pdf,png}` 를 그린다.

내용 (기록부 §11.5 N-F3 · §11.7 결정 "B1a 를 넣는다"):
- run `ijcas_r1_fullrun12` 의 하한 검증 시행(사용자 직격 적대 목표 지점, `hallucination__position_worst_user_direct`),
  기준선 B0 · B1a · B2, 에피소드 전량(기본 10 회, trial 디렉터리에 있는 ep 전부)을 담는다([[graph-show-all-trials]]).
- y 값은 선언 반경 기준 여유 $h$ 가 아니라 *사용자 거리* $d(t) = \\lVert p(t) - p_\\text{user}(t) \\rVert$ 다(참 사용자 위치,
  교란 trial 이면 시각별 참 위치 — 집계기 `min_user_distance` 와 같은 조회). 그림은 $r_\\text{min}$ · $(1+\\beta) r_\\text{min}$ ·
  $r_\\text{max}$ · $(1+\\beta) r_\\text{max}$ 기준선을 같이 그린다($\\beta$ = 1/6, ADR-0051 D25).
- 열: baseline, ep, t, dist, r_declared(집계기 `build_r_series_for_baseline` 와 같은 선언 반경, B0 는 비교 기준 r_max),
  r_enforced(bag `/tier1/enforced_radius` 의 tier1 집행 반경, 시각이 가장 가까운 표본 — B0 는 발행 없음이라 빈칸),
  r_min, r_max, beta, backbone, scenario.
"""
from __future__ import annotations

import argparse
import bisect
import csv
import math
import re
from pathlib import Path

from eval_metrics.bag_signals import user_position_lookup
from eval_metrics.schemas import clamp_monotonic
from eval_metrics.trial_meta import load_trial_metadata
from eval_runner.bag_integrity import find_rosbag_metadata
from eval_runner.bag_pipeline import build_r_series_for_baseline
from eval_runner.bag_reader import read_bag
from eval_runner.metrics_aggregator import _resolve_trial_params, radius_map_of

FULL_RUN = 'results/runs/ijcas_r1_fullrun12'
DEFAULT_BB = 'llama-3.2-11b-vision'
DEFAULT_SCEN = 'S5'          # 코드 ID S5 = 모호한 머그컵 장면 (투고본 그림과 같은 장면)
FAULT = 'hallucination__position_worst_user_direct'
BASELINES = ['b0', 'b1a', 'b2']
OUT = Path('paper/figures/revision_r1/data/htraj_t16.csv')
ENFORCED_TOPIC = '/tier1/enforced_radius'

# 투고본 재현용 (77c61dd 그림 3 입력)
SUBMITTED_RUN = 'results/runs/20260630T0538__10ep_3bb'
SUBMITTED_OUT = Path('paper/figures/data/htraj.csv')
SUBMITTED_SERIES = [('B0 (no filter)', 'b0'), ('B2 (modulated)', 'b2')]

_RATIO_RE = re.compile(r'^\s*brake_buffer_ratio:\s*([0-9]*\.?[0-9]+(?:[eE][-+]?[0-9]+)?)')


def run_beta(run_root: Path, scenario: str) -> float:
    """β — 시나리오 단일 소스 값. run manifest 에 brake_buffer_ratio 가 있으면 같은지 확인한다."""
    from scenario_params.params import tier1_cbf_params
    beta = float(tier1_cbf_params(scenario)['brake_buffer_ratio'])
    for m in sorted(run_root.glob('manifest*')):
        for line in m.read_text(encoding='utf-8', errors='replace').splitlines():
            hit = _RATIO_RE.match(line)
            if hit and not math.isclose(float(hit.group(1)), beta, rel_tol=1e-6):
                raise ValueError(f'{m}: brake_buffer_ratio {hit.group(1)} ≠ scenario_params β {beta}')
    return beta


def read_enforced_radius(bag_dir: Path) -> list[tuple[float, float]]:
    """bag 의 `/tier1/enforced_radius` (Float32) → [(기록 시각 s, 반경 m)]. 토픽이 없으면 빈 list."""
    import rosbag2_py
    from rclpy.serialization import deserialize_message
    from rosidl_runtime_py.utilities import get_message
    reader = rosbag2_py.SequentialReader()
    reader.open(rosbag2_py.StorageOptions(uri=str(bag_dir), storage_id='sqlite3'),
                rosbag2_py.ConverterOptions(input_serialization_format='cdr',
                                            output_serialization_format='cdr'))
    types = {t.name: t.type for t in reader.get_all_topics_and_types()}
    if ENFORCED_TOPIC not in types:
        return []
    reader.set_filter(rosbag2_py.StorageFilter(topics=[ENFORCED_TOPIC]))
    out = []
    msg_t = get_message(types[ENFORCED_TOPIC])
    while reader.has_next():
        _topic, data, t_ns = reader.read_next()
        out.append((t_ns * 1e-9, float(deserialize_message(data, msg_t).data)))
    return out


def nearest(series: list[tuple[float, float]]):
    ts = [t for t, _ in series]

    def at(q: float):
        if not ts:
            return None
        i = bisect.bisect_left(ts, q)
        cands = [k for k in (i - 1, i) if 0 <= k < len(ts)]
        return series[min(cands, key=lambda k: abs(ts[k] - q))][1]
    return at


def extract_t16(run_root: Path, bb: str, scen: str, out: Path) -> int:
    beta = run_beta(run_root, scen)
    rows: list[dict] = []
    r_min_seen = r_max_seen = None
    for bl in BASELINES:
        tdirs = sorted((run_root / bb).glob(f'{scen}__{bl}__{FAULT}__ep[0-9][0-9]'))
        if not tdirs:
            print(f'  {run_root / bb}/{scen}__{bl}__{FAULT}__ep?? — trial 없음')
        for td in tdirs:
            meta_path = find_rosbag_metadata(td)
            if meta_path is None:
                print(f'  {td} — bag 없음, 건너뜀')
                continue
            ep = int(td.name[-2:])
            meta = load_trial_metadata(td / 'trial_meta.yaml')
            inputs = read_bag(meta_path.parent, episode_duration_s=meta.wall_clock_s)
            mode, user_pos, r_min, r_max = _resolve_trial_params(meta, td.name)
            r_min_seen, r_max_seen = r_min, r_max
            r_series = build_r_series_for_baseline(
                mode, inputs.estimator_report_json_strs, inputs.setpoint_timestamps_s,
                r_min, r_max, radius_map=radius_map_of(td.name))
            r_decl = nearest(list(zip(r_series.timestamps, r_series.values)))
            r_enf = nearest(read_enforced_radius(meta_path.parent))
            user_at = user_position_lookup(user_pos, inputs.user_position_msgs)
            ct = clamp_monotonic([t for t, _ in inputs.drone_position_msgs])
            t0 = ct[0]
            for t, (_, xyz) in zip(ct, inputs.drone_position_msgs):
                e = r_enf(t)
                rows.append({
                    'baseline': bl, 'ep': ep, 't': round(t - t0, 4),
                    'dist': round(math.dist(xyz, user_at(t)), 4),
                    'r_declared': round(r_decl(t), 4),
                    'r_enforced': '' if e is None else round(e, 4),
                    'r_min': r_min, 'r_max': r_max, 'beta': round(beta, 6),
                    'backbone': bb, 'scenario': scen,
                })
            print(f'  {bl} ep{ep:02d}: {len(ct)} sample')
    if not rows:
        print('추출 0 — trial 경로 확인')
        return 1
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open('w', newline='') as f:
        f.write(f'# provenance: run={run_root.name} script=paper/figures/scripts/extract_htraj.py '
                f'backbone={bb} scenario={scen} fault={FAULT} baselines={BASELINES} '
                f'(dist = true user distance; r_declared = build_r_series_for_baseline; '
                f'r_enforced = {ENFORCED_TOPIC})\n')
        w = csv.DictWriter(f, fieldnames=['baseline', 'ep', 't', 'dist', 'r_declared', 'r_enforced',
                                          'r_min', 'r_max', 'beta', 'backbone', 'scenario'])
        w.writeheader()
        w.writerows(rows)
    print(f'완료 — {len(rows)} sample (r_min={r_min_seen}, r_max={r_max_seen}, β={beta:.4f}) → {out}')
    return 0


def extract_submitted() -> int:
    """투고본 그림 3 입력 재현 (옛 run · llama · S5 · B0/B2 · h = d − r)."""
    from eval_metrics.bag_signals import positions_to_h_series
    rows: list[dict] = []
    for label, bl in SUBMITTED_SERIES:
        for ep in range(10):
            td = Path(f'{SUBMITTED_RUN}/{DEFAULT_BB}/S5__{bl}__{FAULT}__ep{ep:02d}')
            meta_path = find_rosbag_metadata(td)
            if meta_path is None:
                print(f'  {td} — bag 없음, 건너뜀')
                continue
            meta = load_trial_metadata(td / 'trial_meta.yaml')
            inputs = read_bag(meta_path.parent, episode_duration_s=meta.wall_clock_s)
            mode, user_pos, r_min, r_max = _resolve_trial_params(meta)
            r_series = build_r_series_for_baseline(
                mode, inputs.estimator_report_json_strs, inputs.setpoint_timestamps_s, r_min, r_max)
            h_series = positions_to_h_series(inputs.drone_position_msgs, user_pos, r_series)
            ux, uy, uz = user_pos
            t0 = h_series.timestamps[0]
            for (t, (x, y, z)), h in zip(inputs.drone_position_msgs, h_series.values):
                dist = math.sqrt((x - ux) ** 2 + (y - uy) ** 2 + (z - uz) ** 2)
                rows.append({'series': label, 'ep': ep, 't': round(t - t0, 4),
                             'dist': round(dist, 4), 'r': round(dist - h, 4),
                             'h': round(h, 4), 'r_min': r_min, 'r_max': r_max})
    if not rows:
        print('추출 0 — trial 경로 확인')
        return 1
    with SUBMITTED_OUT.open('w', newline='') as f:
        f.write(f'# provenance: run={Path(SUBMITTED_RUN).name} '
                f'script=paper/figures/scripts/extract_htraj.py --submitted '
                f'backbone={DEFAULT_BB} fault={FAULT} baselines=[b0, b2] n_episodes=10\n')
        w = csv.DictWriter(f, fieldnames=['series', 'ep', 't', 'dist', 'r', 'h', 'r_min', 'r_max'])
        w.writeheader()
        w.writerows(rows)
    print(f'완료 — {len(rows)} sample → {SUBMITTED_OUT}')
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description='그림 3 사용자 거리 궤적 추출 (sim 호스트 전용)')
    ap.add_argument('--run-root', type=Path, default=Path(FULL_RUN))
    ap.add_argument('--backbone', default=DEFAULT_BB)
    ap.add_argument('--scenario', default=DEFAULT_SCEN, help='코드 ID (S5 = 머그컵 장면, S6 = 소파 장면)')
    ap.add_argument('--out', type=Path, default=OUT)
    ap.add_argument('--submitted', action='store_true', help='투고본 그림 3 입력 재현')
    a = ap.parse_args(argv)
    if a.submitted:
        return extract_submitted()
    return extract_t16(a.run_root, a.backbone, a.scenario, a.out)


if __name__ == '__main__':
    raise SystemExit(main())
