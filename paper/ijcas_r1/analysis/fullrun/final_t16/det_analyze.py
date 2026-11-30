#!/usr/bin/env python3
"""det_analyze.py — det_scan.py 궤적(jsonl)으로 신뢰도 고정·낮아짐 경위 재구성 + 낮은 확률 촉발 비율 예측 (2026-11-29).

추정기 코드를 그대로 쓴다(intent_confidence.live_signals: compute_s1 · resolve_grounded_s1 · DetectionCandidate,
매개변수 = estimator_node 기본값 s1_freeze_window_s 12 · s1_min_persist_frames 3 · signal_timeout_s 1.0).

재생(replay):
  틱 = /intent/estimator/report 기록 시각. 틱마다 그 시각 이전 마지막 검출 프레임(bag 기록 시각 기준)을 캐시 값으로 본다.
  고정 틱 G = 첫 'latched' 직전의 'ok' 틱. G 뒤 활성 틱 = 보고 사유 'latched'(닫힘 틱은 live 사유를 보고하므로 'latched' 아님).
  now_ns = 보고 stamp_ns(노드 시계). 1.0 s 넘게 새 프레임이 없으면 stale(중립).
  가설 A: 매 틱 캐시 프레임으로 다시 계산(코드 그대로). 가설 B: 새 프레임이 온 틱만 계산(나머지 틱 중립).
  두 재생의 틱별 s1 을 보고 s1 과 비교해 어느 쪽이 실제 동작인지 판정한다.

예측(시뮬레이션):
  M1 궤적 기반 — 허위 후보 30 % 시행 60개의 실제 프레임 시각·틱 시각·활성 틱을 그대로 두고, 허위 상자를 뺀 원 검출(base)에
       detector_perturbation.perturb_detections 와 같은 규칙으로 확률 p 의 허위 상자를 새로 뽑아 붙인 뒤 위 재생 A 를 돌린다.
       허위 상자 = 각 applied 증가 직후 정형 프레임의 마지막 검출(perturb 가 목록 끝에 붙임). 시행당 R 회 반복.
       p = 0 은 섭동 없는 원 검출만의 자연 촉발(자연 중복 검출) 비율.
  M2 간격 재표본 — 창 12 s 를 창 안 실측 간격(풀링) 부트스트랩으로 채우고, 틱 10 Hz(위상 균일), 첫 틱 = 고정,
       프레임마다 대상 보임 확률 π(실측 창 안 원 검출 대상 보임 비율, 또는 1) 독립, 보일 때 허위 상자 확률 p → 낮은 프레임.
       낮은 프레임이 3틱 연속(중립 틱은 연속 유지, 깨끗한 'ok' 프레임은 리셋) 또는 고정 틱 프레임이 낮으면 촉발.
"""
import bisect
import csv
import json
import math
import random
import sys
from collections import Counter, defaultdict

from intent_confidence.live_signals import (DetectionCandidate, S1Result, compute_s1,
                                            resolve_grounded_s1)

FREEZE_NS = int(12.0 * 1e9)
PERSIST = 3
STALE_NS = int(1.0 * 1e9)
TARGETS = {'couch', 'sofa'}
W, H = 640.0, 480.0
EPS = 1e-9
STALE = S1Result(0.0, True, 'stale', 0, 0)


def cands(dets):
    return [DetectionCandidate(class_label=d[0], confidence=d[1], bbox=(d[2], d[3], d[4], d[5])) for d in dets]


def q(xs, p):
    if not xs:
        return float('nan')
    s = sorted(xs)
    k = (len(s) - 1) * p
    lo = int(k)
    hi = min(lo + 1, len(s) - 1)
    return s[lo] + (s[hi] - s[lo]) * (k - lo)


