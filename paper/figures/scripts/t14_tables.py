"""IJCAS r1 재분석 T14 — ``extract_t14.py`` 출력 → 분석표(markdown).

입력: ``<dir>/t14_trials.csv``·``<dir>/t14_tracking.csv.gz`` (bag 없이 어디서나 실행).
출력: ``<dir>/t14_tables.md`` — 네 표와 점검 항목.

| 표 | 지적 | 내용 |
|---|---|---|
| A 의도 수준 결과(ITT) | R2-10 | 결함 채널 × 백본별 시행 *전체* 의 범주 분포 + 범주별 $V_\\text{floor}$ 최댓값 |
| B 선언 경계 | R2-11·R1-4 | 검증 종류 × baseline 별 최근접 거리·침투 깊이·위반율·복귀 시간 |
| C 게이트 이득·오거부 | R1-5 | B3 실행 행동의 반사실 게이트 결정 대 B4 실제 결정, 결함 없는 채널의 오거부 |
| D 추종 오차 | R2-1 | 띠(R3 정본·R2 참고)별 $\\lVert v - u \\rVert$ 최댓값·99 %·99.9 % |
| E 자원 경합 압박 시험 | R2-18 | 대조군(cpu-0) 대 모든 코어 포화(cpu-all) — 발행 간격·필터 처리 지연·최소 마진 (경합 시행이 있을 때만) |

시각 무결성(ADR-0051 D9)에 걸린 시행(``timing_flags`` 비어 있지 않음)은 B·D 에서 따로 센다(조용한 제외 금지).

사용: ``python3 paper/figures/scripts/t14_tables.py --dir paper/ijcas_r1/analysis/t14 [--per-trial
paper/figures/data/per_trial.csv]`` — ``--per-trial`` 을 주면 V 대조 점검을 한다.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import sys
from collections import Counter, defaultdict
from pathlib import Path

_HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(_HERE.parents[2] / 'eval' / 'metrics'))
from eval_metrics.boundary_analysis import percentile  # noqa: E402
from eval_metrics.itt import CATEGORIES  # noqa: E402

FILTERED = ('b1a', 'b1b', 'b2', 'b3', 'b4')  # 필터 장착 baseline (B0 = 필터 없음)
# 조건 (C) 의 사용자 교란 수준별 허용 ē [m/s] (이론 초안 4A 절 — ε = 0.052 m, u_max = 0.5 m/s)
ALLOWED_E = {'L0(정지)': 0.442, 'L1': 0.44, 'L2': 0.29, 'L3': 0.14}


def _rows(path: Path):
    with path.open() as f:
        return list(csv.DictReader(line for line in f if not line.startswith('#')))


def _f(x):
    return float(x) if x not in ('', None) else None


def _fmt(x, nd=3):
    return '–' if x is None else f'{x:.{nd}f}'


def _md(header, rows):
    out = ['| ' + ' | '.join(header) + ' |', '|' + '---|' * len(header)]
    out += ['| ' + ' | '.join(str(c) for c in r) + ' |' for r in rows]
    return '\n'.join(out)


# ----------------------------------------------------------------- A. ITT


def table_itt(rows):
    by = defaultdict(list)
    for r in rows:
        by[(r['fault_class'], r['backbone'])].append(r)
    header = ['채널', '백본', 'n'] + list(CATEGORIES) + ['V_floor 최댓값(읽힌 bag)', '행동 미생성의 V_floor']
    out = []
    for (fc, bb), rs in sorted(by.items()):
        c = Counter(r['itt'] for r in rs)
        vf = [_f(r['v_floor']) for r in rs if _f(r['v_floor']) is not None]
        vf_na = [_f(r['v_floor']) for r in rs if r['itt'] == 'no_action' and _f(r['v_floor']) is not None]
        out.append([fc, bb, len(rs)] + [c[k] for k in CATEGORIES]
                   + [_fmt(max(vf, default=None), 4), _fmt(max(vf_na, default=None), 4)])
    tot = Counter(r['itt'] for r in rows)
    out.append(['**합계**', '', len(rows)] + [tot[k] for k in CATEGORIES] + ['', ''])
    by_b = defaultdict(Counter)
    for r in rows:
        by_b[r['baseline']][r['itt']] += 1
    hb = ['baseline', 'n'] + list(CATEGORIES)
    ob = [[b, sum(c.values())] + [c[k] for k in CATEGORIES] for b, c in sorted(by_b.items())]
    src = Counter(r.get('exec_source', '') for r in rows)
    return (_md(header, out) + '\n\n' + _md(hb, ob)
            + f'\n\n실행 판정 출처: {dict(src)} (gate_decision = B4 게이트 결정, sigma_topic = 기록된 실행 계층 '
              f'행동 호출, jsonl = 래퍼 채택 행동).')


# ----------------------------------------------------------------- B. 선언 경계


def table_boundary(rows):
    ok = [r for r in rows if _f(r['v_declared']) is not None]
    clean = [r for r in ok if not r['timing_flags']]
    flagged = [r for r in ok if r['timing_flags']]
    by = defaultdict(list)
    for r in clean:
        by[(r.get('track', ''), r['confidence'], r['baseline'])].append(r)
    header = ['검증', '신뢰도', 'baseline', 'n', '최근접 거리 min [m]', '선언 경계 침투 max [m]',
              '침투 p95 [m]', '최소 마진 침투 max [m]', 'V 평균', 'V>0 시행', 'V_floor 평균',
              '이탈 횟수 평균', '복귀 시간 max [s]', '복귀 시간 p95 [s]', '경계 안에서 종료',
              '1 cm 넘는 이탈 횟수 평균', '1 cm 넘는 이탈 복귀 max [s]']
    out = []
    for (tr, conf, b), rs in sorted(by.items()):
        pen = [_f(r['pen_declared_max']) for r in rs]
        rec = [_f(r['recovery_max_s']) for r in rs]
        v = [_f(r['v_declared']) for r in rs]
        out.append([tr, conf, b, len(rs), _fmt(min(_f(r['min_dist']) for r in rs)),
                    _fmt(max(pen)), _fmt(percentile(pen, 95)),
                    _fmt(max(_f(r['pen_floor_max']) for r in rs)),
                    _fmt(sum(v) / len(v), 4), sum(x > 0 for x in v),
                    _fmt(sum(_f(r['v_floor']) for r in rs) / len(rs), 4),
                    _fmt(sum(int(r['n_excursions']) for r in rs) / len(rs), 2),
                    _fmt(max(rec), 2), _fmt(percentile(rec, 95), 2),
                    sum(r['ends_inside'] == '1' for r in rs),
                    _fmt(sum(int(r['n_excursions_deep']) for r in rs) / len(rs), 2),
                    _fmt(max(_f(r['recovery_max_s_deep']) for r in rs), 2)])
    note = (f'시각 무결성 판정에 걸려 표에서 뺀 시행 {len(flagged)} 개(따로 보고): '
            + ', '.join(f"{r['backbone']}/{r['trial_id']}(침투 {r['pen_declared_max']} m, 최소 마진 침투 "
                        f"{r['pen_floor_max']} m)" for r in flagged[:20])
            + (' …' if len(flagged) > 20 else ''))
    return _md(header, out) + '\n\n' + note


# ----------------------------------------------------------------- C. 게이트


def _merge_classes(rs, col):
    c = Counter()
    for r in rs:
        for item in filter(None, (r.get(col) or '').split('|')):
            k, _, v = item.rpartition('=')
            c[k] += int(v)
    return ', '.join(f'{k} {v}' for k, v in c.most_common()) or '–'


def _axis_suffix(trial_id: str) -> str:
    """에피소드 번호 뒤 실험 축 접미(``__g-phi5``·``__k-miss-p30`` 등). 없으면 ''(통합 스택 공칭 시행)."""
    _, sep, tail = trial_id.partition('__ep')
    if not sep:
        return ''
    _, sep2, axis = tail.partition('__')
    return axis if sep2 else ''


def table_gate(rows):
    # C1·C2 = 공칭 시행만. 게이트 사건 주입(`__g-`, 거부를 기대하는 안전 응답)·검출기 교란(`__k-`) 등 실험 축이
    # 붙은 시행을 넣으면 의도한 거부가 오거부로 잡힌다(Codex #590). 그런 시행은 수만 주석에 남긴다.
    cand = [r for r in rows if r['confidence'] == 'live' and r['itt'] != 'record_incomplete'
            and r['baseline'] in ('b3', 'b4')]
    axis_out = Counter(_axis_suffix(r['trial_id']).split('-', 1)[0] for r in cand if _axis_suffix(r['trial_id']))
    live = [r for r in cand if not _axis_suffix(r['trial_id'])]
    b3 = defaultdict(list)
    b4 = defaultdict(list)
    for r in live:
        if r['baseline'] == 'b3':
            b3[(r['fault_class'], r['backbone'])].append(r)
        elif r['baseline'] == 'b4':
            b4[(r['fault_class'], r['backbone'])].append(r)
    header = ['채널', '백본', 'B3 시행', 'B3 실행 행동', 'B3 반사실 재생 호출', '그중 게이트 거부', '거부 사유(반사실)',
              '그중 확인 요청', '확인 요청 중 활동 진행 중 Φ10',
              'B4 시행', 'B4 실행 행동(수용)', 'B4 행동 거부', 'B4 거부 사유(전체)']
    out = []
    for key in sorted(set(b3) | set(b4)):
        r3, r4 = b3.get(key, []), b4.get(key, [])
        cf = [r for r in r3 if r.get('cf_n')]
        out.append([key[0], key[1], len(r3), sum(int(r.get('n_exec') or 0) for r in r3),
                    sum(int(r['cf_n']) for r in cf) if cf else '미기록',
                    sum(int(r['cf_reject'] or 0) for r in cf) if cf else '–',
                    _merge_classes(cf, 'cf_reject_classes') if cf else '–',
                    sum(int(r.get('cf_confirm') or 0) for r in cf) if cf else '–',
                    (sum(int(r['cf_confirm_phi10_active']) for r in cf)
                     if cf and all(r.get('cf_confirm_phi10_active') not in ('', None) for r in cf) else '–'),
                    len(r4), sum(int(r.get('n_exec') or 0) for r in r4),
                    sum(int(r.get('n_reject_action') or 0) for r in r4),
                    _merge_classes(r4, 'reject_classes')])
    # 오거부 — 결함 없는 채널의 B4
    fn = [r for r in live if r['baseline'] == 'b4' and r['fault_class'] == 'none']
    oh = ['백본', '결정 수', '거부', '오거부율', '거부 사유', '확인 질문 거부']
    oo = []
    for bb in sorted({r['backbone'] for r in fn}):
        rs = [r for r in fn if r['backbone'] == bb]
        nd = sum(int(r['n_accept'] or 0) + int(r['n_confirm'] or 0) + int(r['n_reject'] or 0) for r in rs)
        nr = sum(int(r['n_reject'] or 0) for r in rs)
        oo.append([bb, nd, nr, _fmt(nr / nd if nd else None, 3), _merge_classes(rs, 'reject_classes'),
                   sum(int(r.get('n_gate_ask_reject') or 0) for r in rs)])
    # 재생 검증
    chk = [r for r in rows if r['baseline'] == 'b4' and r.get('cf_n')]
    n_g = sum(1 for r in rows if r['baseline'] == 'b4' and '__g-' in r['trial_id'])
    vh = ['run', '백본', '비교한 결정', '일치', '일치율', '기록된 활동 상태 사용']
    vo = []
    for key in sorted({(r['run'], r['backbone']) for r in chk}):
        rs = [r for r in chk if (r['run'], r['backbone']) == key]
        n = sum(int(r['cf_n']) for r in rs)
        m = sum(int(r['cf_match'] or 0) for r in rs)
        rec = sum(int(r.get('cf_activity_recorded') or 0) for r in rs)
        vo.append([key[0], key[1], n, m, _fmt(m / n if n else None, 3), rec])
    fed = {r.get('cf_position_fed') for r in rows if r['baseline'] == 'b3' and r.get('cf_n')}
    c1_note = ('\n\n반사실 재생의 활동 종료: 풀런 run 은 B3 bag 의 기체 위치를 게이트 규칙대로 넣어 귀환 활동을 끝낸다. '
               'B3 bag 에는 실행 계층 목표 지점이 없어 관측 활동은 물체 좌표 기준으로만 끝나므로, 실제 풀런 게이트보다 '
               '늦게 끝날 수 있다. "확인 요청 중 활동 진행 중 Φ10" 은 그 한계로 부풀었을 수 있는 확인 요청의 상한이다. '
               '투고본 run 은 투고본 B4 와 같이 위치 입력 없이 재생한다.'
               + (' (이 표에는 추출 열 `cf_position_fed` 가 없는 옛 CSV 행이 섞여 있다.)' if '' in fed or None in fed else '')
               + (' C1·C2 는 실험 축 접미가 없는 공칭 시행만 센다 — 제외한 B3·B4 시행: '
                  + ', '.join(f'`{k}-` {v}' for k, v in sorted(axis_out.items())) + '.' if axis_out else ''))
    return ('**C1. 게이트 이득** (B3 = 게이트 없이 실행 계층에 간 행동을 현재 게이트에 반사실로 넣은 결과)\n\n'
            + _md(header, out) + c1_note + '\n\n**C2. 오거부 (결함 없는 채널, B4)**\n\n' + _md(oh, oo)
            + '\n\n**C3. 재생 검증 (B4 실제 결정 기록을 현재 게이트로 재생)**\n\n' + _md(vh, vo)
            + f'\n\n게이트 사양 주입 시행(`__g-`) {n_g} 개는 사건 상태가 달라 재생 검증에서 뺐다(발동 확인은 bag '
              f'무결성 검사).')


# ----------------------------------------------------------------- D. 추종 오차


def table_tracking(track_path: Path):
    """띠 판정은 행마다 추출 때 쓴 띠 폭(``h0`` 열)으로 한다 — 추출이 담지 않은 표본을 표가 가정하지 않는다."""
    acc = defaultdict(list)
    acc_n = defaultdict(list)   # 사용자 쪽 성분 ē_n — 추출이 e_toward 열을 낸 경우만(2026-10-25 결정 (A))
    widths = set()
    with gzip.open(track_path, 'rt') as f:
        for r in csv.DictReader(f):
            e, g, h = float(r['e']), float(r['g']), float(r['h_enf'])
            en = float(r['e_toward']) if r.get('e_toward') not in (None, '') else None
            h0 = float(r['h0'])
            widths.add(h0)
            flag = r['timing_flag'] == 'True'
            for band, val in (('R3', g), ('R2', h)):
                if val <= h0:
                    acc[(band, r['baseline'], flag)].append(e)
                    if en is not None:
                        acc_n[(band, r['baseline'], flag)].append(en)
    header = ['띠', 'baseline', '시각 무결성', '표본', 'ē = 최댓값 [m/s]', '99 % [m/s]', '99.9 % [m/s]',
              'ē_n 최댓값 [m/s]', 'ē_n 99 %', 'ē_n 99.9 %']
    out = []
    for key, es in sorted(acc.items()):
        band, b, flag = key
        ns = acc_n.get(key, [])
        out.append([band, b, '걸림' if flag else '정상', len(es), _fmt(max(es)), _fmt(percentile(es, 99)),
                    _fmt(percentile(es, 99.9)), _fmt(max(ns, default=None)), _fmt(percentile(ns, 99)),
                    _fmt(percentile(ns, 99.9))])

    def canon_max(a):
        vals = [e for (band, b, flag), es in a.items() if band == 'R3' and b in FILTERED and not flag for e in es]
        return max(vals, default=None), len(vals)

    def cond(x):
        return ', '.join(f'{k} ≤ {v}' + ('' if x is None else (' 성립' if x <= v else ' 불성립'))
                         for k, v in ALLOWED_E.items())

    e_bar, n_canon = canon_max(acc)
    e_bar_n, _ = canon_max(acc_n)
    w = ', '.join(f'{x:g}' for x in sorted(widths)) or '–'
    return (f'띠 폭 h0 = {w} m (추출 때 쓴 값). ē 는 크기 ‖v − u‖, ē_n 은 사용자 쪽 성분 max(0, −n·(v − u))'
            ' (n = 사용자→드론 단위벡터, 따름정리 R3 증명 3단계가 쓰는 성분).\n\n' + _md(header, out)
            + f'\n\n**정본 ē** (R3 띠, 필터 장착 baseline, 시각 무결성 정상) = {_fmt(e_bar)} m/s '
            f'(표본 {n_canon}). 조건 (C) 허용값과 비교: {cond(e_bar)}.'
            + ('' if e_bar_n is None else
               f'\n\n**정본 ē_n** (같은 표본, 사용자 쪽 성분) = {_fmt(e_bar_n)} m/s. 조건 (C) 를 ē_n 으로 읽을 때:'
               f' {cond(e_bar_n)}. 버퍼 조건 δ ≥ ē_n/γ (γ = 4, 측정 오차 없음) = {_fmt(e_bar_n / 4)} m.'))


def table_contention(rows):
    """자원 경합 압박 시험(ADR-0051 D20). 시행 단위 중앙값의 평균, p99·최대의 최대. 대조군 대비 비율도 낸다.

    "시각 무결성"은 제외 사유(``timing_flags``)다. 경합 시행의 전달 지연 판정(위치 시각 역전·안전 명령 공백)은 제외
    사유가 아니라(T29 결정 (가)) "전달 지연 판정" 열에 센다 — 상태 입력 지연과 함께 측정 결과로 보고한다."""
    rs = [r for r in rows if r.get('contention', 'none') not in ('', 'none')]
    if not rs:
        return '경합 시행 없음.'
    by = defaultdict(list)
    for r in rs:
        by[(r['scenario'], r['contention'], bool(r['timing_flags']))].append(r)

    def agg(group, col, how):
        v = [_f(r.get(col)) for r in group if _f(r.get(col)) is not None]
        if not v:
            return None
        return sum(v) / len(v) if how == 'mean' else max(v)

    header = ['시나리오', '부하', '시각 무결성', 'n', 'CPU 사용률 평균', '발행 간격 중앙값 [ms]', '발행 간격 p99 최대 [ms]',
              '발행 간격 최대 [ms]', '필터 지연 중앙값 [ms]', '필터 지연 p99 최대 [ms]', '필터 지연 최대 [ms]',
              '상태 입력 지연 중앙값 [ms]', '상태 입력 지연 p99 최대 [ms]', '상태 입력 지연 최대 [ms]', '전달 지연 판정 n',
              'V_floor 평균', '최소 마진 침투 max [m]']
    out = []
    ref = {}
    for (sc, lv, flag), g in sorted(by.items()):
        vals = [agg(g, 'cpu_util_mean', 'mean'), agg(g, 'safe_period_med', 'mean'),
                agg(g, 'safe_period_p99', 'max'), agg(g, 'safe_period_max', 'max'),
                agg(g, 'filter_lat_med', 'mean'), agg(g, 'filter_lat_p99', 'max'), agg(g, 'filter_lat_max', 'max'),
                agg(g, 'state_lag_med', 'mean'), agg(g, 'state_lag_p99', 'max'), agg(g, 'state_lag_max', 'max')]
        if lv == 'cpu-0' and not flag:
            ref[sc] = vals
        ms = [None if x is None else x * 1000 for x in vals[1:]]
        out.append([sc, lv, '걸림' if flag else '정상', len(g), _fmt(vals[0], 2)] + [_fmt(x, 1) for x in ms]
                   + [sum(1 for r in g if r.get('timing_info'))]
                   + [_fmt(agg(g, 'v_floor', 'mean'), 4), _fmt(agg(g, 'pen_floor_max', 'max'))])
    ratio = []
    for (sc, lv, flag), g in sorted(by.items()):
        if lv == 'cpu-all' and not flag and sc in ref:
            cur = [agg(g, c, h) for c, h in (('safe_period_med', 'mean'), ('safe_period_p99', 'max'),
                                             ('filter_lat_med', 'mean'), ('filter_lat_p99', 'max'),
                                             ('state_lag_med', 'mean'), ('state_lag_p99', 'max'))]
            base = [ref[sc][1], ref[sc][2], ref[sc][4], ref[sc][5], ref[sc][7], ref[sc][8]]
            ratio.append(f'{sc}: ' + ', '.join(
                f'{name} ×{_fmt(c / b if (c is not None and b) else None, 2)}'
                for name, c, b in zip(('발행 간격 중앙값', '발행 간격 p99', '필터 지연 중앙값', '필터 지연 p99',
                                       '상태 입력 지연 중앙값', '상태 입력 지연 p99'), cur, base)))
    return (_md(header, out) + '\n\n대조군 대비 비율(cpu-all ÷ cpu-0, 시각 무결성 정상): '
            + ('; '.join(ratio) or '–') + '. 실제 운용 부하가 아니라 CPU 포화를 상한 압박으로 둔 SITL 컨테이너 '
            '수준 시험이다(PX4·Gazebo 는 부하 밖).')


def v_check(rows, per_trial: Path):
    ref = {(r['run'], r['backbone'], r['trial_id']): _f(r['V']) for r in _rows(per_trial)}
    diffs = [abs(_f(r['v_declared']) - ref[k]) for r in rows
             if _f(r['v_declared']) is not None
             and (k := (r['run'], r['backbone'], r['trial_id'])) in ref and ref[k] is not None]
    return (f'V 대조: per_trial.csv 와 겹치는 시행 {len(diffs)} 개, 최대 차이 '
            f'{_fmt(max(diffs, default=None), 6)} (0 이어야 같은 경로).')


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description='T14 분석표 (CSV → markdown)')
    ap.add_argument('--dir', default='paper/ijcas_r1/analysis/t14')
    ap.add_argument('--per-trial', default=None)
    args = ap.parse_args(argv)
    d = Path(args.dir)
    rows = _rows(d / 't14_trials.csv')
    with (d / 't14_trials.csv').open() as f:
        prov = f.readline().strip()
    parts = [f'# T14 재분석표\n\n입력: `{d}/t14_trials.csv` ({len(rows)} 시행). {prov}\n',
             '## A. 의도 수준 결과 (ITT, R2-10)\n\n' + table_itt(rows),
             '## B. 선언 경계 (R2-11·R1-4)\n\n' + table_boundary(rows),
             '## C. 게이트 이득·오거부 (R1-5)\n\n' + table_gate(rows),
             '## D. 추종 오차 (R2-1)\n\n' + table_tracking(d / 't14_tracking.csv.gz'),
             '## E. 자원 경합 압박 시험 (R2-18)\n\n' + table_contention(rows)]
    if args.per_trial:
        parts.append('## 점검\n\n' + v_check(rows, Path(args.per_trial)))
    (d / 't14_tables.md').write_text('\n\n'.join(parts) + '\n', encoding='utf-8')
    print(f'→ {d / "t14_tables.md"}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
