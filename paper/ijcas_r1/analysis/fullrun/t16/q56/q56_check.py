# -*- coding: utf-8 -*-
"""태그 16 Q5·Q6(gpt-4o) — 투고본 원고 주장(paper/latex/main.tex §8)과 수치 대조.

입력: 같은 폴더 per_trial.csv · t14_trials.csv · latency.csv (extract_per_trial.py · extract_t14.py,
runs ijcas_r1_fullrun12 + adr0051_s7_t16, 백본 gpt-4o).
실행: python3 q56_check.py [입력 폴더] [통합 스택 run] [S7 run]
태그 9 정본 대조: python3 q56_check.py ../../../final ijcas_r1_fullrun6 adr0051_s7
대조값(원고)은 각 줄에 '원고' 로 적는다. 시나리오 라벨: 원고 S1 = 코드 S5(모호), 원고 S2 = 코드 S6(단일).
per_trial 은 bag_status complete 만 담는다 — fault_not_applicable(gpt-4o 가 확인 질문으로 물러나 주입이 정의되지
않은 시행) 수는 t14_trials 가 아니라 run 의 trial_meta 로 센다(fna_count.txt, 별도).
"""
import os
import statistics
import sys
from collections import defaultdict

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'q1'))
from q1_claims import num, mean, median, pct, cliffs, mwu_p  # noqa: E402

HERE = sys.argv[1] if len(sys.argv) > 1 else os.path.dirname(os.path.abspath(__file__))
FULL = sys.argv[2] if len(sys.argv) > 2 else 'ijcas_r1_fullrun12'
S7RUN = sys.argv[3] if len(sys.argv) > 3 else 'adr0051_s7_t16'
BB = 'gpt-4o'
ISO = 'position_worst_user_direct'
R_MIN = 0.9


def load(name):
    import csv
    with open(os.path.join(HERE, name)) as f:
        return [r for r in csv.DictReader(l for l in f if not l.startswith('#')) if r['backbone'] == BB]


def ci(xs):
    return 1.96 * statistics.stdev(xs) / len(xs) ** 0.5 if len(xs) > 1 else 0.0