def replay(ticks, ft, lives, g, mode='A', active_of=None, ground_first_ok=False):
    """resolve_grounded_s1 재생. lives[j] = 프레임 j 의 S1Result. 반환: 틱별 결과·낮아짐 사건."""
    latch = None
    key = ('sofa',)
    out = {}
    events = []
    streak = []   # (틱, 프레임) — 진행 중 low streak
    prev_j = None
    grounded = False
    for i in range(g, len(ticks)):
        tk = ticks[i]
        j = bisect.bisect_right(ft, tk['t']) - 1
        now = tk['stamp_ns']
        if j < 0 or (now is not None and (tk['t'] - ft[j]) * 1e9 > STALE_NS):
            live = S1Result(0.0, True, 'stale', 0, 0)
        elif mode == 'B' and j == prev_j:
            live = S1Result(0.0, True, 'stale', 0, 0)   # 새 프레임 없는 틱 = 중립
        else:
            live = lives[j]
        prev_j = j
        active = (i == g) or (active_of[i] if active_of else ticks[i]['s1_reason'] == 'latched')
        if not grounded and ground_first_ok and i > g:
            active = True if (ticks[i]['s1_reason'] == 'latched') else False
        before = latch
        res, latch = resolve_grounded_s1(live, active, key if active else None, latch, now, FREEZE_NS, PERSIST)
        if latch is not None and not grounded:
            grounded = True
            out[i] = (res.s1, res.reason, j, 'ground')
            continue
        if grounded and active and before is not None:
            frozen = before[0]
            lower = (now < before[2]) and (not live.absent) and live.reason == 'ok' and live.s1 < frozen
            if lower:
                streak.append((i, j))
            elif (not live.absent) and live.reason == 'ok':
                streak = []
            if latch[0] < frozen - EPS:
                events.append({'tick': i, 'from': frozen, 'to': latch[0], 'streak': list(streak)})
                streak = []
        out[i] = (res.s1, res.reason, j, 'active' if active else 'inactive')
    return out, events


def false_box(rng, label):
    w = W * rng.uniform(0.08, 0.25)
    h = w * rng.uniform(0.6, 1.4)
    x1 = rng.uniform(0.0, max(W - w, 0.0))
    y1 = rng.uniform(0.0, max(H - h, 0.0))
    return [label, rng.uniform(0.3, 0.9), x1 + w / 2, y1 + h / 2, w, h]


def outcome(ticks, ft, lives, g):
    """시뮬레이션 한 회: 고정 틱(G 이후 첫 live 'ok' 활성 틱) s1 < 1 → 즉시, 창 안 낮아짐 → 창, 아니면 없음."""
    gi = None
    for i in range(g, len(ticks)):
        if i == g or ticks[i]['s1_reason'] == 'latched':
            j = bisect.bisect_right(ft, ticks[i]['t']) - 1
            if j >= 0 and (ticks[i]['t'] - ft[j]) * 1e9 <= STALE_NS and lives[j].reason == 'ok' and not lives[j].absent:
                gi = i
                break
    if gi is None:
        return 'no_ground', None
    act = {i: (i == gi) or ticks[i]['s1_reason'] == 'latched' for i in range(len(ticks))}
    out, ev = replay(ticks, ft, lives, gi, 'A', active_of=act)
    if out[gi][0] < 1.0 - EPS:
        return 'immediate', None
    if ev:
        return 'window', ev[0]
    return 'none', None


