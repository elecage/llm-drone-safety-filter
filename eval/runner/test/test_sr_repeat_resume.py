"""S6 정상 명령 SR 반복 10 → 30 (ADR-0051 G1, R2-5) — 재개 전제 고정.

`run_full_experiment.sh SR_EPISODES=30` 은 같은 run 에 `--n-episodes 30` 으로 다시 계획하고, 재개가 이미 끝난
ep00–09 를 건너뛰게 한다. 그러려면 30 회 계획의 ep00–09 가 10 회 계획과 trial_id·seed 가 같아야 한다.
"""

from __future__ import annotations

from pathlib import Path

from eval_runner.runner import _ALL_BASELINES, RunConfig, select_trials


def _plan(n):
    cfg = RunConfig(scenarios=['S6'], baselines=list(_ALL_BASELINES), faults=['none_baseline'], n_episodes=n,
                    output_root=Path('x'))
    return {t.trial_id: t.seed for t in select_trials(cfg)}


def test_first_ten_episodes_identical():
    p10, p30 = _plan(10), _plan(30)
    assert len(p10) == 6 * 10 and len(p30) == 6 * 30      # 6 baseline (B0·B1a·B1b·B2·B3·B4)
    assert all(p30[k] == v for k, v in p10.items())       # ep00–09 동일 → 재개가 건너뜀
    extra = set(p30) - set(p10)
    assert len(extra) == 6 * 20 and all(any(f'__ep{e:02d}' in k for e in range(10, 30)) for k in extra)
