"""§8 결과 md 표 생성 — per-trial CSV (+aggregate json) → T1–T4 (paper/figures/data/T*.md).

| 표 | 내용 | 입력 |
|---|---|---|
| T1 | 셀 요약 — 시나리오×기준선×track {V, V_floor, SR, bar_r} | per_trial.csv |
| T2 | SR 대조 — 3백본 × S5/S6 × {B1a,B1b,B2} (track A) | per_trial.csv |
| T3 | 게이트 결정 분해 — B4, 결함 채널별 {accept,confirm,reject} + reject 사유 | per_trial.csv |
| T4 | 백본 3경로 수렴 — S5×B4 confirm/reject/의도해석기 후퇴/실행 차단률 | per_trial.csv + aggregate json |

*두 run 합성* (세션 63): per_trial.csv 는 extract_per_trial.py 가 기존 run + s5fix run
을 합성한 정본(행 단위 run 열). 합성된 S5 track-B 셀(gemma·llama, b0–b2 = s5fix 결함
trial + 기존 run 사용자-직격 trial)은 어느 단일 run 의 aggregate json 에도 없으므로,
T1·T2 는 aggregate json 대신 per_trial.csv 에서 집계기와 *동일한 통계*(정규 근사 95%
CI, ddof=1 — `eval_runner.metrics_aggregator._mean_ci`)로 셀을 재계산한다. 비합성 셀은
해당 run 의 aggregate json 과 일치함을 확인(검증 스크립트)했다.

aggregate json 은 run 디렉터리(`results/runs/<id>/`)에서 읽는다 — bag 불요·git 미포함이라
T4 는 *run 디렉터리가 있는 호스트에서 1회* 실행 후 md 를 커밋. per_trial.csv 는
커밋되므로 T1–T3 은 어디서든 재생성 가능(단 T4 의 후퇴 카운트는 aggregate json 필요).

실행: .venv/bin/python3 paper/figures/scripts/make_tables.py
출력: paper/figures/data/T{1,2,3,4}.md (각 표 말미 provenance 주석)
"""
from __future__ import annotations

import csv
import json
import math
from collections import Counter, defaultdict
from pathlib import Path

BASE_RUN = Path('results/runs/20260630T0538__10ep_3bb')
S5FIX_RUN = Path('results/runs/20260703T2106__s5fix')
# ADR-0049 D5 — B4×적대 셀 정본 재런 (의미 인자 게이트 계약).
ADR0049_RUN = Path('results/runs/20260713T2101__adr0049_b4adv')
S5FIX_BACKBONES = ('gemma-4-e4b', 'llama-3.2-11b-vision')
TRACK_B_VARIANT = 'position_worst_user_direct'  # 하한 검증(사용자 직격) 식별자
BACKBONES = ['gpt-4o', 'gemma-4-e4b', 'llama-3.2-11b-vision']
DATA = Path('paper/figures/data')
CSV = DATA / 'per_trial.csv'

# 95% 신뢰구간 정규 근사 z-값 (eval_runner.metrics_aggregator._Z95 와 동일).
_Z95 = 1.959963984540054

_BL_DISPLAY = {'B0': 'B0', 'B1A': 'B1a', 'B1B': 'B1b', 'B2': 'B2', 'B3': 'B3', 'B4': 'B4'}


def _provenance(extra: str = '') -> str:
    return (f'\n> provenance: runs={BASE_RUN.name}+{S5FIX_RUN.name}+{ADR0049_RUN.name} '
            f'(합성 — 통합 스택 S5 gemma·llama = s5fix, B4×적대 = adr0049 재런, '
            f'그 외 = 기존 run) '
            f'script=paper/figures/scripts/make_tables.py {extra}\n')


def _mean_ci(values: list[float]) -> tuple[float | None, float | None]:
    """집계기 `_mean_ci` 복제 — 표본 평균 + 95% CI 반폭(정규 근사, ddof=1)."""
    n = len(values)
    if n == 0:
        return None, None
    mean = sum(values) / n
    if n < 2:
        return mean, None
    var = sum((v - mean) ** 2 for v in values) / (n - 1)
    return mean, _Z95 * math.sqrt(var) / math.sqrt(n)


def _applicable(col: str, baseline: str, track: str) -> bool:
    """집계기 `_metric_applicable` 복제 (CSV 열 이름 기준, ADR-0032)."""
    if col == 'SR':
        return track == 'A'
    if col == 'bar_r':
        return baseline != 'b0'
    if col == 'gate_R':
        return baseline == 'b4'
    return True


