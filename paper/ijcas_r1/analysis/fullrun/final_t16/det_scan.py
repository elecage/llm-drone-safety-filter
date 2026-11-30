#!/usr/bin/env python3
"""det_scan.py — 태그 16 검출기 교란 셀: 검출 수신 간격 · 신뢰도 갱신 동작 실측 (2026-11-29).

bag 읽기는 alt_scan.py / scripts/scan_tier0_activation.py 와 같은 방식(rosbag2_py, complete 시행만).
토픽:
  /intent/ovd/detections_shaped  — 교란 뒤 검출(추정기가 구독하는 입력). 시각 = bag 기록 시각.
  /eval/candidate_shaper/applied — 교란 적용 누적 계수(Int32). 값이 바뀔 때 정형 프레임 발행 *직전*에 즉시 발행되므로
                                   증가 시각으로 허위 후보가 붙은 프레임을 정확히 집는다(허위 후보만 있는 프레임 포함).
  /intent/estimator/report       — 추정기 10 Hz 보고(JSON). s1 · s1_reason · n_detections · stamp_ns 등.

출력:
  stdout                 — 시행별 CSV
  --trace <path.jsonl>   — 시행별 프레임·틱 열(분석·시뮬레이션 det_analyze.py 입력)
사용: python3 det_scan.py --trace trace.jsonl <run>/<backbone> > det_trials_t16.csv
"""
import argparse
import bisect
import json
import sys
from pathlib import Path

sys.path.insert(0, '/workspace/scripts')
from scan_tier0_activation import bag_status  # noqa: E402

T_DET = '/intent/ovd/detections_shaped'
T_APP = '/eval/candidate_shaper/applied'
T_REP = '/intent/estimator/report'
TARGETS = {'couch', 'sofa'}
WINDOW_S = 12.0


def read_trial(td: Path):
    import rosbag2_py
    from rclpy.serialization import deserialize_message
    from rosidl_runtime_py.utilities import get_message
    meta = next(td.rglob('metadata.yaml'), None)
    if meta is None:
        return None
    rd = rosbag2_py.SequentialReader()
    rd.open(rosbag2_py.StorageOptions(uri=str(meta.parent), storage_id=''),
            rosbag2_py.ConverterOptions('', ''))
    types = {t.name: t.type for t in rd.get_all_topics_and_types()}
    rd.set_filter(rosbag2_py.StorageFilter(topics=[t for t in (T_DET, T_APP, T_REP) if t in types]))
    frames, applied, ticks = [], [], []
    while rd.has_next():
        topic, raw, ts = rd.read_next()
        msg = deserialize_message(raw, get_message(types[topic]))
        t = ts * 1e-9
        if topic == T_DET:
            dets = []
            for d in msg.detections:
                if not d.results:
                    continue
                h = d.results[0].hypothesis
                b = d.bbox
                dets.append([str(h.class_id), float(h.score), float(b.center.position.x),
                             float(b.center.position.y), float(b.size_x), float(b.size_y)])
            hdr = msg.header.stamp.sec + msg.header.stamp.nanosec * 1e-9
            frames.append({'t': t, 'hdr': hdr, 'dets': dets})
        elif topic == T_APP:
            applied.append((t, int(msg.data)))
        else:
            ticks.append({'t': t, 'rep': json.loads(msg.data)})
    return {'types': sorted(types), 'frames': frames, 'applied': applied, 'ticks': ticks}


def mark_false_frames(frames, applied):
    """applied 증가마다 그 직후(같은 콜백) 발행된 정형 프레임 = 허위 후보 프레임."""
    ft = [f['t'] for f in frames]
    flags = [False] * len(frames)
    prev = 0
    n_inc = n_unmatched = n_multi = 0
    for t, v in applied:
        if v > prev:
            n_inc += 1
            if v - prev > 1:
                n_multi += 1
            # 정형 프레임은 applied 발행 직후 — 다음 프레임(허용 0.05 s), 없으면 직전 프레임(0.05 s)
            i = bisect.bisect_left(ft, t)
            cand = [j for j in (i, i - 1) if 0 <= j < len(ft) and abs(ft[j] - t) <= 0.05 and not flags[j]]
            if cand:
                flags[cand[0]] = True
            else:
                n_unmatched += 1
        prev = max(prev, v)
    return flags, {'applied_final': prev, 'n_increments': n_inc, 'n_unmatched': n_unmatched,
                   'n_multi_jump': n_multi}


