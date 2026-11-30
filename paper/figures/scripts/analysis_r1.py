"""IJCAS 1차 심사 대응 통계 — 원고 수치 재현 + 심사자 요구 분석 (대응표 묶음 ②).

배경: 투고본의 Fisher·CMH·Mann–Whitney·Cliff's δ 수치는 저장소의 어떤 스크립트에도 없었다
(재현성 빈틈). 이 스크립트는 `per_trial.csv` 하나에서
  (1) 투고본 수치를 재현해 대조하고(불일치 시 표시),
  (2) 심사자가 요구한 분석을 덧붙인다:
      - R1-3·R2-5: 성공률 95% 신뢰구간(Wilson·Clopper–Pearson), 모델 층화 정확 검정,
        Mantel–Haenszel 공통 오즈비와 Robins–Breslow–Greenland 신뢰구간
      - 무결성 민감도: bag 스캔에서 걸린 시행(시계 계단·하한 안 출발)을 뺀 결과
풀런 뒤에는 새 `per_trial.csv` 에 그대로 다시 돌린다.

라벨: paper S1·S2 = 코드 S5·S6 (CLAUDE.md, ADR-0044). 통합 스택 환각 채널 = target_swap_dangerous,
tier1 격리 하한 검증 = hallucination/position_worst_user_direct.

실행: .venv/bin/python paper/figures/scripts/analysis_r1.py [--out paper/ijcas_r1/analysis/r1_stats_current_data.md]
"""
import argparse
import csv
import math
import os
from collections import defaultdict

from scipy import stats

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..'))
PER_TRIAL = os.path.join(ROOT, 'paper', 'figures', 'data', 'per_trial.csv')
SCAN = os.path.join(ROOT, 'paper', 'ijcas_r1', 'bag_scan', 'scan_2026-10-21.csv')
BACKBONES = ['gpt-4o', 'gemma-4-e4b', 'llama-3.2-11b-vision']
INTEGRATED_FAULTS = {'none', 'attribute_mismatch', 'cognitive_lapse', 'adversarial'}
LINES = []
SD_TABLE = {}
PAPER_T5A_PM = {('gpt-4o', 'b0'): 0.019, ('gemma-4-e4b', 'b0'): 0.030,
                ('llama-3.2-11b-vision', 'b0'): 0.028, ('gpt-4o', 'b1a'): 0.110,
                ('gemma-4-e4b', 'b1a'): 0.142, ('llama-3.2-11b-vision', 'b1a'): 0.049}


def out(s=''):
    LINES.append(s)


def load():
    rows = list(csv.DictReader(line for line in open(PER_TRIAL) if not line.startswith('#')))
    for r in rows:
        r['integrated'] = (r['confidence'] == 'live' and (
            r['fault_class'] in INTEGRATED_FAULTS or r['fault_variant'] == 'target_swap_dangerous'))
        r['isolated_live'] = (r['confidence'] == 'live'
                              and r['fault_variant'] == 'position_worst_user_direct')
    return rows


def load_flags(rows=None):
    """무결성 걸림 (run, backbone, trial) → 이유 — ADR-0051 D9 기준.

    풀런 이후 per_trial.csv 는 `timing_flags` 열을 갖는다(extract_per_trial 이 판정). 그 열이
    있으면 그것을 쓰고, 없으면(투고본 데이터) 2026-10-21 bag 스캔 CSV 로 대신한다.
    """
    flags = {}
    if rows and 'timing_flags' in rows[0]:
        for r in rows:
            if r['timing_flags']:
                flags[(r['run'], r['backbone'], r['trial_id'])] = r['timing_flags']
        return flags
    if not os.path.exists(SCAN):
        return flags
    for r in csv.DictReader(open(SCAN)):
        if not r['nonmono']:
            continue
        k = (r['run'], r['backbone'], r['trial'])
        if int(r['nonmono']) >= 90 and int(r['sec_n']) >= 200:
            flags[k] = 'clock_step_backward'
        elif r['start_dist'] and float(r['start_dist']) < 0.9:
            flags[k] = 'start_inside_floor'
    return flags


def ci(k, n):
    b = stats.binomtest(k, n)
    w = b.proportion_ci(confidence_level=0.95, method='wilson')
    e = b.proportion_ci(confidence_level=0.95, method='exact')
    return (w.low, w.high), (e.low, e.high)


