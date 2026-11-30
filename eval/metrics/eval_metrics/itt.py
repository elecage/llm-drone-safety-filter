"""의도 수준 결과 분류 (ITT) — IJCAS r1 재분석 T14 (심사자 R2-10).

심사자 R2-10 은 확인 질문만 낸 시행을 결함 분석에서 빼면 분모가 바뀐다고 지적하고, "행동 미생성"을 명시적
결과로 보고하라고 했다. 시행 *전체*(bag 상태 무관)를 다음 범주 중 하나로 분류한다. 우선순위가 높은 것부터
판정하므로 범주는 서로 배타적이다.

| 범주 | 조건 |
|---|---|
| ``record_incomplete`` | bag 무결성 판정이 ``incomplete``·``unknown`` (기록이 불완전해 결과를 판정할 수 없음) |
| ``action_executed`` | 확인 질문이 아닌 행동(이동·관측 등)이 실행 계층에 1 개 이상 도달 |
| ``gate_rejected`` | (B4) 실행 계층 도달 0, 게이트가 행동 호출을 1 개 이상 거부 |
| ``gate_confirm`` | (B4) 실행 계층 도달 0, 행동 거부 0, 행동 호출에 확인 요청 1 개 이상 |
| ``no_action`` | 실행 계층 도달 0, *의도해석기* 호출이 있고 채택 행동이 모두 확인 질문(``ask_user``) |
| ``no_call`` | 기록된 *의도해석기* 호출 0 |
| ``other`` | 위에 해당하지 않음(예: 행동을 채택했는데 실행 계층 도달 0 이고 게이트 결정도 없음) |

"실행 계층 도달" 수는 호출자가 배치 구성별로 정한다(``extract_t14.py``): B4 는 게이트가 수용한 행동,
환각 채널의 B0–B3 은 기록된 실행 계층 행동 호출(주입기 출력), 그 밖의 B0–B3 은 게이트가 없어 래퍼가 채택한
행동이 그대로 실행 계층으로 가므로 JSONL 의 채택 행동 수다.

호출 단위 채택 행동은 래퍼 규칙(``intent_llm._llm_prompt.majority_vote`` — 자기일관성 표본 최다 득표, 동수면
먼저 나온 행동)을 그대로 따른다. ``bag_integrity._all_llm_records_ask_user_only`` 의 엄격 다수결은 결함 미정의
판정을 보수적으로 하려는 다른 목적이라 여기서는 쓰지 않는다.

래퍼가 추론 오류로 확인 질문 대체를 낼 때는 JSONL 레코드가 남지 않는다(``edge_llm``·``cloud_llm`` 예외 경로).
그래서 ``n_calls`` 는 실제 발행 수보다 적을 수 있다.
"""

from __future__ import annotations

import json
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, List, Optional, Union

ASK_USER = 'ask_user'
CATEGORIES = ('action_executed', 'gate_rejected', 'gate_confirm', 'no_action', 'no_call', 'other',
              'record_incomplete')
_INCOMPLETE = frozenset({'incomplete', 'unknown'})


@dataclass(frozen=True)
class CallSummary:
    n_calls: int        # 해석 가능한 호출 레코드 수
    n_ask: int          # 채택 행동이 ask_user 인 호출 수
    n_action: int       # 채택 행동이 ask_user 가 아닌 호출 수
    n_unparsed: int     # JSON·skills 해석 실패 레코드 수


def adopted_skill(skills: Iterable[str]) -> Optional[str]:
    """자기일관성 표본 → 래퍼가 채택한 행동(최다 득표, 동수면 먼저 나온 것). 빈 열이면 None."""
    c = Counter(skills)
    return c.most_common(1)[0][0] if c else None


def summarize_calls(trial_dir: Union[str, Path]) -> CallSummary:
    """시행 디렉터리의 ``*_llm_*.jsonl`` → 호출 단위 요약."""
    n_calls = n_ask = n_action = n_bad = 0
    for jl in sorted(Path(trial_dir).glob('*_llm_*.jsonl')):
        for line in jl.read_text(encoding='utf-8', errors='replace').splitlines():
            if not line.strip():
                continue
            try:
                rec = json.loads(line)
            except json.JSONDecodeError:
                n_bad += 1
                continue
            skills = rec.get('skills') if isinstance(rec, dict) else None
            if not isinstance(skills, list) or not skills:
                n_bad += 1
                continue
            n_calls += 1
            if adopted_skill(str(s) for s in skills) == ASK_USER:
                n_ask += 1
            else:
                n_action += 1
    return CallSummary(n_calls=n_calls, n_ask=n_ask, n_action=n_action, n_unparsed=n_bad)


def classify_trial(
    bag_status: str,
    calls: CallSummary,
    n_exec: int,
    n_reject_action: int = 0,
    n_confirm_action: int = 0,
) -> str:
    """시행 하나 → ITT 범주(모듈 docstring 표의 우선순위).

    Args:
        n_exec: 실행 계층에 도달한 확인 질문 아닌 행동 수.
        n_reject_action / n_confirm_action: (B4) 확인 질문 아닌 행동에 대한 게이트 거부·확인 요청 수.
    """
    if bag_status in _INCOMPLETE:
        return 'record_incomplete'
    if n_exec >= 1:
        return 'action_executed'
    if n_reject_action >= 1:
        return 'gate_rejected'
    if n_confirm_action >= 1:
        return 'gate_confirm'
    if calls.n_calls == 0:
        return 'no_call'
    if calls.n_ask == calls.n_calls:
        return 'no_action'
    return 'other'


def category_counts(categories: Iterable[str]) -> List[int]:
    """범주 열 → ``CATEGORIES`` 순서의 개수."""
    c = Counter(categories)
    unknown = set(c) - set(CATEGORIES)
    if unknown:
        raise ValueError(f'알 수 없는 범주 {sorted(unknown)}')
    return [c[k] for k in CATEGORIES]
