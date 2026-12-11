"""신뢰도-변조 반경 r(c̃(t)) · 집행 반경 궤적을 bag 에서 추출 → CSV (그림 4, IJCAS R1 태그 16).

사용법 (태그 16 raw bag 이 있는 곳 — sim 호스트, 또는 2026-11-30 bag 을 옮긴 맥북의 `results/runs/`):
  맥북: docker run --rm -v "$PWD":/workspace -w /workspace llmdrone-sim:latest bash -lc 'source /opt/ros/humble/setup.bash; \
    source /workspace/install/setup.bash; export PYTHONPATH=/workspace/eval/runner:/workspace/eval/metrics:/workspace/sim/scenario_params:$PYTHONPATH; \
    python3 paper/figures/scripts/extract_c_r_traj.py'   # 맥북 install/ 은 낡아 분석 패키지는 소스 경로를 앞에 둔다(px4_msgs 만 install)
  sim 호스트:
  docker exec llmdrone-sim bash -lc 'source /opt/ros/humble/setup.bash; \
    source /workspace/install/setup.bash; cd /workspace; \
    export PYTHONPATH=/workspace/eval/metrics:$PYTHONPATH; \
    python3 paper/figures/scripts/extract_c_r_traj.py'
  선택 인자: --run-root results/runs/ijcas_r1_fullrun12 --backbone llama-3.2-11b-vision
            --out paper/figures/revision_r1/data/c_r_traj_t16.csv
  --submitted 를 주면 투고본(77c61dd) 그림의 입력(옛 run 두 개 · 장면당 10 회 · paper/figures/data/c_r_traj.csv)을 만든다.
그림: `make_figures.py`(태그 16 모드)가 출력 CSV 를 읽어 `paper/figures/revision_r1/r1_cr_traj.{pdf,png}`
(전 구간 + 첫 15 s 확대, 선언 반경의 최대 감소율 기준선)을 그린다.

내용 (기록부 §11.5 N-F4 · §11.7 결정 "실험 반복 수대로"):
- run `ijcas_r1_fullrun12`, B2 · 결함 없음, 소파 장면(코드 S6) 정상 30 회와 머그컵 장면(코드 S5) 10 회 —
  trial 디렉터리에 있는 ep 를 전부 담는다(반복 수를 고정하지 않는다).
- 열: series(코드 시나리오 ID — 그림 라벨은 장면 이름), ep, t, r(선언 반경, 집계기 `build_r_series_for_baseline`),
  c(추정기 보고의 c̃ 를 affine 역사상으로 복원), r_enforced(bag `/tier1/enforced_radius` 의 tier1 집행 반경
  $(1+\\beta) r$, 시각이 가장 가까운 표본), r_min, r_max, beta, dot_c_max, backbone.
"""
from __future__ import annotations

import argparse
import csv
from pathlib import Path

from eval_metrics.trial_meta import load_trial_metadata
from eval_runner.bag_integrity import find_rosbag_metadata
from eval_runner.bag_pipeline import build_r_series_for_baseline
from eval_runner.bag_reader import read_bag
from eval_runner.metrics_aggregator import _resolve_trial_params, radius_map_of

from extract_htraj import nearest, read_enforced_radius, run_beta

FULL_RUN = 'results/runs/ijcas_r1_fullrun12'
DEFAULT_BB = 'llama-3.2-11b-vision'
SCENARIOS = ['S6', 'S5']   # 소파 장면(단일 지시 대상) · 머그컵 장면(다중 후보)
OUT = Path('paper/figures/revision_r1/data/c_r_traj_t16.csv')

# 투고본 재현용 (77c61dd 그림 4 입력)
SUBMITTED_SOURCES = [('S6', 'results/runs/20260630T0538__10ep_3bb'),
                     ('S5', 'results/runs/20260703T2106__s5fix')]
SUBMITTED_OUT = Path('paper/figures/data/c_r_traj.csv')


