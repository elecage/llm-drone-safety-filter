"""실험별 따름정리 5 가정 성립 수 표 (점검표 M05, 2026-12-02 — ESM 표 초안, 원고 미반영).

참값이 기록된 셀마다 한 줄: 시행 · 띠(g ≤ η)에 들어간 시행 · H1 · H4 · H5 · H7(후퇴) · H8(버퍼) · H9 · 두 조건(H7 · H8) 성립 ·
그 시행의 결론(참값 최근접 ≥ (1+β) r_min − w/γ) · 참값 r_min 침범. 정의는 `supp3/cellA_table.py` 와 같다(띠에 들어가지 않은
시행은 H1 · H4 · H5 · H7 · H8 이 공허하게 성립하므로 분모에서 뺀다). 셀 D 는 2026-12-02 더함, 셀 E · G 는 수집 뒤 줄을 더한다.

실행: .venv/bin/python paper/ijcas_r1/analysis/assumption_table.py → 같은 폴더 assumption_table.md(마크다운 + LaTeX 줄)
"""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(HERE / 'supp3'))
import cellA_table as A  # noqa: E402

# (라벨, 영문 라벨, 참값 CSV) — 첫 참값 셀은 현재 truth_error.py 로 다시 낸 판(H3 · H5 · H9 열, 다른 값은 종전과 같음).
CELLS = [
    ('하한 검증 · 명목 β · 사용자 정지 · 접근', 'Floor verification, nominal $\\beta$', 'results/runs_local/supp3/adr0051_supp2/truth_trials_v2.csv'),
    ('셀 A F · β 0.35 · 격리', 'Isolated, $\\beta = 0.35$', 'paper/ijcas_r1/analysis/supp3/supp3_f_truth_trials.csv'),
    ('셀 A U · β 0.35 · 통합', 'Integrated, $\\beta = 0.35$', 'paper/ijcas_r1/analysis/supp3/supp3_u_truth_trials.csv'),
    ('셀 C · 신뢰도 1 사용자 쪽 · 명목 β', 'Confident toward user, nominal $\\beta$', 'results/runs_local/supp4/supp4_conf_user_c1/truth_trials.csv'),
    ('셀 C′ · 신뢰도 1 사용자 쪽 · β 0.35', 'Confident toward user, $\\beta = 0.35$', 'results/runs_local/supp4/supp4_conf_user_b035_c1/truth_trials.csv'),
    ('셀 C3 · 휠체어 지시 대상 · 명목 β', 'Wheelchair as referent, nominal $\\beta$', 'results/runs_local/supp4/supp9_user_object/truth_trials.csv'),
    ('실험 B · 통합 스택 B0–B4 · 명목 β', 'Integrated stack, B1a--B4, nominal $\\beta$', 'results/runs_local/supp5/supp5_gt_compare/truth_trials.csv'),
    ('셀 D · 기압계 고도 · 사용자 정지 · 명목 β', 'Barometer as height source, nominal $\\beta$', 'results/runs_local/supp6/supp6_f/truth_trials.csv'),
    ('셀 E · 신뢰도 출처 비교 · B4 · 명목 β', 'Confidence sources, B4, nominal $\\beta$', 'results/runs_local/supp7/supp7_conf_ablation/truth_trials.csv'),
    ('셀 G1 · 먼 관측 지점 · 명목 β', 'Farther viewpoint, nominal $\\beta$', 'results/runs_local/supp8/supp8_g1/truth_trials.csv'),
    ('셀 G23 · 중간 고정 마진 · 머그컵 · 두 의자 · 명목 β', 'Intermediate fixed margins, mug and two-chair, nominal $\\beta$', 'results/runs_local/supp8/supp8_g23/truth_trials.csv'),
    ('셀 H · 보류 장면 · β 0.35 · r_max 1.5', 'Held-out scenes, $\\beta = 0.35$', 'results/runs_local/supp10/supp10_h/truth_trials.csv'),
    ('셀 L · 격리 · β 0.35 · 티어 0 고도 한계 · 사용자 정지', 'Isolated, altitude limit, $\\beta = 0.35$', 'paper/ijcas_r1/analysis/supp12/L/truth_trials_none.csv'),
    ('셀 L · 격리 · β 0.35 · 티어 0 고도 한계 · 접근 0.1 m/s', 'Isolated, altitude limit, approaching user, $\\beta = 0.35$', 'paper/ijcas_r1/analysis/supp12/L/truth_trials_A10.csv'),
]
f = A.f


