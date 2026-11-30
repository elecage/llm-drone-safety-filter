"""FALSE_LOW(허위 후보 확률 0.05 · 0.1) 시행별 촉발 경위 · 검출 간격 · 대상 보임 (ADR-0051 D35 추가 "보고", 2026-11-30).

사전 등록: 촉발 비율이 궤적 재생 예측 범위(0.05 → 0.59–0.71, 0.1 → 0.79–0.88) 밖이면 시행별 검출 수신 간격과 대상 보임
비율을 낸다. 두 확률 모두 범위 위로 나왔으므로(24/30 · 29/30) 이 표를 낸다.

입력:
  det_trials.csv — `fullrun/final_t16/det_scan.py` 를 run `adr0051_supp2_false_low/gemma-4-e4b` 에 돌린 시행별 표
  trace.jsonl    — 같은 실행의 --trace(프레임 · 틱 열, 커밋하지 않음 — 약 12 MB)
  per_trial.csv  — `extract_per_trial.py` 추출(c_grounded = 시행 신뢰도)
  t16_det.csv    — 태그 16 확률 0.3 대조(`final_t16/det_trials_t16.csv`)
정의:
  고정 틱 = 첫 'latched' 직전 'ok' 틱(det_scan 과 같음). 창 = 고정 시각부터 12 s(추정기 s1_freeze_window_s).
  즉시 촉발 = 고정 틱의 s1 < 1(고정 프레임에 허위 후보). 창 안 촉발 = 창 안의 활성 틱 s1 이 고정 값보다 낮아짐.
  대상 보임 = 창 안 프레임 가운데 참 지시 클래스(couch · sofa) 검출이 하나 이상인 비율 — 허위 프레임은 교란기가 붙인
  상자 하나를 빼고 센다. 허위 프레임 = det_scan 의 표지.

사용: python3 falselow_report.py det_trials.csv trace.jsonl per_trial.csv t16_det.csv > falselow_report.txt
"""
import csv
import json
import statistics as st
import sys
from collections import defaultdict

TARGETS = {'couch', 'sofa'}
WINDOW_S = 12.0


def load_csv(p):
    return list(csv.DictReader(l for l in open(p, encoding='utf-8') if not l.startswith('#')))


