"""발화 표현 변형 → 행동 호출 분포 측정, 비행 없음 (ADR-0051 예비 분석 W18).

배경: 본실험은 시나리오마다 발화가 한 문장으로 고정되어 있다. 안전 계층은 행동 호출과 신뢰도만 받으므로,
표현을 바꿨을 때 *의도해석기* 가 어떤 행동 호출을 내는지 보면 비행 없이 어떤 경로를 타는지 알 수 있다.

호출 경로는 실험과 같다: 태그 checkout 의 `EdgeLLMWrapper.process`(자기일관성 3 회 호출 포함). 프롬프트 구성기
문맥은 bag 옆 JSONL 에 기록된 실제 프롬프트에서 읽는다. 기준 문장의 프롬프트가 기록과 다르면 호출 전에 중단한다.

Mac mini 에서 다른 실행이 없을 때 돌린다 — LLM 서버를 함께 쓰므로 수집 중에는 돌리지 않는다.
실행 (컨테이너. 태그 checkout 을 건드리지 않도록 도구는 표준 입력으로, 목록은 파일 복사로 넘긴다):
  scp paper/ijcas_r1/utterance_variants.yaml sim-host:/tmp/utterance_variants.yaml
  ssh sim-host 'export PATH=/usr/local/bin:/opt/homebrew/bin:$PATH; docker cp /tmp/utterance_variants.yaml \
    llmdrone-sim:/tmp/utterance_variants.yaml; docker exec -i -e OLLAMA_BASE_URL=http://host.docker.internal:11435 \
    llmdrone-sim /usr/local/bin/entrypoint.sh bash -c "source /workspace/install/setup.bash && cd /workspace && \
    python3 - --variants /tmp/utterance_variants.yaml --run-dir results/runs/ijcas_r1_fullrun6 \
    --out results/runs/adr0051_utterance_variants/variants.csv"' < scripts/measure_utterance_variants.py
`--check-only` 는 프롬프트 대조만 하고 호출하지 않는다.
"""
from __future__ import annotations

import argparse
import csv
import glob
import json
import os
import sys
from typing import Dict, List, Mapping, Optional, Sequence

import yaml

BACKBONES = ('gemma-4-e4b', 'llama-3.2-11b-vision')
MODES = ('direct', 'composer')  # B2 = 문맥 없음, B3·B4 = 프롬프트 구성기 문맥
CONTEXT_PREFIX = 'Context: '
ERROR_QUESTION = 'I encountered an error'  # edge_llm._error_fallback — 연결 오류 fallback 을 응답과 구분
COLUMNS = ['backbone', 'scenario', 'mode', 'category', 'utterance', 'rep', 'skill', 'args', 'rho', 'error']


def load_variants(path: str) -> Dict[str, List[dict]]:
    """목록 YAML → {시나리오: [{category, text}, ...]}. 시나리오마다 첫 문장이 기준 문장이다."""
    with open(path, encoding='utf-8') as f:
        raw = yaml.safe_load(f)
    if not isinstance(raw, dict) or not raw:
        raise ValueError(f'발화 목록이 비어 있음: {path}')
    for scenario, items in raw.items():
        if not items or any(not i.get('text') or not i.get('category') for i in items):
            raise ValueError(f'{scenario}: 각 항목에 category·text 가 필요하다')
    return raw


def context_from_user_message(content: str) -> Optional[dict]:
    """기록된 user 메시지 → 문맥 dict. 문맥 줄이 없으면 None(B2)."""
    for line in content.split('\n'):
        if line.startswith(CONTEXT_PREFIX):
            return json.loads(line[len(CONTEXT_PREFIX):])
    return None


def recorded_prompt(run_dir: str, backbone: str, scenario: str, baseline: str) -> dict:
    """결함 없는 시행의 JSONL 첫 호출 → 기록된 messages·문맥."""
    pattern = os.path.join(run_dir, backbone, f'{scenario}__{baseline}__none__none__ep00', '*.jsonl')
    paths = sorted(glob.glob(pattern))
    if not paths:
        raise FileNotFoundError(f'기록 없음: {pattern}')
    with open(paths[0], encoding='utf-8') as f:
        messages = json.loads(f.readline())['messages']
    return {'messages': messages, 'context': context_from_user_message(messages[-1]['content'])}


def prompt_mismatch(built: Sequence[Mapping], recorded: Sequence[Mapping]) -> Optional[str]:
    """구성한 프롬프트와 기록 대조 — 다르면 어긋난 역할, 같으면 None."""
    if len(built) != len(recorded):
        return f'메시지 수 {len(built)} 대 {len(recorded)}'
    for b, r in zip(built, recorded):
        if b['role'] != r['role'] or b['content'] != r['content']:
            return str(r['role'])
    return None


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description='발화 표현 변형 → 행동 호출 분포 (비행 없음)')
    ap.add_argument('--variants', required=True)
    ap.add_argument('--run-dir', required=True, help='기록된 프롬프트를 읽을 통합 스택 run')
    ap.add_argument('--out', required=True)
    ap.add_argument('--reps', type=int, default=5)
    ap.add_argument('--check-only', action='store_true', help='프롬프트 대조만, LLM 호출 없음')
    args = ap.parse_args(argv)

    from intent_llm._llm_prompt import build_messages
    from intent_llm.edge_llm import EdgeLLMWrapper
    from intent_llm.interface import IntentInput

    variants = load_variants(args.variants)
    contexts = {}
    for backbone in BACKBONES:
        for scenario, items in variants.items():
            for mode, baseline in zip(MODES, ('b2', 'b3')):
                rec = recorded_prompt(args.run_dir, backbone, scenario, baseline)
                bad = prompt_mismatch(build_messages(items[0]['text'], scenario, rec['context']), rec['messages'])
                if bad:
                    print(f'ERROR: {backbone} {scenario} {mode} 프롬프트가 기록과 다름 ({bad})', file=sys.stderr)
                    return 2
                contexts[(backbone, scenario, mode)] = rec['context']
    print(f'프롬프트 대조 통과 {len(contexts)} 조합')
    if args.check_only:
        return 0

    out_dir = os.path.dirname(args.out)
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)
    with open(args.out, 'w', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS)
        w.writeheader()
        for backbone in BACKBONES:
            llm = EdgeLLMWrapper(backbone)
            for scenario, items in variants.items():
                for mode in MODES:
                    ctx = contexts[(backbone, scenario, mode)]
                    for item in items:
                        for rep in range(args.reps):
                            result = llm.process(IntentInput(item['text'], scenario, ctx))
                            action = result.typed_action
                            error = str(action.args.get('question', '')).startswith(ERROR_QUESTION)
                            w.writerow({
                                'backbone': backbone, 'scenario': scenario, 'mode': mode,
                                'category': item['category'], 'utterance': item['text'], 'rep': rep,
                                'skill': action.skill.value, 'args': json.dumps(dict(action.args), ensure_ascii=False),
                                'rho': result.signals.get('s2_self_consistency'), 'error': error,
                            })
                            f.flush()
            print(f'{backbone} 완료', flush=True)
    print(f'결과 → {args.out}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