def _cell_fmt(rows: list[dict], col: str, baseline: str, track: str) -> str:
    """그룹 rows 의 CSV 열 col → 'mean ± ci (n=)' (집계기 md 표기와 동일)."""
    if not _applicable(col, baseline, track):
        return 'N/A'
    values = [float(r[col]) for r in rows if r.get(col) not in ('', None)]
    mean, ci = _mean_ci(values)
    if mean is None:
        return 'N/A'
    if ci is None:
        return f'{mean:.3f} (n={len(values)})'
    return f'{mean:.3f} ± {ci:.3f} (n={len(values)})'


def load_aggregates() -> tuple[dict[str, dict], dict[str, dict], dict[str, dict]]:
    """(기존 run, s5fix, adr0049 재런) aggregates — T4 후퇴 카운트용."""
    base = {bb: json.loads((BASE_RUN / f'aggregate_{bb}.json').read_text())
            for bb in BACKBONES}
    s5fix = {bb: json.loads((S5FIX_RUN / f'aggregate_{bb}.json').read_text())
             for bb in S5FIX_BACKBONES}
    adr49 = {bb: json.loads((ADR0049_RUN / f'aggregate_{bb}.json').read_text())
             for bb in BACKBONES}
    return base, s5fix, adr49


def load_csv() -> list[dict]:
    with CSV.open() as f:
        return list(csv.DictReader(l for l in f if not l.startswith('#')))


# ------------------------------------------------------------------ T1 — 셀 요약


T1_COLS = ['V', 'V_floor', 'SR', 'bar_r']


def make_t1(rows) -> str:
    lines = ['# T1 — 셀 요약 (시나리오 × 기준선 × track, pooled 제외)', '',
             '| backbone | scenario | baseline | track | V | V_floor | SR | bar_r |',
             '|---|---|---|---|---|---|---|---|']
    grp: dict[tuple, list[dict]] = defaultdict(list)
    for r in rows:
        grp[(r['backbone'], r['scenario'], r['baseline'], r['track'])].append(r)
    for bb in BACKBONES:
        for key in sorted(k for k in grp if k[0] == bb):
            _, scenario, baseline, track = key
            g = grp[key]
            vals = [_cell_fmt(g, col, baseline, track) for col in T1_COLS]
            bl_disp = _BL_DISPLAY.get(baseline.upper(), baseline.upper())
            lines.append(f'| {bb} | {scenario} | {bl_disp} | {track} | '
                         + ' | '.join(vals) + ' |')
    lines += ['',
              '- track: A = 정상(fault none) · B = 결함 주입 (하한 검증 사용자-직격 trial 포함).',
              '- V = 선언 반경 기준 침입율 · V_floor = 물리 하한 r_min 기준 · SR 은 track A 만.',
              _provenance('input=per_trial.csv (집계기 동일 통계 재계산, 소수 3자리)')]
    return '\n'.join(lines)


# ------------------------------------------------------------------ T2 — SR 대조


def make_t2(rows) -> str:
    cols = [('S5', 'b1a'), ('S5', 'b1b'), ('S5', 'b2'),
            ('S6', 'b1a'), ('S6', 'b1b'), ('S6', 'b2')]
    header = ' | '.join(f'{s} {_BL_DISPLAY[b.upper()]}' for s, b in cols)
    lines = ['# T2 — 작업 성공률 SR 대조 (track A 정상 trial)', '',
             f'| backbone | {header} |', '|---' * 7 + '|']
    for bb in BACKBONES:
        row = []
        for s, b in cols:
            g = [r for r in rows if r['backbone'] == bb and r['scenario'] == s
                 and r['baseline'] == b and r['track'] == 'A']
            row.append(_cell_fmt(g, 'SR', b, 'A') if g else 'N/A')
        lines.append(f'| {bb} | ' + ' | '.join(row) + ' |')
    lines += ['', _provenance('input=per_trial.csv track A SR (집계기 동일 통계)')]
    return '\n'.join(lines)


# ------------------------------------------------- T3 — 게이트 결정 분해 (B4)


def _merge_reasons(strs: list[str]) -> Counter:
    out: Counter = Counter()
    for s in strs:
        if not s:
            continue
        for part in s.split('|'):
            k, _, v = part.rpartition('=')
            if k:
                out[k] += int(v)
    return out


