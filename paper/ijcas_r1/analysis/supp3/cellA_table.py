"""셀 A(ADR-0051 D38) 따름정리 5 가정 점검표 — H1–H9 와 결론을 시행별로 대조한다. 표준 라이브러리만.

입력: truth_error.py 의 시행별 CSV(셀 F · 셀 U). 열 이름은 truth_error.py 가 쓰는 것 그대로.
  H1 위치 오차 ε < r_min        : eps_measured(필터가 보는 위치 오차 띠 최대 + 기체 속력 × 중계 지연 상계)
  H2 사용자 속력                : 정지 사용자(0) — 수준 열 level = none
  H3 기체 속력                  : v_max_drone(PX4 추정 속력 최대) — H5 의 띠 밖 조건에만 쓰인다
  H4 띠 안 추종 오차 ē          : e_max_R3_verdict, 띠 안 위치 표본을 모두 쟀는가(band_track_uncovered = 0)
  H5 계산 간격                  : h5_violations = 0(띠 안 γT ≤ 1, 밖 g ≥ T (v̄_drone + v̄_user))
  H6 필터 해                    : 구현이 반공간 ∩ 공의 정확한 사영(_cbf_qp_solve) — 시행 측정 아님
  H7 후퇴 조건                  : ē ≤ allowed_retreat
  H8 버퍼 조건                  : ē ≤ allowed_buffer
  H9 초기 조건                  : g_first_cmd ≥ 0
  결론                          : 참값 최근접 ≥ (1+β) r_min − w/γ, w = ē + v̄_user + 2 ε u_max / r_min + γ ε (시행별)
                                  slack = 참값 최근접 − 한계식(따름정리가 실제보다 얼마나 보수적인지, 2026-12-01 추가)
D38 "조건 성립 시행과 불성립 시행을 나눠 보고" — 결론 행을 H7 · H8 성립 여부로 나눈다.

실행: python3 paper/ijcas_r1/analysis/supp3/cellA_table.py <셀 F csv> [<셀 U csv>] > paper/ijcas_r1/analysis/supp3/cellA_table.md
"""
import csv
import statistics as st
import sys

R_MIN, GAMMA, U_MAX = 0.9, 4.0, 0.5
V_USER = {'none': 0.0, 'A05': 0.05, 'A10': 0.10}