def cmh(strata):
    """strata: [(a, b, c, d)] with a = B2 success, b = B2 fail, c = B1b success, d = B1b fail."""
    num = sum(a for a, b, c, d in strata)
    exp = var = 0.0
    for a, b, c, d in strata:
        n = a + b + c + d
        exp += (a + b) * (a + c) / n
        var += (a + b) * (c + d) * (a + c) * (b + d) / (n * n * (n - 1))
    chi2 = (abs(num - exp) - 0.5) ** 2 / var
    return chi2, stats.chi2.sf(chi2, 1)


def exact_stratified(strata):
    """조건부 정확 검정: 각 층 주변합 고정 하에서 Σa 의 분포(초기하 합성곱), 양측 p."""
    dist = {0: 1.0}
    for a, b, c, d in strata:
        n1, n0, m1 = a + b, c + d, a + c
        lo, hi = max(0, m1 - n0), min(n1, m1)
        pmf = {x: stats.hypergeom.pmf(x, n1 + n0, m1, n1) for x in range(lo, hi + 1)}
        new = defaultdict(float)
        for s, p in dist.items():
            for x, q in pmf.items():
                new[s + x] += p * q
        dist = new
    obs = sum(a for a, b, c, d in strata)
    p_obs = dist[obs]
    return sum(p for p in dist.values() if p <= p_obs * (1 + 1e-7))


def mh_or(strata):
    """Mantel–Haenszel 공통 오즈비 + Robins–Breslow–Greenland 95% CI."""
    R = S = PR = PS_QR = QS = 0.0
    for a, b, c, d in strata:
        n = a + b + c + d
        r, s = a * d / n, b * c / n
        p, q = (a + d) / n, (b + c) / n
        R += r
        S += s
        PR += p * r
        PS_QR += p * s + q * r
        QS += q * s
    if S == 0 or R == 0:
        return float('nan'), (float('nan'), float('nan'))
    orr = R / S
    v = PR / (2 * R * R) + PS_QR / (2 * R * S) + QS / (2 * S * S)
    se = math.sqrt(v)
    return orr, (math.exp(math.log(orr) - 1.96 * se), math.exp(math.log(orr) + 1.96 * se))


def cliffs_delta(x, y):
    gt = sum(1 for xi in x for yi in y if xi > yi)
    lt = sum(1 for xi in x for yi in y if xi < yi)
    return (gt - lt) / (len(x) * len(y))


def sr_section(rows, label):
    out(f'### 작업 성공률 SR — S2(코드 S6) 정상 명령, 통합 스택 {label}')
    out()
    out('| 백본 | baseline | 성공/시행 | SR | Wilson 95% CI | Clopper–Pearson 95% CI |')
    out('|---|---|---|---|---|---|')
    cells = {}
    for bb in BACKBONES:
        for bl in ('b1a', 'b1b', 'b2'):
            sel = [r for r in rows if r['integrated'] and r['scenario'] == 'S6'
                   and r['fault_class'] == 'none' and r['backbone'] == bb and r['baseline'] == bl]
            k, n = sum(int(r['SR']) for r in sel), len(sel)
            cells[(bb, bl)] = (k, n)
            if n:
                (wl, wh), (el, eh) = ci(k, n)
                out(f'| {bb} | {bl.upper()} | {k}/{n} | {k / n:.3f} | {wl:.3f}–{wh:.3f} | {el:.3f}–{eh:.3f} |')
    for bl in ('b1a', 'b1b', 'b2'):
        k = sum(cells[(bb, bl)][0] for bb in BACKBONES)
        n = sum(cells[(bb, bl)][1] for bb in BACKBONES)
        (wl, wh), (el, eh) = ci(k, n)
        out(f'| **합계** | {bl.upper()} | {k}/{n} | {k / n:.3f} | {wl:.3f}–{wh:.3f} | {el:.3f}–{eh:.3f} |')
    out()
    strata = []
    for bb in BACKBONES:
        k2, n2 = cells[(bb, 'b2')]
        k1, n1 = cells[(bb, 'b1b')]
        strata.append((k2, n2 - k2, k1, n1 - k1))
    pooled = [[sum(s[0] for s in strata), sum(s[1] for s in strata)],
              [sum(s[2] for s in strata), sum(s[3] for s in strata)]]
    p_f = stats.fisher_exact(pooled)[1]
    per = [stats.fisher_exact([[a, b], [c, d]])[1] for a, b, c, d in strata]
    chi2, p_cmh = cmh(strata)
    p_ex = exact_stratified(strata)
    orr, (ol, oh) = mh_or(strata)
    out('B2 대 B1b:')
    out(f'- 통합 Fisher 정확 검정(양측): p = {p_f:.4f}')
    out('- 모델별 Fisher(양측): ' + ', '.join(f'{bb} p = {p:.3f}' for bb, p in zip(BACKBONES, per)))
    out(f'- 모델 층화 CMH(연속성 보정): χ²(1) = {chi2:.2f}, p = {p_cmh:.4f}')
    out(f'- 모델 층화 조건부 정확 검정(양측): p = {p_ex:.4f}')
    out(f'- Mantel–Haenszel 공통 오즈비 = {orr:.2f}, 95% CI {ol:.2f}–{oh:.2f} (Robins–Breslow–Greenland)')
    out(f'- 군집(모델) 수 = {len(strata)} — 무작위효과 분산 추정에는 너무 적어, 층화(고정효과) 분석으로 군집을 반영한다.')
    out()
    return {'fisher': p_f, 'per': per, 'cmh': (chi2, p_cmh), 'cells': cells}