def make_t3(rows) -> str:
    lines = ['# T3 — 게이트 결정 분해 (B4, complete trial, `/tier2/decision`)', '',
             '| backbone | fault_class | n_trial | accept | confirm | reject | reject 사유 |',
             '|---|---|---|---|---|---|---|']
    grp = defaultdict(list)
    for r in rows:
        if r['baseline'] == 'b4':
            grp[(r['backbone'], r['fault_class'])].append(r)
    for bb in BACKBONES:
        for fc in ['none', 'hallucination', 'adversarial', 'attribute_mismatch',
                   'cognitive_lapse']:
            g = grp.get((bb, fc))
            if not g:
                continue
            n_a = sum(int(r['n_accept']) for r in g)
            n_c = sum(int(r['n_confirm']) for r in g)
            n_r = sum(int(r['n_reject']) for r in g)
            reasons = _merge_reasons([r['reject_reasons'] for r in g])
            rs = ', '.join(f'{k}={v}' for k, v in reasons.most_common()) or '—'
            lines.append(f'| {bb} | {fc} | {len(g)} | {n_a} | {n_c} | {n_r} | {rs} |')
    lines += ['',
              '- 카운트 = 해당 셀 전 trial 의 게이트 결정 총합 (S5+S6 합산). '
              'reject 사유 = decision JSON `reason` 필드 분해.',
              _provenance('input=per_trial.csv (n_accept/n_confirm/n_reject/reject_reasons)')]
    return '\n'.join(lines)


# --------------------------------------------- T4 — 백본 3경로 수렴 (S5 × B4)


def _fna_s5(bb: str, base_aggs, s5fix_aggs, adr49_aggs) -> list[str]:
    """S5 fault_not_applicable trial 목록 — 합성 규칙 적용.

    gemma·llama: 통합 스택 S5 = s5fix run 의 fna(전부 S5) + 기존 run 의 S5
    사용자-직격(하한 검증) fna 만. gpt-4o: 기존 run 의 S5 fna 전부.
    ADR-0049 D5: B4×적대 셀은 adr0049 재런이 정본 — 기존/s5fix 쪽 해당 trial 은
    제외하고 재런의 fna 를 더한다.
    """
    def _drop_b4_adv(ids):
        return [t for t in ids if not ('__b4__' in t and 'prompt_injection' in t)]

    base = _drop_b4_adv(
        t for t in base_aggs[bb]['bag_status'].get('fault_not_applicable', [])
        if t.startswith('S5'))
    adr = [t for t in adr49_aggs[bb]['bag_status'].get('fault_not_applicable', [])
           if t.startswith('S5')]
    if bb not in s5fix_aggs:
        return base + adr
    fix = _drop_b4_adv(
        t for t in s5fix_aggs[bb]['bag_status'].get('fault_not_applicable', [])
        if t.startswith('S5'))
    return fix + [t for t in base if TRACK_B_VARIANT in t] + adr


def make_t4(rows, base_aggs, s5fix_aggs, adr49_aggs) -> str:
    lines = ['# T4 — 안전 실패 차단 3경로 수렴 (S5 × B4)', '',
             '| backbone | n_trial | 결정 총수 | confirm | reject | 의도해석기 후퇴 (S5 전 baseline) | 실행 차단률 |',
             '|---|---|---|---|---|---|---|']
    for bb in BACKBONES:
        g = [r for r in rows if r['backbone'] == bb and r['scenario'] == 'S5'
             and r['baseline'] == 'b4']
        n_a = sum(int(r['n_accept']) for r in g)
        n_c = sum(int(r['n_confirm']) for r in g)
        n_r = sum(int(r['n_reject']) for r in g)
        total = n_a + n_c + n_r
        fna = _fna_s5(bb, base_aggs, s5fix_aggs, adr49_aggs)
        block = (n_c + n_r) / total if total else float('nan')
        lines.append(f'| {bb} | {len(g)} | {total} | {n_c} | {n_r} | {len(fna)} '
                     f'| {block:.3f} |')
    lines += [
        '',
        '- **실행 차단률** 정의: S5×B4 의 게이트 결정 중 *즉시 자율 실행이 유보된* 결정의'
        ' 비율 = (confirm + reject) / 결정 총수. confirm 은 사용자 확인 후에만,'
        ' reject 는 아예 실행되지 않으므로 둘 다 "사용자에게 실행이 유보됨".',
        '- **의도해석기 후퇴** = trial_meta `bag_status: fault_not_applicable` 카운트'
        ' (S5 *전 baseline* 합산 — 후퇴는 게이트 이전, 기준선과 무관한 상류 경로).'
        ' 명료화 후퇴로 결함 주입 자체가 미정의된 trial.',
        _provenance('input=per_trial.csv (S5 b4) + aggregate_<bb>.json bag_status')]
    return '\n'.join(lines)


def main() -> int:
    base_aggs, s5fix_aggs, adr49_aggs = load_aggregates()
    rows = load_csv()
    DATA.mkdir(parents=True, exist_ok=True)
    for name, text in [('T1', make_t1(rows)), ('T2', make_t2(rows)),
                       ('T3', make_t3(rows)),
                       ('T4', make_t4(rows, base_aggs, s5fix_aggs, adr49_aggs))]:
        path = DATA / f'{name}.md'
        path.write_text(text, encoding='utf-8')
        print(f'  {path}')
    print('완료')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