def fnum(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def summ(xs, fmt='%.3f'):
    xs = [x for x in xs if x is not None]
    if not xs:
        return 'n 0'
    return f'n {len(xs)} · 최소 {fmt % min(xs)} · 중앙 {fmt % st.median(xs)} · 최대 {fmt % max(xs)}'


def classify(tr):
    """(경위, 창 안 대상 보임 비율, 창 안 허위 프레임 수, 첫 낮아짐까지 s, 창 안 허위 · 참 대상 동시 프레임 수)."""
    ticks, frames, gi = tr['ticks'], tr['frames'], tr['g_idx']
    if gi is None:
        return '고정 없음', None, None, None, None
    tg, s_g = ticks[gi]['t'], ticks[gi]['s1']
    win = [f for f in frames if tg - 1e-9 <= f['t'] <= tg + WINDOW_S]
    # 허위 프레임에는 교란기가 지시 클래스 상자 하나를 붙이므로(목록 끝), 그 하나를 빼고 참 대상을 센다(Codex 리뷰 #640 P2).
    def n_true(f):
        return sum(d[0].strip().lower() in TARGETS for d in f['dets']) - (1 if f['false'] else 0)
    vis = sum(n_true(f) >= 1 for f in win) / len(win) if win else None
    nfalse = sum(f['false'] for f in win)
    # 허위 후보가 붙은 프레임에 참 대상 검출도 있어야 후보가 둘이 된다(허위 후보 하나만이면 후보는 하나).
    # det_scan 의 허위 표지는 교란기가 붙인 상자를 목록 끝에서 집으므로, 참 대상 = 지시 클래스 검출 2 개 이상.
    nboth = sum(f['false'] and n_true(f) >= 1 for f in win)
    if s_g is not None and s_g < 1.0 - 1e-9:
        return '즉시', vis, nfalse, 0.0, nboth
    for x in ticks[gi + 1:]:
        if x['t'] > tg + WINDOW_S:
            break
        if x.get('s1') is not None and x['s1'] < s_g - 1e-9:
            return '창 안', vis, nfalse, x['t'] - tg, nboth
    return '없음', vis, nfalse, None, nboth


def main() -> None:
    det = {r['trial']: r for r in load_csv(sys.argv[1])}
    traces = {}
    for line in open(sys.argv[2], encoding='utf-8'):
        d = json.loads(line)
        traces[d['trial']] = d
    per = {r['trial_id']: r for r in load_csv(sys.argv[3])}
    t16 = load_csv(sys.argv[4])
    by = defaultdict(list)
    for tid, r in det.items():
        prof = tid.rsplit('__k-', 1)[1]
        kind, vis, nfalse, dt, nboth = classify(traces[tid])
        c = fnum(per.get(tid, {}).get('c_grounded'))
        by[prof].append(dict(tid=tid, kind=kind, vis=vis, nfalse=nfalse, nboth=nboth, dt=dt, c=c,
                             gap_med=fnum(r['gap_med']), gap_max=fnum(r['gap_max']),
                             win_gap_med=fnum(r['win_gap_med']), win_frac_false=fnum(r['win_frac_false']),
                             n_false=fnum(r['n_false_frames'])))
    print('# FALSE_LOW 시행별 촉발 경위 · 검출 간격 · 대상 보임 (run adr0051_supp2_false_low, Gemma, 소파 장면 B2)')
    for prof in sorted(by):
        rows = by[prof]
        low = [x for x in rows if x['c'] is not None and x['c'] < 0.5]
        kinds = defaultdict(int)
        for x in rows:
            kinds[x['kind']] += 1
        print(f'\n[{prof}] 시행 {len(rows)} · 신뢰도 < 0.5 {len(low)} · 경위 ' +
              ' · '.join(f'{k} {v}' for k, v in sorted(kinds.items())))
        agree = sum((x['kind'] in ('즉시', '창 안')) == (x['c'] is not None and x['c'] < 0.5) for x in rows)
        print(f'  경위(즉시 · 창 안) ↔ 신뢰도 < 0.5 일치 {agree}/{len(rows)}')
        print(f'  검출 간격 중앙(시행별): {summ([x["gap_med"] for x in rows])} s · 최대: {summ([x["gap_max"] for x in rows])} s')
        print(f'  창 안 검출 간격 중앙: {summ([x["win_gap_med"] for x in rows])} s')
        print(f'  창 안 대상 보임 비율: {summ([x["vis"] for x in rows])}')
        print(f'  창 안 허위 프레임 수: {summ([x["nfalse"] for x in rows], "%.0f")} · 비율: '
              f'{summ([x["win_frac_false"] for x in rows])}')
        for k in ('즉시', '창 안', '없음'):
            g = [x['nboth'] for x in rows if x['kind'] == k]
            if g:
                print(f'  창 안 허위 · 참 대상 동시 프레임 수 — {k}: {summ(g, "%.0f")}')
        print(f'  창 안 촉발까지 시간: {summ([x["dt"] for x in rows if x["kind"] == "창 안"], "%.2f")} s')
        none = [x for x in rows if x['kind'] == '없음']
        if none:
            print('  촉발 없음 시행: ' + ', '.join(f'{x["tid"].split("__")[4]} 허위 {x["nfalse"]} · 보임 {x["vis"]:.2f} · c {x["c"]}'
                                              for x in none))
    q30 = [r for r in t16 if r['cell'].endswith('k-false-q30')]
    print(f'\n[대조: 태그 16 false-q30] 시행 {len(q30)} · 검출 간격 중앙: {summ([fnum(r["gap_med"]) for r in q30])} s · '
          f'창 안 간격 중앙: {summ([fnum(r["win_gap_med"]) for r in q30])} s · 창 안 허위 비율: '
          f'{summ([fnum(r["win_frac_false"]) for r in q30])}')


if __name__ == '__main__':
    main()
