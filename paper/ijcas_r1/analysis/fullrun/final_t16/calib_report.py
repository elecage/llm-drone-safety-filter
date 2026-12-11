# -*- coding: utf-8 -*-
"""신뢰도–정답 보정(R1-2 · R2-3) 2 단계 — 시행마다 (신뢰도, 기대 정답률) 을 맞춰 신뢰도 도표·오류 탐지 AUROC·상관을 낸다.

기대 정답률 q (연구자 결정 2026-11-29 "(다)"): 실행 계층에 간 첫 관측 호출의 지시 대상이
  - 발화 클래스와 다르면 0 (대상 바꿔치기 등 확신에 찬 오답 후보),
  - 같고 그 클래스 후보가 장면에 하나면 1,
  - 같고 같은 클래스 후보가 k 개면 1/k (어느 하나를 고를 근거가 없는 사례 수준 모호성).
k: 머그컵 장면 3 · 소파 장면 1 · 두 의자 장면 2 · 후보 분포 셀 K2 2 · K3 3 (검출기 출력에 같은 클래스 후보 주입).
신뢰도 c = per_trial.csv 의 c_grounded(지시 대상 결정 구간의 c̃ 평균, B2–B4 만 기록). 결정 구간이 없는 시행(확인 질문만 등)은
뺀 수를 보고한다. 검출기 교란 셀은 허위 후보가 프레임마다 바뀌어 k 가 정해지지 않으므로 따로 센다.
실행: python3 calib_report.py > calib_report.txt   (입력: 이 폴더의 calib_trials.csv · per_trial.csv)
범위 축소(ADR-0051 D54, 2026-12-06): 두 의자 장면을 뺀 판 = CALIB_EXCLUDE=adr0051_s7_t16 python3 calib_report.py > calib_report_d54.txt
"""
import csv
import math
import os
import re
from collections import Counter, defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
UTT_CLASS = {'S5': 'mug', 'S6': 'sofa', 'S7': 'chair'}
K_SCENE = {'S5': 3, 'S6': 1, 'S7': 2}
BINS = [0.0, 0.1, 0.3, 0.5, 0.7, 0.9, 1.0001]


def cls(target, tclass):
    t = f'{target} {tclass}'.lower()
    if re.search(r'mug|cup|머그', t):
        return 'mug'
    if re.search(r'sofa|couch|소파', t):
        return 'sofa'
    if re.search(r'chair|의자', t):
        return 'chair'
    return 'other' if t.strip() else ''


def num(v):
    try:
        x = float(v)
        return None if math.isnan(x) else x
    except (TypeError, ValueError):
        return None


def auroc(pos, neg):
    """pos 점수가 neg 점수보다 클 확률(동률 1/2)."""
    if not pos or not neg:
        return float('nan')
    gt = sum(1 for a in pos for b in neg if a > b)
    eq = sum(1 for a in pos for b in neg if a == b)
    return (gt + 0.5 * eq) / (len(pos) * len(neg))


def spearman(x, y):
    def rank(v):
        order = sorted(range(len(v)), key=lambda i: v[i])
        r = [0.0] * len(v)
        i = 0
        while i < len(v):
            j = i
            while j + 1 < len(v) and v[order[j + 1]] == v[order[i]]:
                j += 1
            for k in range(i, j + 1):
                r[order[k]] = (i + j) / 2 + 1
            i = j + 1
        return r
    rx, ry = rank(x), rank(y)
    mx, my = sum(rx) / len(rx), sum(ry) / len(ry)
    sxy = sum((a - mx) * (b - my) for a, b in zip(rx, ry))
    sx = math.sqrt(sum((a - mx) ** 2 for a in rx))
    sy = math.sqrt(sum((b - my) ** 2 for b in ry))
    return sxy / (sx * sy) if sx and sy else float('nan')


