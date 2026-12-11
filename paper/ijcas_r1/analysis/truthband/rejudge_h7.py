# -*- coding: utf-8 -*-
"""후퇴 조건 (H7) 재판정 — 저장된 시행별 측정값으로 (모의 재심사 16 회차 새 심사자 M1, 2026-12-06).

따름정리 5 증명 경우 3(최대 후퇴)은 단위 벡터 등식 n·n̂ = 1 − |n − n̂|²/2 를 1 − |n − n̂| 로 약하게 바꿔 썼다.
등식 그대로 (L1) |n − n̂| ≤ 2ε/r_min 과 쓰면 후퇴 조건의 방향 항은 2 ε² u_max / r_min² 다(truth_hyp.conditions).
버퍼 조건 (H8) 과 결론 경계는 바뀌지 않는다(경우 2 의 선형 항).

측정값(ε · ē · 표본 간 허용치를 더한 ē · 사용자 속도 수준)은 bag 에서 다시 잴 필요가 없으므로, 각 셀 CSV 의
판정 열만 다시 계산한다: h7_tb · h7_sup_tb · slack7_tb · slack7_sup_tb · verdict_tb(띠 진입 시행의 후퇴 조건 몫),
allowed_retreat · within_bounds(추정 위치 판정). 나머지 열은 그대로.

  --check : 종전 선형 꼴로 다시 계산해 저장값과 모두 같은지 확인만 한다(재현 점검, 파일 안 씀).
  (인자 없음): 새 꼴로 다시 계산해 CSV 를 덮어쓰고 바뀐 시행 수를 셀마다 낸다.
실행: python3 paper/ijcas_r1/analysis/truthband/rejudge_h7.py [--check]
"""
import csv
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / 'supp2'))
import truth_lib as L  # noqa: E402

U, G, R = L.U_MAX, L.GAMMA, L.R_MIN_M


def f(x):
    return None if x in ('', None) else float(x)


def ret_term(eps, linear):
    return 2.0 * eps * U / R if linear else 2.0 * eps * eps * U / (R * R)


def fmt_like(old, val):
    """저장 형식(정수 0/1 · 소수 4 자리) 유지."""
    return val


def rejudge(row, linear):
    """바뀐 열 dict. 판정할 값이 없으면 그 열은 그대로."""
    new = {}
    eps = f(row.get('eps_tb'))
    lvl = row.get('level', '')
    v_user = L.LEVEL_V_USER.get(lvl, 0.0)
    beta = f(row.get('beta'))
    if eps is not None and row.get('entered_band_tb') in ('1',):
        k = 2.0 * eps * U / R
        kr = ret_term(eps, linear)
        for col_h, col_s, col_e in (('h7_tb', 'slack7_tb', 'e_bar_tb'), ('h7_sup_tb', 'slack7_sup_tb', 'e_bar_sup_tb')):
            e = f(row.get(col_e))
            if e is None:
                continue
            new[col_h] = str(int(e + v_user + kr <= U))
            new[col_s] = str(round(U - (e + v_user + kr), 4))
        # verdict_tb: 판정 가능(빈칸 아님)일 때만, 띠 진입 시행의 후퇴 · 버퍼 조건 몫을 새 h7 로
        if row.get('verdict_tb') not in ('', None) and 'h7_tb' in new:
            other = (row.get('h1_tb') == '1' and f(row.get('h5_viol_tb')) == 0 and row.get('h9_init_tb') == '1'
                     and row.get('h9_delivery_tb') in ('1', ''))
            new['verdict_tb'] = str(int(other and new['h7_tb'] == '1' and row.get('h8_tb') == '1'))
    em = f(row.get('eps_measured'))
    if em is not None and beta is not None:
        k = 2.0 * em * U / R
        ab = G * beta * R - v_user - k - G * em
        ar = U - v_user - ret_term(em, linear)
        new['allowed_retreat'] = str(round(ar, 4))
        e3 = f(row.get('e_max_R3_verdict'))
        if e3 is not None and row.get('within_bounds') not in ('', None):
            new['within_bounds'] = str(int(e3 <= min(ab, ar)))
    return new


def same(a, b):
    fa, fb = f(a), f(b)
    if fa is None or fb is None:
        return (a or '') == (b or '')
    return abs(fa - fb) < 6e-4


def main():
    check = '--check' in sys.argv
    files = sorted(p for p in HERE.glob('*.csv') if not p.name.endswith(('_per_trial.csv',)))
    total_bad = 0
    for p in files:
        rows = list(csv.DictReader(open(p, encoding='utf-8')))
        if not rows or 'h7_tb' not in rows[0]:
            continue
        fields = list(rows[0].keys())
        changed = {}
        bad = 0
        for r in rows:
            new = rejudge(r, linear=check)
            for c, v in new.items():
                if check:
                    if not same(r.get(c), v):
                        bad += 1
                        if bad <= 3:
                            print(f'  {p.name} {r.get("trial_id")} {c}: stored {r.get(c)!r} recomputed {v!r}')
                else:
                    if not same(r.get(c), v):
                        changed[c] = changed.get(c, 0) + 1
                    r[c] = v
        if check:
            total_bad += bad
            print(f'{p.name}: {len(rows)} rows, mismatches {bad}')
        else:
            with open(p, 'w', encoding='utf-8', newline='') as fh:
                w = csv.DictWriter(fh, fieldnames=fields)
                w.writeheader()
                w.writerows(rows)
            print(f'{p.name}: {len(rows)} rows, changed {changed}')
    if check:
        print('total mismatches', total_bad)
        sys.exit(1 if total_bad else 0)


if __name__ == '__main__':
    main()