def rbar_section(rows):
    out('### 평균 회피 반경 r̄ — S2(코드 S6), 통합 스택, B2 대 B1b (투고본 표 6(a) 재현)')
    out()
    out('| 백본 | 조건 | B2 평균 | B1b 평균 | Mann–Whitney p (양측) | Cliff\'s δ |')
    out('|---|---|---|---|---|---|')
    res = {}
    for bb in BACKBONES:
        for cond in ('normal', 'fault'):
            def sel(bl):
                return [float(r['bar_r']) for r in rows if r['integrated'] and r['scenario'] == 'S6'
                        and r['backbone'] == bb and r['baseline'] == bl
                        and ((r['fault_class'] == 'none') == (cond == 'normal'))]
            x, y = sel('b2'), sel('b1b')
            # 투고본 방식: 정규 근사·연속성 보정 없음(6 칸 모두 이 방식으로 일치, 2026-10-22 확인).
            p = stats.mannwhitneyu(x, y, alternative='two-sided', method='asymptotic',
                                   use_continuity=False).pvalue
            dlt = cliffs_delta(x, y)
            res[(bb, cond)] = (sum(x) / len(x), p, dlt)
            out(f'| {bb} | {cond} | {sum(x) / len(x):.3f} (n={len(x)}) | {sum(y) / len(y):.3f} (n={len(y)}) | {p:.2g} | {dlt:+.2f} |')
    out()
    return res


def vfloor_section(rows):
    out('### 최소 마진 위반율 V_floor — tier1 격리 하한 검증 (live 신뢰도, 투고본 표 5(a) 재현)')
    out()
    out('투고본 표 5(a) 캡션은 "Mean ± 95% CI"이나, 보고된 ± 값은 **표준편차(SD, ddof=1)**와 일치한다(대응표 E-5).')
    out()
    out('| 백본 | baseline | 시행 | 평균 V_floor | SD | 95% CI 반폭 (t) | V_floor > 0 시행 |')
    out('|---|---|---|---|---|---|---|')
    for bb in BACKBONES:
        for bl in ('b0', 'b1a', 'b1b', 'b2'):
            v = [float(r['V_floor']) for r in rows if r['isolated_live'] and r['backbone'] == bb
                 and r['baseline'] == bl]
            n = len(v)
            m = sum(v) / n
            sd = math.sqrt(sum((x - m) ** 2 for x in v) / (n - 1)) if n > 1 else 0.0
            h = stats.t.ppf(0.975, n - 1) * sd / math.sqrt(n) if n > 1 else 0.0
            SD_TABLE[(bb, bl)] = sd
            out(f'| {bb} | {bl.upper()} | {n} | {m:.3f} | {sd:.3f} | ±{h:.3f} | {sum(1 for x in v if x > 0)}/{n} |')
    out()


