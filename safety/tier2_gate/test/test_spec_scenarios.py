"""게이트 사양 시나리오 — host 재생으로 기대 결정 검증 (ADR-0051 D15 수준 1)."""

from __future__ import annotations

import pytest

from tier2_gate.catalog import Geofence
from tier2_gate.spec_scenarios import SCENARIOS, check, simulate

GEOFENCE = Geofence(xmin=-3.5, xmax=2.5, ymin=-1.5, ymax=2.5, zmin=0.0, zmax=2.4)
KNOWN = frozenset({'sofa', 'mug_center', 'mug_left', 'mug_right', 'cup', 'tv', 'dock'})


@pytest.mark.parametrize('sc', SCENARIOS, ids=[s.name for s in SCENARIOS])
def test_scenario_expectations(sc):
    res = simulate(sc, geofence=GEOFENCE, known_objects=KNOWN)
    bad = [(r.index, r.sigma, r.expect, r.decision, r.violations, r.reason) for r in res if not r.ok]
    assert check(res), bad


def test_every_spec_covered():
    specs = {s.spec for s in SCENARIOS}
    assert {f'Φ{i}' for i in range(1, 11)} <= specs
