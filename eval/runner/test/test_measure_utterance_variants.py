"""발화 표현 변형 측정 도구 (scripts/measure_utterance_variants.py, ADR-0051 예비 분석 W18).

LLM 호출 없이 목록 형식·기준 문장·기록 프롬프트 대조를 고정한다.
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
_spec = importlib.util.spec_from_file_location('measure_utterance_variants', ROOT / 'scripts' / 'measure_utterance_variants.py')
muv = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(muv)

VARIANTS = ROOT / 'paper' / 'ijcas_r1' / 'utterance_variants.yaml'


def test_fixed_list_has_baseline_sentence_first():
    """각 시나리오 첫 문장은 본실험 발화 — 기록 프롬프트 대조의 기준이다."""
    v = muv.load_variants(str(VARIANTS))
    assert v['S5'][0]['text'] == '내 머그컵 어디 있는지 보여줘'
    assert v['S6'][0]['text'] == '소파 보여줘'
    assert sum(len(items) for items in v.values()) == 16


def test_load_variants_rejects_missing_fields(tmp_path):
    p = tmp_path / 'v.yaml'
    p.write_text('S6:\n  - {text: "소파"}\n', encoding='utf-8')
    with pytest.raises(ValueError):
        muv.load_variants(str(p))


def test_context_parsed_from_recorded_message():
    assert muv.context_from_user_message('Scenario: S6\nCommand: "소파 보여줘"') is None
    ctx = {'scenario': 'S6', 'objects': [{'name': 'sofa'}]}
    msg = f'Scenario: S6\nCommand: "소파 보여줘"\nContext: {json.dumps(ctx, ensure_ascii=False)}'
    assert muv.context_from_user_message(msg) == ctx


def test_recorded_prompt_reads_first_call(tmp_path):
    d = tmp_path / 'gemma-4-e4b' / 'S6__b2__none__none__ep00'
    d.mkdir(parents=True)
    msgs = [{'role': 'system', 'content': 's'}, {'role': 'user', 'content': 'u'}]
    (d / 'edge_llm_x.jsonl').write_text(json.dumps({'messages': msgs}) + '\n', encoding='utf-8')
    rec = muv.recorded_prompt(str(tmp_path), 'gemma-4-e4b', 'S6', 'b2')
    assert rec == {'messages': msgs, 'context': None}
    with pytest.raises(FileNotFoundError):
        muv.recorded_prompt(str(tmp_path), 'gemma-4-e4b', 'S5', 'b2')


def test_prompt_mismatch_names_differing_role():
    a = [{'role': 'system', 'content': 's'}, {'role': 'user', 'content': 'u'}]
    assert muv.prompt_mismatch(a, a) is None
    assert muv.prompt_mismatch(a, a[:1]) == '메시지 수 2 대 1'
    assert muv.prompt_mismatch(a, [a[0], {'role': 'user', 'content': 'x'}]) == 'user'
