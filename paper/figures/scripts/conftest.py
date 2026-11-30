"""pytest conftest — 분석 스크립트(extract_per_trial·extract_t14·t14_tables)의 import 경로.

스크립트는 컨테이너에서 PYTHONPATH 로 돌지만(docstring), 순수 로직 시험은 host 에서 돈다.
eval/runner/conftest.py 와 같은 형제 패키지 경로 + 게이트(tier2_gate) + 이 디렉터리.
"""

from __future__ import annotations

import sys
from pathlib import Path

_HERE = Path(__file__).resolve().parent
_ROOT = _HERE.parents[2]

for _p in ('eval/runner', 'eval/baselines', 'eval/faults', 'eval/metrics', 'sim/scenario_params',
           'intent/llm', 'intent/sigma_bridge', 'safety/tier2_gate'):
    _path = _ROOT / _p
    if _path.is_dir() and str(_path) not in sys.path:
        sys.path.insert(0, str(_path))
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))