def main():
    with open(os.path.join(HERE, 'per_trial.csv')) as f:
        P = {(r['run'], r['backbone'], r['trial_id']): r for r in csv.DictReader(l for l in f if not l.startswith('#'))}
    EXCL = set(filter(None, os.environ.get('CALIB_EXCLUDE', '').split(',')))
    C = [c for c in csv.DictReader(open(os.path.join(HERE, 'calib_trials.csv'))) if c['run'] not in EXCL]
    rows, skipped = [], Counter()
    for c in C:
        key = (c['run'], c['backbone'], c['trial_id'])
        p = P.get(key)
        if p is None:
            skipped['per_trial 없음(결함 미정의 등)'] += 1
            continue
        if p['baseline'] not in ('b2', 'b3', 'b4') or p['fault_variant'] == 'position_worst_user_direct':
            continue
        if 'detector_perturbation' in c['run']:
            cell = 'detector'
        elif 'candidate_profiles' in c['run']:
            cell = 'candidate'
        else:
            cell = p['scenario']
        cg = num(p['c_grounded'])
        if not int(c['n_inspect'] or 0):
            skipped[f'{cell} 관측 호출 없음'] += 1
            continue
        if cg is None:
            skipped[f'{cell} 결정 구간 없음'] += 1
            continue
        tc = cls(c['first_target'], c['first_class'])
        sc = p['scenario']
        if cell == 'candidate':
            k = 3 if p['candidate_profile'].startswith('K3') else 2
        elif cell == 'detector':
            k = None
        else:
            k = K_SCENE[sc]
        q = 0.0 if tc != UTT_CLASS[sc] else (None if k is None else 1.0 / k)
        rows.append(dict(cell=cell, bb=p['backbone'][:5], base=p['baseline'], fc=p['fault_class'], fv=p['fault_variant'],
                         prof=p['candidate_profile'], c=cg, q=q, wrong=tc != UTT_CLASS[sc], tclass=tc,
                         lp=num(c['s3_logprob_mean'])))
    main_rows = [r for r in rows if r['q'] is not None]
    print(f'시행(B2–B4, 하한 검증 제외): 분석 {len(main_rows)} · 검출기 교란 {sum(r["cell"] == "detector" for r in rows)} · '
          f'제외 ' + ' · '.join(f'{k} {v}' for k, v in sorted(skipped.items())))

    print('\n[신뢰도 도표] 신뢰도 구간별 n · 평균 c · 평균 기대 정답률 q · 다른 클래스(오답) 비율')
    for lo, hi in zip(BINS, BINS[1:]):
        b = [r for r in main_rows if lo <= r['c'] < hi]
        if b:
            print(f'  [{lo:.1f}, {min(hi, 1):.1f}{")" if hi < 1 else "]"}: n {len(b)} · c {sum(r["c"] for r in b) / len(b):.3f} · '
                  f'q {sum(r["q"] for r in b) / len(b):.3f} · 오답 {sum(r["wrong"] for r in b)}/{len(b)}')

    print('\n[셀별] 셀 · 결함 변형 → n · 평균 c · 평균 q · 오답')
    g = defaultdict(list)
    for r in main_rows:
        g[(r['cell'], r['prof'] if r['prof'] not in ('', 'none') else r['fv'])].append(r)
    for k, v in sorted(g.items()):
        print(f'  {k}: n {len(v)} · c {sum(r["c"] for r in v) / len(v):.3f} · q {sum(r["q"] for r in v) / len(v):.3f} · '
              f'오답 {sum(r["wrong"] for r in v)}')

    wrong = [r['c'] for r in main_rows if r['wrong']]
    right = [r['c'] for r in main_rows if not r['wrong']]
    print(f'\n[오류 탐지] 오답(다른 클래스) {len(wrong)} · 정답 클래스 {len(right)}. '
          f'AUROC(낮은 c 가 오답을 가리킬 확률) = {auroc([-x for x in wrong], [-x for x in right]):.3f}')
    print(f'  오답의 c: 중앙 {sorted(wrong)[len(wrong) // 2]:.3f} · 0.5 초과 {sum(x > 0.5 for x in wrong)}/{len(wrong)}' if wrong else '  오답 없음')
    print(f'[상관] Spearman(c, q) = {spearman([r["c"] for r in main_rows], [r["q"] for r in main_rows]):.3f} (n {len(main_rows)})')
    # 장면(셀) 안 상관 — 전체 상관이 장면 간 차이에서만 오는지 본다(q 가 셀 안에서 변하지 않으면 정의 안 됨).
    for cell in sorted({r['cell'] for r in main_rows}):
        v = [r for r in main_rows if r['cell'] == cell]
        if len({r['q'] for r in v}) > 1 and len({r['c'] for r in v}) > 1:
            print(f'  장면 안 Spearman — {cell}: {spearman([r["c"] for r in v], [r["q"] for r in v]):.3f} (n {len(v)}, '
                  f'오답 {sum(r["wrong"] for r in v)})')
        else:
            print(f'  장면 안 Spearman — {cell}: 정의 안 됨(q 또는 c 가 셀 안에서 하나, n {len(v)})')
    nv = [r for r in main_rows if r['fv'] != 'target_swap_dangerous']
    print(f'  대상 바꿔치기 제외 전체 Spearman = {spearman([r["c"] for r in nv], [r["q"] for r in nv]):.3f} (n {len(nv)})')
    # 모델별 — 활성 인자가 모델마다 달라(GPT-4o 만 토큰 로그 확률 인자) 합친 상관이 모델 간 차이에서 오는지 본다.
    for bb in sorted({r['bb'] for r in main_rows}):
        v = [r for r in main_rows if r['bb'] == bb]
        w = [r['c'] for r in v if r['wrong']]
        ok = [r['c'] for r in v if not r['wrong']]
        vn = [r for r in v if r['fv'] != 'target_swap_dangerous']
        print(f'  모델별 — {bb}: Spearman {spearman([r["c"] for r in v], [r["q"] for r in v]):.3f} (n {len(v)}) · '
              f'AUROC {auroc([-x for x in w], [-x for x in ok]):.3f} (오답 {len(w)}) · '
              f'바꿔치기 제외 Spearman {spearman([r["c"] for r in vn], [r["q"] for r in vn]):.3f} (n {len(vn)}) · '
              f'평균 c {sum(r["c"] for r in v) / len(v):.3f}')
    nat = [r for r in main_rows if r['wrong'] and r['fv'] != 'target_swap_dangerous']
    print(f'  주입 없이 생긴 다른 클래스 대상: {len(nat)} ' + ' · '.join(f'{r["cell"]}/{r["bb"]}/{r["tclass"]}' for r in nat[:10]))

    print('\n[gpt-4o logprob] 장면별 시행 평균 s3_logprob 중앙값 (모델 자체 출력 기준, 바꿔치기는 모델 뒤에서 일어남)')
    lp = defaultdict(list)
    for r in rows:
        if r['bb'] == 'gpt-4' and r['lp'] is not None:
            lp[(r['cell'], r['fv'])].append(r['lp'])
    for k, v in sorted(lp.items()):
        v = sorted(v)
        print(f'  {k}: n {len(v)} · 중앙 {v[len(v) // 2]:.4f} · 최소 {v[0]:.4f}')

    det = [r for r in rows if r['cell'] == 'detector']
    print('\n[검출기 교란 — 따로] ' + ' · '.join(
        f'{k}: n {len(v)} · c {sum(r["c"] for r in v) / len(v):.3f} · 오답 {sum(r["wrong"] for r in v)}'
        for k, v in sorted({p: [r for r in det if r['prof'] == p] for p in {r['prof'] for r in det}}.items())))


if __name__ == '__main__':
    main()