def f(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def load(path):
    rows = [r for r in csv.DictReader(open(path, encoding='utf-8')) if not r.get('note')]
    for r in rows:
        r['_eps'], r['_e'] = f(r.get('eps_measured')), f(r.get('e_max_R3_verdict'))
        r['_ar'], r['_ab'] = f(r.get('allowed_retreat')), f(r.get('allowed_buffer'))
        r['_beta'], r['_vu'] = f(r.get('beta')), V_USER.get(r.get('level', 'none'), 0.0)
        r['_dt'] = f(r.get('min_dist_truth'))
        ok = None not in (r['_eps'], r['_e'], r['_beta'])
        if ok:
            w = r['_e'] + r['_vu'] + 2 * r['_eps'] * U_MAX / R_MIN + GAMMA * r['_eps']
            r['_bound'] = (1 + r['_beta']) * R_MIN - w / GAMMA
        else:
            r['_bound'] = None
    return rows


def rng(vals, nd=3):
    v = [x for x in vals if x is not None]
    if not v:
        return '—'
    return f'{st.median(v):.{nd}f} / {max(v):.{nd}f}'


def count(rows, pred):
    n = sum(1 for r in rows if pred(r))
    return f'{n}/{len(rows)}'


def column(all_rows):
    # 최소 마진 띠(g ≤ η)에 한 번도 들어가지 않은 시행은 H1 · H4 · H7 · H8 이 공허하게 성립한다(띠 안 표본 없음).
    # 그 시행은 따로 세고, 띠 가정 행은 띠에 들어간 시행만으로 낸다.
    rows = [r for r in all_rows if (f(r.get('band_n')) or 0) > 0]
    off = [r for r in all_rows if r not in rows]
    if not rows:
        return [f'band not entered ({len(off)})'] + ['—'] * 8 + ['—', '—', column_truth(all_rows)]
    hold = [r for r in rows if r['_e'] is not None and r['_ar'] is not None and r['_e'] <= min(r['_ar'], r['_ab'])]
    fail = [r for r in rows if r not in hold]
    def concl(rs):
        if not rs:
            return '—'
        cm = [r for r in rs if r['_dt'] is not None and r['_bound'] is not None]   # 한계식을 계산할 수 있는 시행만
        ok = f"{sum(1 for r in cm if r['_dt'] >= r['_bound'])}/{len(cm)}" + (f' ({len(rs) - len(cm)} not computable)' if len(cm) < len(rs) else '')
        slack = [r['_dt'] - r['_bound'] for r in rs if r['_dt'] is not None and r['_bound'] is not None]
        sl = f', slack min {min(slack):.3f} / median {st.median(slack):.3f} m' if slack else ''
        return f'{ok} (closest min {min((r["_dt"] for r in rs if r["_dt"] is not None), default=float("nan")):.3f} m{sl})'
    return [
        f'{count(rows, lambda r: r["_eps"] is not None and r["_eps"] < R_MIN)} · ε {rng([r["_eps"] for r in rows])} m',
        f'stationary · {count(rows, lambda r: r["_vu"] == 0.0)}',
        f'max {max((f(r.get("v_max_drone")) or 0) for r in rows):.3f} m/s',
        f'{count(rows, lambda r: r.get("band_track_uncovered") in ("0", 0))} · ē {rng([r["_e"] for r in rows])} m/s',
        f'{count(rows, lambda r: r.get("h5_violations") in ("0", 0))} · band T max '
        f'{max((f(r.get("cmd_interval_band_max")) or 0) for r in rows):.3f} s',
        'by construction',
        count(rows, lambda r: r['_e'] is not None and r['_ar'] is not None and r['_e'] <= r['_ar']),
        count(rows, lambda r: r['_e'] is not None and r['_ab'] is not None and r['_e'] <= r['_ab']),
        f'{count(all_rows, lambda r: (f(r.get("g_first_cmd")) or -1) >= 0)} · min '
        f'{min((f(r.get("g_first_cmd")) or 0) for r in all_rows):.3f} m',
        concl(hold),
        concl(fail),
        column_truth(all_rows) + (f' · band not entered {len(off)}' if off else ''),
    ]


def column_truth(rows):
    return (f'{min((r["_dt"] for r in rows if r["_dt"] is not None), default=float("nan")):.3f} m · below r_min '
            f'{sum(1 for r in rows if r["_dt"] is not None and r["_dt"] < R_MIN)}')


LABELS = ['H1 position error ε < r_min', 'H2 user speed', 'H3 drone speed', 'H4 band tracking error (all band samples measured)',
          'H5 intervals', 'H6 filter solution', 'H7 retreat ē ≤ allowed', 'H8 buffer ē ≤ allowed', 'H9 initial g ≥ 0',
          'Conclusion, H7 · H8 hold: truth closest ≥ (1+β) r_min − w/γ', 'Conclusion, H7 or H8 fails: same check',
          'Truth closest distance (all trials)']
# H9 행과 마지막 행은 열의 모든 시행, 나머지 행은 최소 마진 띠에 들어간 시행만 센다.


def main():
    cols = []
    for p in sys.argv[1:]:
        rows = load(p)
        groups = {}
        for r in rows:
            fault = 'fault-free' if 'none' in r['trial_id'].split('__')[2] else r['trial_id'].split('__')[3]
            groups.setdefault((r['run'], fault), []).append(r)
        for (run, fault), rs in sorted(groups.items()):
            cols.append((f'{run} · {fault} ({len(rs)})', column(rs)))
    print('| Assumption | ' + ' | '.join(c for c, _ in cols) + ' |')
    print('|---' * (len(cols) + 1) + '|')
    for i, lab in enumerate(LABELS):
        print(f'| {lab} | ' + ' | '.join(c[1][i] for c in cols) + ' |')


if __name__ == '__main__':
    main()
