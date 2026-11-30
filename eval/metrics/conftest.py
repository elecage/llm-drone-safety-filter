"""pytest conftest — eval_metrics 단위 테스트 측 PYTHONPATH 보강.

eval_metrics 측 pure-Python library (ament_python 아님) — PYTHONPATH 측
eval/metrics/ 측 직접 lookup.
"""

from __future__ import annotations

import sys
from pathlib import Path

_THIS_DIR = Path(__file__).resolve().parent
if str(_THIS_DIR) not in sys.path:
    sys.path.insert(0, str(_THIS_DIR))
# ADR-0051 D14 — r(c) 사상 단일 소스(scenario_params.radius_maps). 컨테이너는 설치본을 쓴다.
_SP = _THIS_DIR.parents[1] / 'sim' / 'scenario_params'
if str(_SP) not in sys.path:
    sys.path.insert(0, str(_SP))