def counts(rows):
    rows = [r for r in rows if r.get('baseline', '').lower() != 'b0']   # 필터 없는 기준선은 따름정리 대상 아님
    band = [r for r in rows if (f(r.get('band_n')) or 0) > 0]
    def c(rs, pred):
        return sum(1 for r in rs if pred(r)), len(rs)
    meas = [r for r in band if r['_eps'] is not None and r['_e'] is not None and r['_ar'] is not None]   # ESM 참값 표와 같이 ε 를 잰 시행
    h1 = c(meas, lambda r: r['_eps'] < A.R_MIN)
    h4 = c(band, lambda r: r.get('band_track_uncovered') in ('0', 0))
    h5 = c(band, lambda r: r.get('h5_violations') in ('0', 0))
    h7 = c(meas, lambda r: r['_e'] <= r['_ar'])
    h8 = c(meas, lambda r: r['_ab'] is not None and r['_e'] <= r['_ab'])
    h9 = c(rows, lambda r: (f(r.get('g_first_cmd')) or -1) >= 0)
    hold = [r for r in band if r['_e'] is not None and r['_ar'] is not None and r['_ab'] is not None
            and r['_e'] <= min(r['_ar'], r['_ab'])]
    cm = [r for r in hold if r['_dt'] is not None and r['_bound'] is not None]
    concl = (sum(1 for r in cm if r['_dt'] >= r['_bound']), len(cm))
    below = c(rows, lambda r: r['_dt'] is not None and r['_dt'] < A.R_MIN)
    return len(rows), len(band), h1, h4, h5, h7, h8, h9, len(hold), concl, below


def fr(t):
    return f'{t[0]}/{t[1]}' if t[1] else '--'


def main():
    md = ['# 실험별 따름정리 5 가정 성립 수 (자동 생성 `assumption_table.py`, 원고 미반영)', '',
          '필터 있는 기준선만(B0 제외). 띠 = 집행 경계 위 0.15 m 안. H4 · H5 의 분모는 띠에 들어간 시행, H1 · H7 · H8 의 분모는 그 가운데 ε 를 잰 시행(ESM 참값 표와 같은 정의).', '',
          '| 셀 | 시행 | 띠 진입 | H1 | H4 | H5 | H7 후퇴 | H8 버퍼 | H9 | H7 · H8 성립 | 그 시행 결론 | 참값 r_min 침범 |',
          '|---|---|---|---|---|---|---|---|---|---|---|---|']
    tex = []
    for ko, en, p in CELLS:
        path = ROOT / p
        if not path.is_file():
            md.append(f'| {ko} | 파일 없음 `{p}` |')
            continue
        n, nb, h1, h4, h5, h7, h8, h9, nh, concl, below = counts(A.load(path))
        md.append(f'| {ko} | {n} | {nb} | {fr(h1)} | {fr(h4)} | {fr(h5)} | {fr(h7)} | {fr(h8)} | {fr(h9)} | {nh} | {fr(concl)} | {fr(below)} |')
        tex.append(f'{en} & {n} & {nb} & {fr(h1)} & {fr(h4)} & {fr(h5)} & {fr(h7)} & {fr(h8)} & {fr(h9)} & {nh} & {fr(concl)} & {fr(below)} \\\\')
    md += ['', '## LaTeX 줄(ESM 표 초안)', '', '```latex'] + tex + ['```', '',
           '- 첫 참값 셀(하한 검증)은 사용자 접근 0.05 · 0.10 m/s 시행을 포함하므로 H2(사용자 속력)는 수준별로 다르다(이 표에서는 따로 세지 않음).']
    (HERE / 'assumption_table.md').write_text('\n'.join(md) + '\n', encoding='utf-8')
    print('\n'.join(md[:4 + len(CELLS) + 2]))


if __name__ == '__main__':
    main()