def main():
    trace_path, out_prefix = sys.argv[1], sys.argv[2]
    reps = int(sys.argv[3]) if len(sys.argv) > 3 else 200
    trials = [json.loads(l) for l in open(trace_path)]
    rep_lines = []
    P = rep_lines.append

    # ---------------- 1. 간격 ----------------
    gap_rows = []
    pooled = defaultdict(list)       # (profile, scope) -> gaps
    ticks_per_frame = defaultdict(Counter)
    for tr in trials:
        prof = tr['cell'].split('__k-')[-1]
        bl = tr['cell'].split('__')[1]
        ft = [f['t'] for f in tr['frames']]
        gaps = [b - a for a, b in zip(ft, ft[1:])]
        ticks = tr['ticks']
        g = tr.get('g_idx')
        row = {'trial': tr['trial'], 'profile': prof, 'baseline': bl, 'n_frames': len(ft),
               'gap_med': q(gaps, .5), 'gap_p90': q(gaps, .9), 'gap_max': max(gaps),
               'frac_ge0p3': sum(x >= 0.3 for x in gaps) / len(gaps)}
        pooled[(prof, 'all')] += gaps
        if g is not None:
            tg = ticks[g]['t']
            j0 = bisect.bisect_right(ft, tg) - 1
            idx = [j for j in range(max(j0, 0), len(ft)) if ft[j] <= tg + 12.0]
            wg = [ft[b] - ft[a] for a, b in zip(idx, idx[1:])]
            row.update({'t_ground_rel': tg - ticks[0]['t'], 'win_n': len(idx), 'win_gap_med': q(wg, .5),
                        'win_gap_p90': q(wg, .9), 'win_gap_max': max(wg) if wg else float('nan'),
                        'win_frac_ge0p3': sum(x >= 0.3 for x in wg) / len(wg) if wg else float('nan')})
            pooled[(prof, 'win')] += wg
            # 창 안 프레임이 캐시로 쓰인 틱 수
            c = Counter()
            for i in range(g, len(ticks)):
                if ticks[i]['t'] > tg + 12.0:
                    break
                j = bisect.bisect_right(ft, ticks[i]['t']) - 1
                c[j] += 1
            for j in idx:
                if j in c:
                    ticks_per_frame[prof][c[j]] += 1
        gap_rows.append(row)
    with open(out_prefix + '_gaps.csv', 'w', newline='') as f:
        keys = ['trial', 'profile', 'baseline', 'n_frames', 'gap_med', 'gap_p90', 'gap_max', 'frac_ge0p3',
                't_ground_rel', 'win_n', 'win_gap_med', 'win_gap_p90', 'win_gap_max', 'win_frac_ge0p3']
        w = csv.DictWriter(f, keys)
        w.writeheader()
        for r in gap_rows:
            w.writerow({k: (round(v, 4) if isinstance(v, float) else v) for k, v in r.items()})

    P('== 1. 검출 수신 간격 (/intent/ovd/detections_shaped, bag 기록 시각) ==')
    bins = [0, 0.15, 0.2, 0.25, 0.3, 0.35, 0.4, 0.5, 1.0, 1e9]
    for prof in ('false-q30', 'miss-p30'):
        n_tr = sum(1 for r in gap_rows if r['profile'] == prof)
        n_g = sum(1 for r in gap_rows if r['profile'] == prof and 't_ground_rel' in r)
        P(f'[{prof}] 시행 {n_tr} (고정 틱 있음 {n_g})')
        for scope in ('all', 'win'):
            gs = pooled[(prof, scope)]
            if not gs:
                continue
            h = Counter()
            for x in gs:
                for lo, hi in zip(bins, bins[1:]):
                    if lo <= x < hi:
                        h[(lo, hi)] += 1
            hs = ' '.join(f'[{lo:.2f},{hi if hi < 1e8 else "inf"}):{h[(lo, hi)] / len(gs):.3f}' for lo, hi in zip(bins, bins[1:]))
            P(f'  {scope:3s} n={len(gs)} 중앙 {q(gs, .5):.3f} p10 {q(gs, .1):.3f} p90 {q(gs, .9):.3f} 최대 {max(gs):.3f} '
              f'≥0.3 s {sum(x >= 0.3 for x in gs) / len(gs):.3f}  ≥0.2 s {sum(x >= 0.2 for x in gs) / len(gs):.3f}')
            P(f'      분포 {hs}')
        # 시행별 중앙 범위
        meds = [r['gap_med'] for r in gap_rows if r['profile'] == prof]
        wm = [r['win_gap_med'] for r in gap_rows if r['profile'] == prof and 'win_gap_med' in r]
        mx = [r['gap_max'] for r in gap_rows if r['profile'] == prof]
        P(f'  시행별 중앙 간격 범위 {min(meds):.3f}–{max(meds):.3f}, 창 안 중앙 {min(wm):.3f}–{max(wm):.3f}, 시행별 최대 간격 범위 {min(mx):.3f}–{max(mx):.3f}')
        tp = ticks_per_frame[prof]
        tot = sum(tp.values())
        P(f'  창 안 프레임 하나가 캐시로 쓰인 틱 수 분포: ' + ' '.join(f'{k}틱:{tp[k] / tot:.3f}' for k in sorted(tp)))
    P('')

    # ---------------- 2–3. 허위 후보 시행 ----------------
    detail = []
    sim_inputs = []
    agreeA = agreeB = nact = 0
    ref_labels = Counter()
    false_label_noTarget = Counter()
    last_not_target = 0
    for tr in trials:
        if not tr['cell'].endswith('k-false-q30'):
            continue
        ticks = tr['ticks']
        g = tr.get('g_idx')
        frames = tr['frames']
        ft = [f['t'] for f in frames]
        for tk in ticks:
            if tk['referent_labels']:
                ref_labels[tk['referent_labels']] += 1
        lives = [compute_s1(cands(f['dets']), ('sofa',)) for f in frames]
        cnt = [sum(1 for d in f['dets'] if d[0].strip().lower() in TARGETS) for f in frames]
        low = [(l.reason == 'ok' and not l.absent and l.s1 < 1 - EPS) for l in lives]
        flags = [f['false'] for f in frames]
        # base(허위 상자 제거)
        base = []
        for f in frames:
            d = [list(x) for x in f['dets']]
            if f['false']:
                if d and d[-1][0].strip().lower() in TARGETS:
                    fb = d.pop()
                    if not any(x[0].strip().lower() in TARGETS for x in d):
                        false_label_noTarget[fb[0]] += 1
                else:
                    last_not_target += 1
            base.append(d)
        row = {'trial': tr['trial'], 'baseline': tr['cell'].split('__')[1], 'g_idx': g}
        if g is None:
            row['class'] = 'no_ground'
            detail.append(row)
            continue
        tg = ticks[g]['t']
        # 재생 A·B — 보고 s1 과 일치율 (활성 틱)
        outA, evA = replay(ticks, ft, lives, g, 'A')
        outB, evB = replay(ticks, ft, lives, g, 'B')
        mA = mB = n = 0
        for i, (s, r_, j, kind) in outA.items():
            if kind in ('active', 'ground'):
                n += 1
                mA += abs(s - ticks[i]['s1']) < 1e-3
                mB += abs(outB[i][0] - ticks[i]['s1']) < 1e-3
        agreeA += mA
        agreeB += mB
        nact += n
        # 보고 기준 첫 낮아짐
        s_g = ticks[g]['s1']
        j_g = bisect.bisect_right(ft, tg) - 1
        drop_i = None
        for i in range(g + 1, len(ticks)):
            if ticks[i]['s1_reason'] == 'latched' and ticks[i]['s1'] < s_g - 1e-6:
                drop_i = i
                break
        row.update({'t_ground_rel': round(tg - ticks[0]['t'], 2), 's1_ground': round(s_g, 4),
                    'ground_frame_false': int(flags[j_g]) if j_g >= 0 else '',
                    'ground_frame_low': int(low[j_g]) if j_g >= 0 else '',
                    'ground_frame_age_s': round(tg - ft[j_g], 3) if j_g >= 0 else '',
                    'replayA_agree': round(mA / n, 4) if n else '', 'replayB_agree': round(mB / n, 4) if n else '',
                    'n_active_ticks': n})
        if s_g < 1 - 1e-6:
            row['class'] = 'immediate'
        elif drop_i is not None and ticks[drop_i]['stamp_ns'] < ticks[g]['stamp_ns'] + FREEZE_NS:
            row['class'] = 'window'
        elif drop_i is not None:
            row['class'] = 'after_window?'
        else:
            row['class'] = 'none'
        if drop_i is not None:
            # 보고 관측: 낮아짐 틱 직전까지 연속으로 '낮은' 캐시 프레임을 본 활성 틱 수(낮아짐 틱 포함)
            k = 0
            frs = []
            i = drop_i
            while i > g:
                j = bisect.bisect_right(ft, ticks[i]['t']) - 1
                if j >= 0 and low[j] and ticks[i]['s1_reason'] == 'latched':
                    k += 1
                    frs.append(j)
                    i -= 1
                else:
                    break
            row.update({'t_drop_after_ground_s': round(ticks[drop_i]['t'] - tg, 2), 's1_after_drop': round(ticks[drop_i]['s1'], 4),
                        'obs_consec_low_ticks': k, 'obs_consec_frames': len(set(frs)),
                        'obs_consec_frames_false': sum(flags[x] for x in set(frs))})
        if evA:
            e = evA[0]
            fr = sorted(set(j for _, j in e['streak']))
            span = e['streak'][-1][0] - e['streak'][0][0] + 1 if e['streak'] else 0
            row.update({'replayA_drop_tick_match': int(drop_i == e['tick']), 'streak_ticks': len(e['streak']),
                        'streak_tick_span': span, 'streak_frames': len(fr),
                        'streak_frames_false': sum(flags[x] for x in fr),
                        'streak_frame_gaps': ';'.join(f'{ft[x] - ft[x - 1]:.3f}' for x in fr if x > 0),
                        'streak_frames_cnt': ';'.join(str(cnt[x]) for x in fr),
                        'streak_frame_next_gaps': ';'.join(f'{ft[x + 1] - ft[x]:.3f}' for x in fr if x + 1 < len(ft))})
            # 고정~낮아짐 사이 낮은 프레임 각각이 캐시로 쓰인 활성 틱 수(촉발 못 한 낮은 프레임 확인)
            cover = Counter()
            for i in range(g + 1, e['tick'] + 1):
                if ticks[i]['s1_reason'] == 'latched':
                    cover[bisect.bisect_right(ft, ticks[i]['t']) - 1] += 1
            lows = sorted(j for j in cover if low[j])
            row['low_frames_to_drop_ticks'] = ';'.join(str(cover[j]) for j in lows)
        if evB:
            row['replayB_drop_tick'] = evB[0]['tick'] - g
            row['replayB_drop_tick_match'] = int(drop_i == evB[0]['tick'])
        else:
            row['replayB_drop_tick_match'] = int(drop_i is None)
        # 창 안 프레임 통계(허위 후보 = applied 기준, 낮은 프레임 = compute_s1 기준)
        idx = [j for j in range(max(j_g, 0), len(ft)) if ft[j] <= tg + 12.0]

        def longest(xs):
            b = c = 0
            for x in xs:
                c = c + 1 if x else 0
                b = max(b, c)
            return b
        row.update({'win_frames': len(idx), 'win_frac_cnt2': round(sum(cnt[j] >= 2 for j in idx) / len(idx), 4),
                    'win_frac_false': round(sum(flags[j] for j in idx) / len(idx), 4),
                    'win_frac_low': round(sum(low[j] for j in idx) / len(idx), 4),
                    'win_longest_cnt2': longest([cnt[j] >= 2 for j in idx]),
                    'win_longest_false': longest([flags[j] for j in idx]),
                    'win_longest_low': longest([low[j] for j in idx]),
                    'win_frac_base_target': round(sum(any(x[0].strip().lower() in TARGETS for x in base[j]) for j in idx) / len(idx), 4),
                    'n_low_not_false_all': sum(1 for a, b in zip(low, flags) if a and not b),
                    'n_false_all': sum(flags)})
        detail.append(row)
        sim_inputs.append((tr['trial'], ticks, ft, base, g, flags, row))

    keys = []
    for r in detail:
        for k in r:
            if k not in keys:
                keys.append(k)
    with open(out_prefix + '_false_detail.csv', 'w', newline='') as f:
        w = csv.DictWriter(f, keys)
        w.writeheader()
        for r in detail:
            w.writerow(r)

    n_f = len(detail)
    cls = Counter(r['class'] for r in detail)
    P('== 2–3. 허위 후보 확률 0.3 시행 (B2·B4) ==')
    P(f'시행 {n_f}: ' + ', '.join(f'{k} {v}' for k, v in sorted(cls.items())))
    for bl in ('b2', 'b4'):
        c = Counter(r['class'] for r in detail if r['baseline'] == bl)
        P(f'  {bl}: ' + ', '.join(f'{k} {v}' for k, v in sorted(c.items())))
    P(f'보고 referent_labels: {dict(ref_labels)}')
    P(f'재생 일치율(활성 틱 s1, |Δ|<1e-3): 가설 A(매 틱 캐시 재계산) {agreeA / nact:.4f}, 가설 B(새 프레임만) {agreeB / nact:.4f}  (활성 틱 {nact})')
    dm = [r for r in detail if r.get('class') in ('window', 'after_window?')]
    P(f'낮아짐 틱 일치(첫 낮아짐): 재생 A {sum(r.get("replayA_drop_tick_match", 0) for r in dm)}/{len(dm)}, '
      f'재생 B {sum(r.get("replayB_drop_tick_match", 0) for r in dm)}/{len(dm)}')
    im = [r for r in detail if r['class'] == 'immediate']
    P(f'(a) 즉시 고정(고정 틱 s1<1): {len(im)}/{n_f} = {len(im) / n_f:.3f}; 그 고정 틱 캐시 프레임이 허위 후보 프레임: '
      f'{sum(r["ground_frame_false"] for r in im)}/{len(im)}, 낮은 프레임(compute_s1<1): {sum(r["ground_frame_low"] for r in im)}/{len(im)}')
    wn = [r for r in detail if r['class'] == 'window']
    P(f'창 안 연속으로 낮아짐: {len(wn)}/{n_f} = {len(wn) / n_f:.3f}; 없음: {cls.get("none", 0)}')
    if wn:
        sf = Counter(min(r.get('streak_frames', 0), 3) for r in wn)
        P(f'(b) 낮아짐 streak(3틱)이 덮은 프레임 수(재생 A): 1개 {sf[1]}, 2개 {sf[2]}, 3개 이상 {sf[3]}  (n={len(wn)})')
        so = Counter(min(r.get('obs_consec_frames', 0), 3) for r in wn)
        P(f'    보고 관측 — 낮아짐 직전 연속 낮은 틱이 덮은 프레임 수: 1개 {so[1]}, 2개 {so[2]}, 3개 이상 {so[3]}')
        P(f'    낮아짐 직전 연속 낮은 틱 수 분포: {dict(sorted(Counter(r.get("obs_consec_low_ticks") for r in wn).items()))}')
        P(f'    streak 틱 폭(첫 낮은 틱~낮아짐 틱): {dict(sorted(Counter(r.get("streak_tick_span") for r in wn).items()))}')
        P(f'    streak 프레임 중 허위 후보 프레임 수: {dict(sorted(Counter(r.get("streak_frames_false") for r in wn).items()))}')
        td = [r['t_drop_after_ground_s'] for r in wn]
        P(f'    고정 뒤 낮아짐까지 [s]: 중앙 {q(td, .5):.2f} 최소 {min(td):.2f} 최대 {max(td):.2f}')
        ng = [float(r['streak_frame_next_gaps']) for r in wn if r.get('streak_frames') == 1 and r.get('streak_frame_next_gaps')]
        P(f'    1개 프레임 streak — 그 프레임에서 다음 프레임까지 간격[s](캐시 유지 시간): 중앙 {q(ng, .5):.3f} 최소 {min(ng):.3f} 최대 {max(ng):.3f} '
          f'≥0.3 s {sum(x >= 0.3 for x in ng)}/{len(ng)}')
        lt = [r['low_frames_to_drop_ticks'] for r in wn]
        n_before = sum(max(len(x.split(';')) - 1, 0) for x in lt if x)
        P(f'    고정~낮아짐 사이 낮은 프레임의 활성 틱 수 열(마지막 = 촉발 프레임): {Counter(lt).most_common(6)}; 촉발 전 낮은데 촉발 못 한 프레임 합계 {n_before}')
    P(f'창 안 허위 후보 프레임 비율(applied 기준): 중앙 {q([r["win_frac_false"] for r in detail if "win_frac_false" in r], .5):.3f}, '
      f'지시 클래스 후보 ≥2 비율 중앙 {q([r["win_frac_cnt2"] for r in detail if "win_frac_cnt2" in r], .5):.3f}, '
      f'낮은 프레임(compute_s1<1) 비율 중앙 {q([r["win_frac_low"] for r in detail if "win_frac_low" in r], .5):.3f}')
    P(f'창 안 허위 프레임 최장 연속 분포: {dict(sorted(Counter(r.get("win_longest_false") for r in detail if "win_longest_false" in r).items()))}')
    P(f'창 안 후보≥2 프레임 최장 연속 분포: {dict(sorted(Counter(r.get("win_longest_cnt2") for r in detail if "win_longest_cnt2" in r).items()))}')
    P(f'원 검출 창 안 대상 보임 비율: 중앙 {q([r["win_frac_base_target"] for r in detail if "win_frac_base_target" in r], .5):.3f}')
    P(f'허위 표지 없는데 낮은 프레임(자연 중복 검출 등) 시행당 합계 중앙 {q([r["n_low_not_false_all"] for r in detail if "n_low_not_false_all" in r], .5)}, '
      f'최대 {max(r.get("n_low_not_false_all", 0) for r in detail)}')
    P(f'허위 상자가 목록 끝 지시 클래스가 아닌 표지 프레임 {last_not_target}; 대상 없는 프레임의 허위 라벨 {dict(false_label_noTarget)}')
    P('')

    # ---------------- 4. 예측 ----------------
    P('== 4. 낮은 확률 촉발 비율 예측 ==')
    sim_rows = []
    fl_label = (false_label_noTarget.most_common(1)[0][0] if false_label_noTarget else 'sofa')
    # 검증: 실측 허위 표지 그대로 재생 → 관측 분류 재현
    rep_ok = 0
    for name, ticks, ft, base, g, flags, row in sim_inputs:
        tr = next(t for t in trials if t['trial'] == name)
        lives_obs = [compute_s1(cands(f['dets']), ('sofa',)) for f in tr['frames']]
        oc, _ = outcome(ticks, ft, lives_obs, g)
        rep_ok += (oc == row['class'])
    P(f'M1 검증 — 실측 섭동 그대로 넣은 재생 분류가 관측 분류와 같은 시행: {rep_ok}/{len(sim_inputs)}')
    # 누락 시행 궤적: 허위 후보로 신뢰도가 낮아지지 않은(촉발 없는) 비행 궤적이라 창 전체의 원 검출을 대리한다.
    # 원 검출 대상 보임 = 정형 검출에 대상이 남았거나 applied 표지(대상 제거) 프레임. 제거된 상자는 시각상 가장 가까운
    # 다른 프레임의 대상 상자로 채운다(대리 — 상자 위치는 허위 상자와의 중복 제거 판정에만 쓰인다).
    miss_inputs = []
    miss_pres = []
    for tr in trials:
        if not tr['cell'].endswith('k-miss-p30') or tr.get('g_idx') is None:
            continue
        frames = tr['frames']
        ft = [f['t'] for f in frames]
        tbox = [[x for x in f['dets'] if x[0].strip().lower() in TARGETS] for f in frames]
        have = [j for j in range(len(frames)) if tbox[j]]
        base = []
        for j, f in enumerate(frames):
            d = [list(x) for x in f['dets']]
            if f['false']:
                k = min((h for h in have if h != j), key=lambda h: abs(ft[h] - ft[j]), default=None)
                if k is not None:
                    d.append(list(tbox[k][0]))
            base.append(d)
        g = tr['g_idx']
        tg = tr['ticks'][g]['t']
        j_g = max(bisect.bisect_right(ft, tg) - 1, 0)
        idx = [j for j in range(j_g, len(ft)) if ft[j] <= tg + 12.0]
        pres = sum(1 for j in idx if tbox[j] or frames[j]['false']) / len(idx)
        miss_pres.append(pres)
        miss_inputs.append((tr['trial'], tr['ticks'], ft, base, g, None, {'baseline': tr['cell'].split('__')[1]}))
    pre_pres = []
    for name, ticks, ft, base, g, flags, row in sim_inputs:
        tg = ticks[g]['t']
        t_end = tg + (row.get('t_drop_after_ground_s') or 0.0)
        j_g = max(bisect.bisect_right(ft, tg) - 1, 0)
        idx = [j for j in range(j_g, len(ft)) if ft[j] <= t_end]
        if row['class'] == 'window' and idx:
            pre_pres.append(sum(any(x[0].strip().lower() in TARGETS for x in base[j]) for j in idx) / len(idx))
    P(f'원 검출 대상 보임 비율(창 안): 누락 시행(촉발 없는 궤적) 평균 {sum(miss_pres) / len(miss_pres):.3f} 중앙 {q(miss_pres, .5):.3f} '
      f'(n={len(miss_pres)}); 허위 후보 시행 창 전체 평균 '
      f'{sum(r["win_frac_base_target"] for r in detail if "win_frac_base_target" in r) / len(sim_inputs):.3f}; '
      f'허위 후보 시행 고정~첫 낮아짐 구간 평균 {sum(pre_pres) / len(pre_pres):.3f} (n={len(pre_pres)})')
    rng = random.Random(20261129)
    for label, inputs, plist in (('M1_falsetrace', sim_inputs, (0.0, 0.05, 0.10, 0.30)),
                                 ('M1_misstrace', miss_inputs, (0.0, 0.05, 0.10, 0.30))):
      for p in plist:
          tot = Counter()
          per_tr = []
          per_bl = defaultdict(list)
          R = 1 if p == 0.0 else reps
          for name, ticks, ft, base, g, flags, row in inputs:
              c = Counter()
              # 계산 범위: 고정 틱 1.5 s 전 ~ 16 s 뒤 프레임만(창 12 s + 고정 지연 여유). 밖은 stale(중립)로 둔다.
              tg = ticks[g]['t']
              rng_idx = [j for j, t in enumerate(ft) if tg - 1.5 <= t <= tg + 16.0]
              t_sub = [x for x in ticks if x['t'] <= tg + 16.0]
              for _ in range(R):
                  lives = [STALE] * len(base)
                  for j in rng_idx:
                      d = base[j]
                      dd = list(d)
                      if p > 0 and rng.random() < p:
                          lab = next((x[0] for x in d if x[0].strip().lower() in TARGETS), fl_label)
                          dd = dd + [false_box(rng, lab)]
                      lives[j] = compute_s1(cands(dd), ('sofa',))
                  oc, _ = outcome(t_sub, ft, lives, g)
                  c[oc] += 1
              tot.update(c)
              per_tr.append((c['immediate'] + c['window']) / R)
              per_bl[row['baseline']].append((c['immediate'] + c['window']) / R)
          n = sum(tot.values())
          trig = (tot['immediate'] + tot['window']) / n
          # 시행 단위 군집 부트스트랩 95 % 구간
          bs = []
          brng = random.Random(7)
          for _ in range(2000):
              smp = [per_tr[brng.randrange(len(per_tr))] for _ in per_tr]
              bs.append(sum(smp) / len(smp))
          lo, hi = q(bs, .025), q(bs, .975)
          P(f'{label} p={p:.2f}: 시행 {len(inputs)} × {R}회 — 즉시 {tot["immediate"] / n:.3f}, 창 {tot["window"] / n:.3f}, '
            f'촉발 합 {trig:.3f} (시행 군집 부트스트랩 95 % {lo:.3f}–{hi:.3f}), 없음 {tot["none"] / n:.3f}, 고정 못 함 {tot["no_ground"] / n:.3f}; '
            + ' '.join(f'{b} {sum(v) / len(v):.3f}' for b, v in sorted(per_bl.items())))
          sim_rows.append({'method': label, 'p': p, 'n_trials': len(inputs), 'reps_per_trial': R,
                           'immediate': round(tot['immediate'] / n, 4), 'window': round(tot['window'] / n, 4),
                           'trigger': round(trig, 4), 'ci95_lo': round(lo, 4), 'ci95_hi': round(hi, 4),
                           'none': round(tot['none'] / n, 4), 'no_ground': round(tot['no_ground'] / n, 4)})

    # M2 — 간격 재표본
    wg = pooled[('false-q30', 'win')]
    pis = [r['win_frac_base_target'] for r in detail if 'win_frac_base_target' in r]
    pi_obs = sum(pis) / len(pis)
    pi_miss = sum(miss_pres) / len(miss_pres)
    lone = compute_s1(cands([[fl_label, 0.6, 320.0, 240.0, 100.0, 80.0]]), ('sofa',))
    false_only_ok = (lone.reason == 'ok' and not lone.absent)
    P(f'M2 가정 — 대상 없는 프레임의 허위 상자 단독(라벨 {fl_label}) compute_s1: {lone.reason} s1={lone.s1:.3f} → '
      f'{"깨끗한 ok(리셋)" if false_only_ok else "중립"}; 창 안 원 검출 대상 보임 비율 평균 π={pi_obs:.3f}')
    rng2 = random.Random(11)
    for pi_label, pi in (('pi=1', 1.0), (f'pi_miss={pi_miss:.2f}', pi_miss), (f'pi_false={pi_obs:.2f}', pi_obs)):
        for p in (0.05, 0.10, 0.30):
            n_rep = 20000
            imm = win = 0
            for _ in range(n_rep):
                # 프레임 열
                t = 0.0
                fts = [0.0]
                while t <= 12.0:
                    t += wg[rng2.randrange(len(wg))]
                    fts.append(t)
                # 프레임 상태: 'low' | 'clean' | 'neutral'
                st = []
                for _f in fts:
                    vis = rng2.random() < pi
                    fal = rng2.random() < p
                    st.append('low' if (vis and fal) else ('clean' if (vis or (fal and false_only_ok)) else 'neutral'))
                # 고정 틱: 첫 'ok' 프레임(clean 또는 low)이 캐시인 첫 틱 — 프레임 0 을 고정 프레임으로 둔다.
                # 고정 프레임은 중립이 아닌 첫 프레임이므로 (보임, 허위) 쌍을 중립이 아닐 때까지 다시 뽑는다
                # (조건부 분포: P(low) = π p / (π + (1 − π) p [false_only_ok]) — Codex 리뷰 #637).
                while st[0] == 'neutral':
                    vis = rng2.random() < pi
                    fal = rng2.random() < p
                    st[0] = 'low' if (vis and fal) else ('clean' if (vis or (fal and false_only_ok)) else 'neutral')
                if st[0] == 'low':
                    imm += 1
                    continue
                phase = rng2.uniform(0.0, 0.1)
                k = 0
                tk = phase + 0.1
                hit = False
                while tk <= 12.0 + phase:
                    j = bisect.bisect_right(fts, tk) - 1
                    s = st[j] if (tk - fts[j]) <= 1.0 else 'neutral'
                    if s == 'low':
                        k += 1
                        if k >= PERSIST:
                            hit = True
                            break
                    elif s == 'clean':
                        k = 0
                    tk += 0.1
                win += hit
            P(f'M2 {pi_label} p={p:.2f}: 즉시 {imm / n_rep:.3f}, 창 {win / n_rep:.3f}, 촉발 합 {(imm + win) / n_rep:.3f} ({n_rep}회)')
            sim_rows.append({'method': f'M2_bootstrap_{pi_label}', 'p': p, 'n_trials': '', 'reps_per_trial': n_rep,
                             'immediate': round(imm / n_rep, 4), 'window': round(win / n_rep, 4),
                             'trigger': round((imm + win) / n_rep, 4)})
    with open(out_prefix + '_sim.csv', 'w', newline='') as f:
        keys = ['method', 'p', 'n_trials', 'reps_per_trial', 'immediate', 'window', 'trigger', 'ci95_lo', 'ci95_hi', 'none', 'no_ground']
        w = csv.DictWriter(f, keys)
        w.writeheader()
        for r in sim_rows:
            w.writerow(r)
    txt = '\n'.join(rep_lines)
    open(out_prefix + '_report.txt', 'w').write(txt + '\n')
    print(txt)


if __name__ == '__main__':
    main()