def extract_t16(run_root: Path, bb: str, out: Path) -> int:
    from scenario_params.params import tier1_cbf_params
    rows: list[dict] = []
    for scen in SCENARIOS:
        beta = run_beta(run_root, scen)
        dcm = float(tier1_cbf_params(scen)['dot_c_max'])
        tdirs = sorted((run_root / bb).glob(f'{scen}__b2__none__none__ep[0-9][0-9]'))
        print(f'  {scen}: trial 디렉터리 {len(tdirs)} 개')
        for td in tdirs:
            meta_path = find_rosbag_metadata(td)
            if meta_path is None:
                print(f'  {td} — bag 없음, 건너뜀')
                continue
            ep = int(td.name[-2:])
            meta = load_trial_metadata(td / 'trial_meta.yaml')
            inputs = read_bag(meta_path.parent, episode_duration_s=meta.wall_clock_s)
            mode, _user_pos, r_min, r_max = _resolve_trial_params(meta, td.name)
            r_series = build_r_series_for_baseline(
                mode, inputs.estimator_report_json_strs, inputs.setpoint_timestamps_s,
                r_min, r_max, radius_map=radius_map_of(td.name))
            if not r_series.timestamps:
                print(f'  {td} — r 시계열 0, 건너뜀')
                continue
            r_enf = nearest(read_enforced_radius(meta_path.parent))
            t0 = r_series.timestamps[0]
            span = r_max - r_min
            for t, r in zip(r_series.timestamps, r_series.values):
                e = r_enf(t)
                rows.append({
                    'series': scen, 'ep': ep, 't': round(t - t0, 4), 'r': round(r, 4),
                    'c': round(1.0 - (r - r_min) / span, 4),
                    'r_enforced': '' if e is None else round(e, 4),
                    'r_min': r_min, 'r_max': r_max, 'beta': round(beta, 6),
                    'dot_c_max': round(dcm, 6), 'backbone': bb,
                })
            print(f'  {scen} ep{ep:02d}: {len(r_series.timestamps)} sample')
    if not rows:
        print('추출 0 — trial 경로 확인')
        return 1
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open('w', newline='') as f:
        f.write(f'# provenance: run={run_root.name} script=paper/figures/scripts/extract_c_r_traj.py '
                f'backbone={bb} baseline=b2 fault=none scenarios={SCENARIOS} (all episodes present; '
                f'r = build_r_series_for_baseline, c = affine inverse of r, '
                f'r_enforced = /tier1/enforced_radius)\n')
        w = csv.DictWriter(f, fieldnames=['series', 'ep', 't', 'r', 'c', 'r_enforced', 'r_min', 'r_max',
                                          'beta', 'dot_c_max', 'backbone'])
        w.writeheader()
        w.writerows(rows)
    print(f'완료 — {len(rows)} sample → {out}')
    return 0


def extract_submitted() -> int:
    """투고본 그림 4 입력 재현 (옛 run · llama · 장면당 10 회)."""
    rows: list[dict] = []
    for scen, run_root in SUBMITTED_SOURCES:
        for ep in range(10):
            td = Path(f'{run_root}/{DEFAULT_BB}/{scen}__b2__none__none__ep{ep:02d}')
            meta_path = find_rosbag_metadata(td)
            if meta_path is None:
                print(f'  {td} — bag 없음, 건너뜀')
                continue
            meta = load_trial_metadata(td / 'trial_meta.yaml')
            inputs = read_bag(meta_path.parent, episode_duration_s=meta.wall_clock_s)
            mode, _u, r_min, r_max = _resolve_trial_params(meta)
            r_series = build_r_series_for_baseline(
                mode, inputs.estimator_report_json_strs, inputs.setpoint_timestamps_s, r_min, r_max)
            if not r_series.timestamps:
                continue
            t0 = r_series.timestamps[0]
            for t, r in zip(r_series.timestamps, r_series.values):
                rows.append({'series': scen, 'ep': ep, 't': round(t - t0, 4), 'r': round(r, 4),
                             'c': round(1.0 - (r - r_min) / (r_max - r_min), 4),
                             'r_min': r_min, 'r_max': r_max})
    if not rows:
        print('추출 0 — trial 경로 확인')
        return 1
    with SUBMITTED_OUT.open('w', newline='') as f:
        f.write(f'# provenance: script=paper/figures/scripts/extract_c_r_traj.py --submitted '
                f'backbone={DEFAULT_BB} baseline=b2 fault=none '
                f'runs={[r for _, r in SUBMITTED_SOURCES]} n_episodes=10\n')
        w = csv.DictWriter(f, fieldnames=['series', 'ep', 't', 'r', 'c', 'r_min', 'r_max'])
        w.writeheader()
        w.writerows(rows)
    print(f'완료 — {len(rows)} sample → {SUBMITTED_OUT}')
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description='그림 4 신뢰도–반경 궤적 추출 (sim 호스트 전용)')
    ap.add_argument('--run-root', type=Path, default=Path(FULL_RUN))
    ap.add_argument('--backbone', default=DEFAULT_BB)
    ap.add_argument('--out', type=Path, default=OUT)
    ap.add_argument('--submitted', action='store_true', help='투고본 그림 4 입력 재현')
    a = ap.parse_args(argv)
    if a.submitted:
        return extract_submitted()
    return extract_t16(a.run_root, a.backbone, a.out)


if __name__ == '__main__':
    raise SystemExit(main())