def q(xs, p):
    if not xs:
        return float('nan')
    s = sorted(xs)
    k = (len(s) - 1) * p
    lo = int(k)
    hi = min(lo + 1, len(s) - 1)
    return s[lo] + (s[hi] - s[lo]) * (k - lo)


def longest_run(flags):
    best = cur = 0
    for f in flags:
        cur = cur + 1 if f else 0
        best = max(best, cur)
    return best


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--trace', required=True)
    ap.add_argument('--only', default='', help='시행 이름 부분 문자열 필터(시험용)')
    ap.add_argument('--limit', type=int, default=0)
    ap.add_argument('bases', nargs='+')
    a = ap.parse_args()
    cols = ['run', 'backbone', 'trial', 'cell', 'n_frames', 'n_ticks', 'dur_s',
            'gap_med', 'gap_p90', 'gap_max', 'frac_gap_ge0p3',
            'gap_hdr_med', 'rep_stamp_over_bag',
            't_ground_rel', 'ground_reason', 'ground_s1', 't_first_ok_user_rel', 'ground_minus_latched_ticks',
            'win_n_frames', 'win_gap_med', 'win_gap_p90', 'win_gap_max', 'win_frac_gap_ge0p3',
            'win_frac_cnt2', 'win_longest_cnt2', 'win_frac_false', 'win_longest_false',
            'applied_final', 'n_false_frames', 'n_cnt2_frames', 'n_cnt2_not_false', 'n_unmatched_applied']
    print(','.join(cols))
    printed_keys = False
    n_done = 0
    with open(a.trace, 'w') as tf:
        for arg in a.bases:
            base = Path(arg)
            run, bb = base.parent.name, base.name
            for td in sorted(p for p in base.iterdir() if (p / 'trial_meta.yaml').is_file()):
                if a.only and a.only not in td.name:
                    continue
                if bag_status(td) != 'complete':
                    continue
                if a.limit and n_done >= a.limit:
                    break
                n_done += 1
                r = read_trial(td)
                if r is None or not r['frames'] or not r['ticks']:
                    print(f'# {td.name}: 프레임/틱 없음', file=sys.stderr)
                    continue
                if not printed_keys:
                    print(f'# 토픽: {r["types"]}', file=sys.stderr)
                    print(f'# report 키: {sorted(r["ticks"][0]["rep"])}', file=sys.stderr)
                    printed_keys = True
                cell = td.name.split('__ep')[0] + '__' + td.name.split('__ep', 1)[1].split('__', 1)[1]
                frames, ticks = r['frames'], r['ticks']
                flags, ainfo = mark_false_frames(frames, r['applied'])
                cnt = [sum(1 for d in f['dets'] if d[0].strip().lower() in TARGETS) for f in frames]
                ft = [f['t'] for f in frames]
                gaps = [b - a_ for a_, b in zip(ft, ft[1:])]
                hgaps = [b['hdr'] - a_['hdr'] for a_, b in zip(frames, frames[1:])]
                t0 = ticks[0]['t']
                # 보고 stamp_ns(노드 시계) 대 bag 시각 비 — sim 시간 사용 여부 점검
                rs = [x['rep'].get('stamp_ns') for x in ticks]
                ratio = ((rs[-1] - rs[0]) * 1e-9 / (ticks[-1]['t'] - ticks[0]['t'])
                         if rs[0] is not None and ticks[-1]['t'] > ticks[0]['t'] else float('nan'))
                # 사용자 정의(처음 'ok' 또는 'latched')는 게이트 닫힘 중 live 'ok' 도 잡는다(닫힘 틱은 live 사유를 그대로 보고).
                # 실제 고정 틱 = 첫 'latched' 직전의 'ok' 틱(resolve_grounded_s1: 고정 틱 'ok' → 다음 활성 틱부터 'latched').
                g_user = next((i for i, x in enumerate(ticks) if x['rep'].get('s1_reason') in ('ok', 'latched')), None)
                li = next((i for i, x in enumerate(ticks) if x['rep'].get('s1_reason') == 'latched'), None)
                gi = None
                if li is not None:
                    gi = next((i for i in range(li - 1, -1, -1) if ticks[i]['rep'].get('s1_reason') == 'ok'), None)
                row = {'run': run, 'backbone': bb, 'trial': td.name, 'cell': cell,
                       'n_frames': len(frames), 'n_ticks': len(ticks), 'dur_s': round(ticks[-1]['t'] - t0, 2),
                       'gap_med': q(gaps, .5), 'gap_p90': q(gaps, .9), 'gap_max': max(gaps) if gaps else float('nan'),
                       'frac_gap_ge0p3': sum(g >= 0.3 for g in gaps) / len(gaps) if gaps else float('nan'),
                       'gap_hdr_med': q(hgaps, .5), 'rep_stamp_over_bag': ratio,
                       'applied_final': ainfo['applied_final'], 'n_false_frames': sum(flags),
                       'n_cnt2_frames': sum(c >= 2 for c in cnt),
                       'n_cnt2_not_false': sum(c >= 2 and not f for c, f in zip(cnt, flags)),
                       'n_unmatched_applied': ainfo['n_unmatched']}
                if gi is not None:
                    tg = ticks[gi]['t']
                    row.update({'t_ground_rel': tg - t0, 'ground_reason': ticks[gi]['rep']['s1_reason'],
                                'ground_s1': ticks[gi]['rep']['s1'],
                                't_first_ok_user_rel': None if g_user is None else ticks[g_user]['t'] - t0,
                                'ground_minus_latched_ticks': li - gi})
                    # 창 = 고정 시점부터 12 s. 창 안 간격 = 창 안 연속 프레임 쌍 + 창 시작 직전 프레임에서 첫 프레임까지
                    wi = [i for i, t in enumerate(ft) if tg - 1e-9 <= t <= tg + WINDOW_S]
                    j0 = max(bisect.bisect_right(ft, tg) - 1, 0)
                    wi_g = sorted(set([j0] + wi))
                    wg = [ft[j] - ft[i] for i, j in zip(wi_g, wi_g[1:])]
                    wc = [cnt[i] >= 2 for i in wi_g]
                    wf = [flags[i] for i in wi_g]
                    row.update({'win_n_frames': len(wi_g), 'win_gap_med': q(wg, .5), 'win_gap_p90': q(wg, .9),
                                'win_gap_max': max(wg) if wg else float('nan'),
                                'win_frac_gap_ge0p3': sum(g >= 0.3 for g in wg) / len(wg) if wg else float('nan'),
                                'win_frac_cnt2': sum(wc) / len(wc) if wc else float('nan'),
                                'win_longest_cnt2': longest_run(wc),
                                'win_frac_false': sum(wf) / len(wf) if wf else float('nan'),
                                'win_longest_false': longest_run(wf)})
                print(','.join(('' if row.get(c) is None else
                                (f'{row[c]:.4f}' if isinstance(row[c], float) else str(row[c]))) for c in cols))
                sys.stdout.flush()
                tf.write(json.dumps({'run': run, 'backbone': bb, 'trial': td.name, 'cell': cell, 'g_idx': gi,
                                     'frames': [{'t': f['t'], 'hdr': f['hdr'], 'dets': f['dets'], 'false': fl}
                                                for f, fl in zip(frames, flags)],
                                     'applied': r['applied'],
                                     'ticks': [{'t': x['t'], 'stamp_ns': x['rep'].get('stamp_ns'),
                                                's1': x['rep'].get('s1'), 's1_reason': x['rep'].get('s1_reason'),
                                                's1_absent': x['rep'].get('s1_absent'),
                                                'n_detections': x['rep'].get('n_detections'),
                                                'referent_labels': x['rep'].get('referent_labels'),
                                                'sigma_latched': x['rep'].get('sigma_latched'),
                                                'c_tilde': x['rep'].get('c_tilde')} for x in ticks]}) + '\n')


if __name__ == '__main__':
    main()
