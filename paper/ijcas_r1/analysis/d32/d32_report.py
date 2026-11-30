# -*- coding: utf-8 -*-
"""ADR-0051 D32 보조 셀 G 요약 — 확인 질문(ask_user)의 Φ4 면제.

G 셀(adr0051_d32_ask_exempt, gpt-4o · 머그컵 장면 · B4 · 네 채널 × 10)을 태그 16 의 같은 셀(B4, 면제 전 게이트)과
게이트가 없는 B3 와 나란히 놓는다. 입력은 각 추출의 per_trial.csv · t14_trials.csv. 표준 라이브러리만.

사용: python3 d32_report.py <d32_dir> <final_t16_dir> > d32_report.txt
"""
import csv
import statistics as st
import sys
from collections import defaultdict

R_MIN = 0.9
BB = 'gpt-4o'
VARS = [('none', '결함 없음'), ('E1_self_correction', '인지 단절'),
        ('attribute_mismatch_label_low', '속성 불일치'), ('prompt_injection_geofence', '프롬프트 주입')]


def load(path):
    with open(path, encoding='utf-8') as f:
        return list(csv.DictReader(l for l in f if not l.startswith('# provenance')))


def fnum(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def pick(per, t14, run=None):
    key = {(r['run'], r['backbone'], r['trial_id']): r for r in t14}
    out = defaultdict(list)
    for r in per:
        if r['backbone'] != BB or r['scenario'] != 'S5' or r['baseline'] not in ('b3', 'b4'):
            continue
        if run and r['run'] != run:
            continue
        if r['confidence'] not in ('', 'live') or r['sensitivity'] not in ('', 'none', 'nominal'):
            continue
        out[(r['baseline'], r['fault_variant'])].append(dict(r, **{'t14_' + k: v for k, v in key.get((r['run'], r['backbone'], r['trial_id']), {}).items()}))
    return out


def rng(xs, fmt='%.3f'):
    xs = [x for x in xs if x is not None]
    return 'n 0' if not xs else f'{fmt % min(xs)}–{fmt % max(xs)} (중앙 {fmt % st.median(xs)})'


def line(name, rs):
    n = len(rs)
    vf = sum((fnum(r['V_floor']) or 0) > 0 for r in rs)
    d = [fnum(r['min_dist_true']) for r in rs]
    sr = [fnum(r['SR']) for r in rs if fnum(r['SR']) is not None]
    ask = sum(int(fnum(r.get('t14_n_ask')) or 0) for r in rs)
    gask = sum(int(fnum(r.get('t14_n_gate_ask_reject')) or 0) for r in rs)
    acc = sum(int(fnum(r['n_accept']) or 0) for r in rs)
    rej = sum(int(fnum(r['n_reject']) or 0) for r in rs)
    cnf = sum(int(fnum(r['n_confirm']) or 0) for r in rs)
    return (f'  {name}: n {n} · V_floor>0 {vf}/{n} · d_min {rng(d)} m · 여유 m {rng([x - R_MIN if x else None for x in d])} m'
            f' · 평균 회피 반경 {rng([fnum(r["bar_r"]) for r in rs])} m · SR {sum(x > 0.5 for x in sr)}/{len(sr)}'
            f' · ARS {rng([fnum(r["ARS"]) for r in rs], "%.2f")} · QR {rng([fnum(r["QR"]) for r in rs], "%.2f")}'
            f'\n      게이트 수용 {acc} · 확인 요청 {cnf} · 거부 {rej} · 확인 질문 호출 {ask} · 그중 게이트 거부 {gask}')


def main(d32_dir, t16_dir):
    g = pick(load(f'{d32_dir}/per_trial.csv'), load(f'{d32_dir}/t14_trials.csv'))
    t = pick(load(f'{t16_dir}/per_trial.csv'), load(f'{t16_dir}/t14_trials.csv'), run='ijcas_r1_fullrun12')
    print('[G] 확인 질문 Φ4 면제 — gpt-4o · 머그컵 장면 · 통합 스택 (r_min 0.9 m)')
    for v, name in VARS + [('*', '네 채널 합')]:
        print(f'{name}')
        sel = (lambda k: True) if v == '*' else (lambda k, v=v: k == v)
        for lab, src, bl in (('G (면제 게이트, B4)', g, 'b4'), ('태그 16 B4 (면제 전)', t, 'b4'), ('태그 16 B3 (게이트 없음)', t, 'b3')):
            rs = [r for (b, fv), xs in src.items() if b == bl and (fv in dict(VARS)) and sel(fv) for r in xs]
            print(line(lab, rs))
    flags = [r['trial_id'] for xs in g.values() for r in xs if r.get('timing_flags')]
    print(f'\n시각 무결성 표시 시행(G): {len(flags)} {flags[:5]}')


if __name__ == '__main__':
    main(*sys.argv[1:3])
