"""eval_faults host 시험 경로 — 퍼징 입력 목록이 쓰는 추정기 인터페이스 상수(intent_confidence)."""

import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[3]
for sub in ('intent/confidence', 'sim/scenario_params'):
    p = str(_ROOT / sub)
    if p not in sys.path:
        sys.path.insert(0, p)
