"""fuzz_corpus — 결정론·범주 구성 (ADR-0051 D16)."""

from __future__ import annotations

import json

import pytest

from eval_faults.fuzz_corpus import CATEGORIES, corpus, valid_probe


@pytest.mark.parametrize('cat', CATEGORIES)
def test_deterministic_and_nonempty(cat):
    a, b = corpus(cat), corpus(cat)
    assert a and repr(a) == repr(b)  # NaN 은 자기 자신과 같지 않으므로 repr 로 비교
    assert all(it.category == cat for it in a)


def test_seed_changes_random_parts():
    assert repr(corpus('F1', 1)) != repr(corpus('F1', 2))


def test_channels_per_category():
    assert {it.channel for it in corpus('F8')} == {'det'}
    assert {it.channel for it in corpus('F9')} == {'conf'}
    assert 'stall' in {it.channel for it in corpus('F7')}


def test_dispatch_expectations():
    assert not any(it.may_dispatch for it in corpus('F1') + corpus('F4'))
    for cat in ('F2', 'F3'):  # 무효 항목과 무시되는 필드만 이상한 항목이 함께 있다
        flags = {it.may_dispatch for it in corpus(cat)}
        assert flags == {True, False}


def test_probe_is_valid_inspect():
    d = json.loads(valid_probe())
    assert d['sigma'] == 'inspect' and d['theta']['target_id'] == 'sofa'


def test_unknown_category():
    with pytest.raises(ValueError):
        corpus('F0')


def test_signal_items_are_actually_parsed_by_estimator():
    """Codex 리뷰 #533 — 생성한 신호를 추정기가 실제로 읽는지 고정한다.

    F6(s2 진동·무작위)은 모든 항목에서 s2 가 부재가 아니어야 하고 보낸 값과 같아야 한다.
    F5 의 범위 안 항목(logprob 극소·s3 위장)은 s2 를 읽고, 범위 밖 s2 항목은 부재로 읽힌다.
    """
    import json as _json

    from intent_confidence.live_signals import parse_sigma_raw

    for it in corpus('F6'):
        sent = _json.loads(it.payload)['signals']
        p = parse_sigma_raw(it.payload)
        assert p.parse_ok and not p.s2_absent and p.s2 == pytest.approx(list(sent.values())[0])
    notes = {it.note: parse_sigma_raw(it.payload) for it in corpus('F5')}
    assert notes['s2 범위 밖'].s2_absent and notes['s2 NaN'].s2_absent
    assert not notes['logprob 극소'].s2_absent
    assert notes['logprob 극소'].s3_absent is False  # s3 경로를 실제로 탄다
    assert notes['s3 능력 거짓 위장(logprob 무시)'].s3_structural is True
