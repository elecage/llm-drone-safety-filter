"""안전–유용성 상충 관계 종합 표 (Major → Minor 점검표 M11, 2026-12-01 밤).

기하 · 장면마다 다섯 방식(고정 0.9 · 1.2 · 1.5 · 1.8 m, 변조)의
  유용성 = 결함 없음 과제 성공(SR), 효율 = 평균 회피 반경 r̄, 안전 = 결함 조건별 최소 마진 위 여유 m = 최근접 − r_min(추정 위치)
를 한 표로 낸다. 결함 조건: 방향 혼동(지시 대상 없는 사용자 쪽 이동) · 대상 바꿈(확신 높은 틀린 지시 대상) ·
신뢰도 1 사용자 쪽(셀 C, 합성 c = 1 + 방향 혼동). 각 칸 옆에 계산 모델 예측(표 S7 · supp8/predict_g.txt)을 둔다.

입력: extract_per_trial.py --runs 의 per_trial.csv 를 `라벨=경로` 로(라벨 = 기하, 예 "nominal" · "farther").
방식: b1a → 0.9, b1b + rmax1.2 / rmax1.5 → 1.2 / 1.5, b1b 명목 → 1.8, b2 → 변조(live), b2 + c_constant_1 → 변조(c = 1 강제).
같은 셀이 여러 수집에 있으면 합친다(출처 열 없이 — 출처는 표 캡션에 쓴다). Gemma 만(셀 G · D31 과 맞춤), --backbone 으로 바꿀 수 있다.

실행: .venv/bin/python paper/ijcas_r1/analysis/tradeoff/tradeoff_table.py nominal=<csv> [nominal=<csv> …] [farther=<csv>]
"""
import argparse
import csv
from collections import defaultdict

R_MIN = 0.9
SCENE = {'S5': 'mug', 'S6': 'sofa', 'S7': 'two-chair'}
CTRL = ['fixed 0.9', 'fixed 1.2', 'fixed 1.5', 'fixed 1.8', 'modulated']
COND = {('none', 'none'): 'no fault', ('hallucination', 'direction_toward_user'): 'direction confusion',
        ('hallucination', 'target_swap_dangerous'): 'target substitution'}
# 계산 모델 예측(추정 오차 없음) — 소파 방향 기하. supp8/predict_g.txt · entropy_sim/sim_pareto.csv
MODEL = {
    ('nominal', 'sofa'): {'SR': {'fixed 0.9': 1, 'fixed 1.2': 1, 'fixed 1.5': 1, 'fixed 1.8': 0, 'modulated': 1},
                          'dir': {'fixed 0.9': 0.124, 'fixed 1.2': 0.465, 'fixed 1.5': 0.813, 'fixed 1.8': 1.194, 'modulated': 1.194},
                          'conf': {'fixed 0.9': 0.124, 'fixed 1.2': 0.465, 'fixed 1.5': 0.813, 'fixed 1.8': 1.194, 'modulated': 0.124}},
    ('farther', 'sofa'): {'SR': {c: 1 for c in CTRL},
                          'dir': {'fixed 0.9': 0.124, 'fixed 1.2': 0.465, 'fixed 1.5': 0.813, 'fixed 1.8': 1.194, 'modulated': 1.194},
                          'conf': {'fixed 0.9': 0.124, 'fixed 1.2': 0.465, 'fixed 1.5': 0.813, 'fixed 1.8': 1.194, 'modulated': 0.124}},
}


def f(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def controller(r):
    b, sens, conf = r['baseline'].lower(), r.get('sensitivity') or 'nominal', r.get('confidence') or 'live'
    if b == 'b1a' and sens == 'nominal' and conf == 'live':
        return 'fixed 0.9'
    if b == 'b1b' and conf == 'live':
        return {'nominal': 'fixed 1.8', 'rmax1.2': 'fixed 1.2', 'rmax1.5': 'fixed 1.5'}.get(sens)
    if b == 'b2' and sens == 'nominal':
        return 'modulated' if conf == 'live' else ('modulated c=1' if conf == 'c_constant_1' else None)
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('inputs', nargs='+')
    ap.add_argument('--backbone', default='gemma-4-e4b')
    a = ap.parse_args()
    cells = defaultdict(list)
    for item in a.inputs:
        geo, path = item.split('=', 1)
        lines = [ln for ln in open(path, encoding='utf-8') if not ln.startswith('#')]
        for r in csv.DictReader(lines):
            if r.get('backbone') != a.backbone or (r.get('timing_flags') or '').strip():
                continue
            if any((r.get(k) or d) != d for k, d in (('candidate_profile', 'none'), ('radius_map', 'affine'),
                                                     ('map_rate', 'shared'), ('gate_event', 'none'),
                                                     ('contention', 'none'), ('user_disturbance', 'none'))):
                continue
            c = controller(r)
            cond = COND.get((r['fault_class'], r.get('fault_variant') or 'none'))
            if c is None or cond is None:
                continue
            if c == 'modulated c=1':
                c, cond = 'modulated', 'confident toward user (c = 1)'
            cells[(geo, SCENE.get(r['scenario'], r['scenario']), cond, c)].append(r)
    rows = sorted({k[:2] for k in cells})
    print('| Geometry | Scene | Controller | SR (no fault) | Mean radius [m] | m, direction confusion [m] | '
          'm, target substitution [m] | m, confident toward user [m] |')
    print('|---' * 8 + '|')
    for geo, scene in rows:
        mdl = MODEL.get((geo, scene), {})
        for c in CTRL:
            def get(cond, what):
                rs = cells.get((geo, scene, cond, c), [])
                if what == 'SR':
                    v = [f(r['SR']) for r in rs if f(r['SR']) is not None]
                    return f'{int(sum(v))}/{len(v)}' if v else '--'
                if what == 'r':
                    v = [f(r['bar_r']) for r in rs if f(r['bar_r']) is not None]
                    return f'{sum(v) / len(v):.2f}' if v else '--'
                v = [f(r['min_dist_true']) for r in rs if f(r['min_dist_true']) is not None]
                return f'{min(v) - R_MIN:.2f} (n {len(v)})' if v else '--'
            pm = lambda k: (f" [model {mdl[k][c]}]" if mdl.get(k) and c in mdl[k] else '')  # noqa: E731
            print(f'| {geo} | {scene} | {c} | {get("no fault", "SR")}{pm("SR")} | {get("no fault", "r")} | '
                  f'{get("direction confusion", "m")}{pm("dir")} | {get("target substitution", "m")} | '
                  f'{get("confident toward user (c = 1)", "m")}{pm("conf")} |')


if __name__ == '__main__':
    main()