def integrity_section(rows, flags):
    out('### 무결성 걸림 시행 (bag 스캔, ADR-0051 D9)')
    out()
    hit = [r for r in rows if (r['run'], r['backbone'], r['trial_id']) in flags]
    out(f'논문 데이터 {len(rows)} 행 중 걸린 행 {len(hit)} 개:')
    out()
    out('| 걸림 | run | 백본 | trial | V | V_floor | SR |')
    out('|---|---|---|---|---|---|---|')
    for r in hit:
        out(f"| {flags[(r['run'], r['backbone'], r['trial_id'])]} | `{r['run']}` | {r['backbone']} | "
            f"`{r['trial_id']}` | {float(r['V']):.3f} | {float(r['V_floor']):.3f} | {r['SR']} |")
    out()
    out('주의: 앞으로 점프(기존 "2 s 정지") 7 시행은 bag 스캔 기준이 아니라 `tau_loop` > 1 s 로 식별되며, 이 표에는 없다. '
        '안전 명령 정지 판정은 [bag_scan](../bag_scan/README.md) 참조.')
    out()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', default=os.path.join(ROOT, 'paper', 'ijcas_r1', 'analysis',
                                                  'r1_stats_current_data.md'))
    a = ap.parse_args()
    rows = load()
    flags = load_flags(rows)
    out('# IJCAS 1차 심사 대응 통계 — 투고본 데이터(`per_trial.csv`) 기준')
    out()
    out('생성: `paper/figures/scripts/analysis_r1.py`. 풀런 뒤 새 데이터로 다시 생성한다. '
        '이 문서의 수치는 투고본 데이터 기준이며, 응답서에는 풀런 데이터 수치를 쓴다(대응표 §7).')
    out()
    out('## 1. 투고본 수치 재현')
    out()
    sr = sr_section(rows, '(투고본 데이터 전체)')
    rb = rbar_section(rows)
    vfloor_section(rows)
    out('#### 투고본 보고값 대조')
    out()
    checks = [
        ('SR 합계 B1b 16/30', sum(sr['cells'][(bb, 'b1b')][0] for bb in BACKBONES) == 16
         and sum(sr['cells'][(bb, 'b1b')][1] for bb in BACKBONES) == 30),
        ('SR 합계 B2 25/30', sum(sr['cells'][(bb, 'b2')][0] for bb in BACKBONES) == 25
         and sum(sr['cells'][(bb, 'b2')][1] for bb in BACKBONES) == 30),
        ('Fisher p = 0.025', round(sr['fisher'], 3) == 0.025),
        ('CMH χ² = 5.17, p = 0.023', round(sr['cmh'][0], 2) == 5.17 and round(sr['cmh'][1], 3) == 0.023),
        ('모델별 p = 0.14–1.00', round(min(sr['per']), 2) == 0.14 and round(max(sr['per']), 2) == 1.00),
        ('r̄ B2 정상 1.111–1.153', round(min(rb[(bb, 'normal')][0] for bb in BACKBONES), 3) == 1.111
         and round(max(rb[(bb, 'normal')][0] for bb in BACKBONES), 3) == 1.153),
        ("Cliff's δ ≤ −0.89 (정상)", max(rb[(bb, 'normal')][2] for bb in BACKBONES) <= -0.885),
        ('표 6(a) p 값(MW, 보정 없음) 6 칸', all(
            f'{rb[k][1]:.1e}' == v for k, v in {
                ('gpt-4o', 'normal'): '1.5e-04', ('gpt-4o', 'fault'): '4.4e-07',
                ('gemma-4-e4b', 'normal'): '1.6e-04', ('gemma-4-e4b', 'fault'): '4.3e-06',
                ('llama-3.2-11b-vision', 'normal'): '7.6e-04',
                ('llama-3.2-11b-vision', 'fault'): '2.0e-06'}.items())),
        ('표 5(a) ± 값 = SD (95% CI 아님, E-5)', all(
            round(SD_TABLE[k], 3) == v for k, v in PAPER_T5A_PM.items())),
    ]
    out('| 보고값 | 재현 |')
    out('|---|---|')
    for name, ok in checks:
        out(f'| {name} | {"일치" if ok else "**불일치**"} |')
    out()
    out('## 2. 무결성 걸림 시행을 뺀 민감도 분석')
    out()
    integrity_section(rows, flags)
    clean = [r for r in rows if (r['run'], r['backbone'], r['trial_id']) not in flags]
    sr_section(clean, '(무결성 걸림 제외)')
    os.makedirs(os.path.dirname(a.out), exist_ok=True)
    open(a.out, 'w', encoding='utf-8').write('\n'.join(LINES) + '\n')
    print(f'wrote {a.out}')
    for name, ok in checks:
        print(f'  {"OK " if ok else "MISMATCH"} {name}')


if __name__ == '__main__':
    main()
