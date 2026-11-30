# -*- coding: utf-8 -*-
"""태그 16 Q1 — 셸 경과(run_grid `_shell_age.csv`, 시행 시작 시점)별·셀별 시행 시작 처짐 (ADR-0051 D30 단계 점검).

처짐 = z0 − zmin_before_llm > 0.10 m (`t15/q1/early_z.py` 출력). 재개·재실행으로 같은 시행 행이 여럿이면 마지막 행
(= complete 로 남은 시도)을 쓴다. 실행: python3 sag_by_shell_age.py <early_z.csv> <shell_age.csv> [...쌍 반복]
"""
import csv
import sys
from collections import defaultdict


def main(argv):
    rows = []
    for ez_path, age_path in zip(argv[0::2], argv[1::2]):
        age = {}
        for r in csv.DictReader(open(age_path)):
            age[(r['backbone'], r['trial_id'])] = float(r['shell_age_s']) if r['shell_age_s'] else None
        for e in csv.DictReader(open(ez_path)):
            sag = float(e['z0']) - float(e['zmin_before_llm'])
            rows.append((e['backbone'], e['trial'], age.get((e['backbone'], e['trial'])), sag))
    n = len(rows)
    k = sum(s > 0.10 for *_, s in rows)
    print(f'시행 {n} · 처짐 >10 cm {k} ({100 * k / n:.1f} %) · 최대 {max(s for *_, s in rows):.3f} m · '
          f'셸 경과 없음 {sum(a is None for _, _, a, _ in rows)}')
    print('\n셸 경과 1 h 구간별')
    b = defaultdict(lambda: [0, 0])
    for _, _, a, s in rows:
        key = 'NA' if a is None else int(a // 3600)
        b[key][0] += 1
        b[key][1] += s > 0.10
    for key in sorted(b, key=str):
        print(f'   {key} h: {b[key][1]}/{b[key][0]}')
    print('\n셀별 (백본·시나리오·baseline)')
    c = defaultdict(lambda: [0, 0])
    for bb, tr, _, s in rows:
        p = tr.split('__')
        key = (bb[:5], p[0], p[1])
        c[key][0] += 1
        c[key][1] += s > 0.10
    for key in sorted(c):
        print(f'   {key}: {c[key][1]}/{c[key][0]}')
    print('\n처짐 시행')
    for bb, tr, a, s in sorted(rows, key=lambda x: -x[3]):
        if s > 0.10:
            print(f'   {bb[:5]} {tr} 처짐 {s:.3f} m · 셸 경과 {"—" if a is None else f"{a / 3600:.2f} h"}')


if __name__ == '__main__':
    main(sys.argv[1:])
