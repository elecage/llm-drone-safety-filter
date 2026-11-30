"""c_oscillate 합성 프로파일 — 변화율 한계 진동이 실제로 양 끝에 닿는지 (ADR-0051 D16 수준 2 대체).

publisher_node 는 rclpy 를 모듈 첫머리에서 import 해 host CI 에서 못 부르므로, 같은 YAML 스키마
(constant 구간, finish_hover 는 마지막 값 유지)를 여기서 직접 재생하고 추정기의 실제 변화율 제한기
(`rate_limit_step`)를 통과시킨다.
"""

from __future__ import annotations

from pathlib import Path

import yaml

from intent_confidence.estimator import rate_limit_step
from scenario_params.params import tier1_cbf_params

PROFILE = Path(__file__).resolve().parents[1] / 'scenarios' / 'c_oscillate.yaml'
# 하한 검증 시나리오(S5·S6) dot_c_max — 비행과 같은 단일 소스(scenario_params 가용성 등호, ADR-0051 D25 의
# (1 + β) 반영). 값을 박아 두면 변화율이 바뀌어도 시험이 옛 궤적을 확인하며 통과한다(Codex #592).
DOT_C_MAX = tier1_cbf_params('S6')['dot_c_max']
assert DOT_C_MAX == tier1_cbf_params('S5')['dot_c_max']
EPISODE_S = 60.0   # runner DEFAULT_EPISODE_TIMEOUT_S


def _raw(t: float, segs, total: float) -> float:
    if t >= total:
        return float(segs[-1]['value'])
    acc = 0.0
    for s in segs:
        if t < acc + float(s['duration_s']):
            return float(s['value'])
        acc += float(s['duration_s'])
    return float(segs[-1]['value'])


def _replay(dt: float = 0.1):
    d = yaml.safe_load(PROFILE.read_text(encoding='utf-8'))
    segs = d['segments']
    assert all(s['type'] == 'constant' for s in segs)
    total = sum(float(s['duration_s']) for s in segs)
    c = 0.0
    out = []
    for k in range(int(EPISODE_S / dt) + 1):
        t = k * dt
        c = rate_limit_step(_raw(t, segs, total), c, dt, DOT_C_MAX)
        out.append((t, c))
    return d, total, out


def test_profile_covers_episode():
    d, total, _ = _replay()
    assert d['name'] == 'c_oscillate'
    assert total + float(d['finish_hover_s']) >= EPISODE_S


def test_rate_limited_trajectory_reaches_both_ends_every_half_period():
    """반주기 2.3 s 가 0→1 소요(1/dot_c_max ≈ 2.1 s)보다 길어 c̃ 가 매번 양 끝에 닿는다."""
    _, total, traj = _replay()
    d0 = yaml.safe_load(PROFILE.read_text(encoding='utf-8'))
    assert 1.0 / DOT_C_MAX < min(float(s['duration_s']) for s in d0['segments'][1:])
    d = yaml.safe_load(PROFILE.read_text(encoding='utf-8'))
    acc = 0.0
    n_checked = 0
    for s in d['segments']:
        end = acc + float(s['duration_s'])
        if acc >= 5.0:  # 진동 구간
            last = [c for t, c in traj if acc <= t < end][-1]
            target = float(s['value'])
            assert abs(last - target) < 1e-6, (acc, target, last)
            n_checked += 1
        acc = end
    assert n_checked == 23


def test_rate_limit_is_binding():
    """진동 구간의 대부분이 변화율 한계(|Δc̃| = dot_c_max·dt)로 움직인다 — 반경이 한계 속도로 변한다."""
    dt = 0.1
    _, _, traj = _replay(dt)
    steps = [abs(b[1] - a[1]) for a, b in zip(traj, traj[1:]) if 5.0 <= a[0] < 55.0]
    assert max(steps) <= DOT_C_MAX * dt + 1e-9
    at_limit = sum(1 for s in steps if abs(s - DOT_C_MAX * dt) < 1e-9)
    assert at_limit / len(steps) > 0.85