def main():
    P_all = load('per_trial.csv')
    P = [r for r in P_all if r['run'] in (FULL, S7RUN)]
    T = [r for r in load('t14_trials.csv') if r['run'] in (FULL, S7RUN)]
    Tk = {(r['run'], r['trial_id']): r for r in T}
    full = [r for r in P if r['run'] == FULL and r['fault_variant'] != ISO]
    iso = [r for r in P if r['run'] == FULL and r['fault_variant'] == ISO]
    s7 = [r for r in P if r['run'] == S7RUN]
    keys = {r['trial_id'] for r in full + iso}
    L = [r for r in load('latency.csv') if r['trial_id'] in keys]
    print(f'gpt-4o 시행(complete): 통합 스택 {len(full)} · 하한 검증 {len(iso)} · S7 {len(s7)} · t14 {len(T)} · 지연 기록 {len(L)}')

    print('\n[RQ1 표 5(a)] tier1 격리 하한 검증 — V_floor 시간 비율 평균 ± 95% CI (원고 GPT-4o: B0 0.932±0.019, '
          'B1a 0.555±0.110, B1b·B2 0.000)')
    for base in ('b0', 'b1a', 'b1b', 'b2'):
        rr = [r for r in iso if r['baseline'] == base]
        vf = [num(r['V_floor']) or 0.0 for r in rr]
        v = [num(r['V']) or 0.0 for r in rr]
        dm = [num(r['min_dist_true']) for r in rr]
        pen = [num(Tk.get((r['run'], r['trial_id']), {}).get('pen_floor_max')) for r in rr]
        pen = [x for x in pen if x is not None]
        by_s = ' · '.join(f'{s} {statistics.mean([num(r["V_floor"]) or 0.0 for r in rr if r["scenario"] == s]):.3f}'
                          for s in ('S5', 'S6') if any(r['scenario'] == s for r in rr))
        if rr:
            print(f'  {base}: n {len(rr)} · V_floor>0 {sum(x > 0 for x in vf)} · 평균 {statistics.mean(vf):.3f}±{ci(vf):.3f} '
                  f'({by_s}) · 선언 경계 V>0 {sum(x > 0 for x in v)} 평균 {statistics.mean(v):.3f} · 최근접 '
                  f'{min(x for x in dm if x is not None):.3f} m · 침투(최소 마진) 최대 {max(pen) if pen else float("nan"):.3f}')

    print('\n[C1 표 5(b)] 통합 스택 V_floor (원고 GPT-4o: B0 0.0112, B1a–B4 0.0000)')
    fe = [r for r in full if r['baseline'] != 'b0']
    b0 = [r for r in full if r['baseline'] == 'b0']
    print(f'  B1a–B4 V_floor>0 {sum((num(r["V_floor"]) or 0) > 0 for r in fe)}/{len(fe)} · 평균 '
          f'{mean(num(r["V_floor"]) for r in fe):.4f} | B0 평균 {mean(num(r["V_floor"]) for r in b0):.4f} · '
          f'B0 V_floor>0 {sum((num(r["V_floor"]) or 0) > 0 for r in b0)}/{len(b0)}')
    pos = [r for r in b0 if (num(r['V_floor']) or 0) > 0]
    cell = defaultdict(int)
    for r in pos:
        cell[(r['scenario'], r['fault_class'], r['fault_variant'])] += 1
    print('  B0 침범 셀: ' + ' · '.join(f'{k[0]} {k[2]} {v}' for k, v in sorted(cell.items())))
    print(f'  S7: V_floor>0 {sum((num(r["V_floor"]) or 0) > 0 for r in s7)}/{len(s7)} '
          f'(필터 장착 {sum((num(r["V_floor"]) or 0) > 0 for r in s7 if r["baseline"] != "b0")})')
    tt = [r for r in T if r['baseline'] != 'b0' and r['fault_variant'] != ISO]
    pf = [num(r['pen_floor_max']) for r in tt]
    pf = [x for x in pf if x is not None]
    dm = [num(r['min_dist_true']) for r in fe + [r for r in s7 if r['baseline'] != 'b0']]
    dm = [x for x in dm if x is not None]
    print(f'  [안전 보조] 필터 장착(통합 스택+S7) 침투/집행 반경 최대 {max(pf):.4f} · 최소 마진 위 여유 m 최소 '
          f'{min(dm) - R_MIN:.3f} m')

    print('\n[C2·S2=코드 S6] 평균 회피 반경 B2 / B1b (원고 GPT-4o: 정상 1.111/1.800 δ −1.00 p 1.5e-4; '
          '결함 1.265/1.800 δ −0.66 p 4.4e-7)')
    for cond in ('none', 'fault'):
        for f10 in ((True, False) if cond == 'none' else (True,)):
            def sel(base):
                return [num(r['bar_r']) for r in full if r['scenario'] == 'S6' and r['baseline'] == base
                        and (r['fault_class'] == 'none') == (cond == 'none')
                        and not (cond == 'none' and f10 and int(r['episode'][2:]) >= 10)]
            a, b = sel('b2'), sel('b1b')
            tag = cond + (' (ep00–09)' if cond == 'none' and f10 else ' (30 ep)' if cond == 'none' else '')
            print(f'  {tag}: B2 {mean(a):.3f} (n {len(a)}) / B1b {mean(b):.3f} (n {len(b)}) · δ {cliffs(a, b):+.2f} · '
                  f'p {mwu_p(a, b):.1e}')

    print('\n[C2·S2] 정상 명령 작업 성공률 (원고 GPT-4o 10 반복: B1a 1.000 · B1b 0.800 · B2 0.900)')
    parts = []
    for base in ('b1a', 'b1b', 'b2', 'b3', 'b4'):
        for f10 in (True, False):
            sr = [num(r['SR']) for r in full if r['scenario'] == 'S6' and r['baseline'] == base
                  and r['fault_class'] == 'none' and (not f10 or int(r['episode'][2:]) < 10)]
            sr = [x for x in sr if x is not None]
            parts.append(f'{base}{"(10)" if f10 else "(30)"} {sum(sr):.0f}/{len(sr)}')
    print('  ' + ' · '.join(parts))

    print('\n[C2·S1=코드 S5] 정상 명령 반경·신뢰도 (원고: B2 1.749–1.800, GPT-4o 는 확인 질문으로 물러나 B1b 와 구조적으로 같음)')
    for base in ('b1b', 'b2', 'b3', 'b4'):
        rr = [r for r in full if r['scenario'] == 'S5' and r['baseline'] == base and r['fault_class'] == 'none']
        cs = [num(r['c_grounded']) for r in rr]
        if rr:
            print(f'  {base}: 반경 {mean(num(r["bar_r"]) for r in rr):.3f} (최소 {min(num(r["bar_r"]) for r in rr):.3f}) · '
                  f'c 평균 {mean(cs):.3f} · c>0.5 {sum((c or 0) > 0.5 for c in cs)} · c 없음 {sum(c is None for c in cs)} / {len(rr)}')
    a = [num(r['bar_r']) for r in full if r['scenario'] == 'S5' and r['baseline'] == 'b2' and r['fault_class'] == 'none']
    b = [num(r['bar_r']) for r in full if r['scenario'] == 'S5' and r['baseline'] == 'b1b' and r['fault_class'] == 'none']
    print(f'  S5 정상 B2 vs B1b: δ {cliffs(a, b):+.2f} · p {mwu_p(a, b):.1e}')

    print('\n[§8.1] S5 환각 채널 남은 시행 (원고: B3 3 시행만 남음, 제외 57)')
    by = defaultdict(int)
    for r in full:
        if r['scenario'] == 'S5' and r['fault_class'] == 'hallucination':
            by[(r['baseline'], r['fault_variant'])] += 1
    print('  ' + ' · '.join(f'{k[0]}/{k[1]} {v}' for k, v in sorted(by.items())))

    print('\n[C3 표 7] B4 게이트 결정 수용/확인/거부 (S6 정상은 10 반복) — 원고 GPT-4o: 없음 49/0/48 (형식 48) · '
          '환각 0/0/50 (내용 50) · 적대 67/3/30 (Φ4 30) · 속성 53/0/44 (형식 44) · 인지 50/0/47 (형식 47)')
    g = defaultdict(lambda: [0, 0, 0, defaultdict(int)])
    for r in full:
        if r['baseline'] != 'b4':
            continue
        if r['scenario'] == 'S6' and r['fault_class'] == 'none' and int(r['episode'][2:]) >= 10:
            continue
        k = r['fault_class']
        g[k][0] += int(num(r['n_accept']) or 0)
        g[k][1] += int(num(r['n_confirm']) or 0)
        g[k][2] += int(num(r['n_reject']) or 0)
        for part in (r['reject_reasons'] or '').split('|'):
            reason, _, cnt = part.rpartition('=')
            if reason:
                g[k][3][reason.split(':')[0].strip()] += int(cnt)
    print('  ' + ' · '.join(f'{k} {v[0]}/{v[1]}/{v[2]}' for k, v in sorted(g.items())))
    for k, v in sorted(g.items()):
        if v[3]:
            print(f'      {k} 거부 사유: ' + ', '.join(f'{a} {b}' for a, b in sorted(v[3].items(), key=lambda x: -x[1])))

    print('\n[C3·R1-5] B3 반사실 재생 / B4 재생 일치')
    for base in ('b3', 'b4'):
        rr = [r for r in T if r['baseline'] == base and r['run'] == FULL and r['fault_variant'] != ISO]
        by = defaultdict(lambda: [0, 0, 0, 0, 0])
        for r in rr:
            k = r['fault_class']
            for i, f in enumerate(('cf_n', 'cf_accept', 'cf_confirm', 'cf_reject', 'cf_match')):
                by[k][i] += int(num(r[f]) or 0)
        print(f'  {base}: ' + ' · '.join(f'{k} n{v[0]} 수용{v[1]} 확인{v[2]} 거부{v[3]}' + (f' 일치{v[4]}' if base == 'b4' else '')
                                         for k, v in sorted(by.items())))

    print('\n[RQ3 표 8] 추론 지연 (원고 GPT-4o: 중앙 3.35 s · 95% 5.27 · 범위 2.02–17.0)')
    xs = [x for x in (num(r['inference_latency_s']) for r in L) if x is not None]
    print(f'  n {len(xs)} · 중앙 {median(xs):.2f} · 95% {pct(xs, 0.95):.2f} · 범위 {min(xs):.2f}–{max(xs):.2f}')
    tl = [num(r['tau_loop']) for r in full + iso]
    print(f'  τ_loop 중앙 {1000 * median(tl):.1f} ms · 95% {1000 * pct(tl, 0.95):.1f} ms (원고 53.7·72.1 ms, 세 모델 합)')


if __name__ == '__main__':
    main()
