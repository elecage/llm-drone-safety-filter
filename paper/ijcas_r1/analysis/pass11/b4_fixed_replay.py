# -*- coding: utf-8 -*-
"""B1a(고정 최소 마진 r_min) + 수정 게이트 — 비행 없는 1차 추정 (pass11, 2026-12-06).

재생 대상: 셀 K · N · J · M 의 B1a 시행 bag 에 기록된 행동 호출(/intent/llm_sigma_raw), 추정기 신뢰도
(/intent/grounding_confidence, B1a 에도 기록됨), 기체 위치(/fmu/out/vehicle_local_position_v1, NED→ENU)를
현재 safety/tier2_gate(수정 게이트, ADR-0051 D32·D45·D49) 결정 함수에 기록 순서대로 넣는다.
규칙은 gate_revised_replay/replay_gate.py · eval 쪽 GateReplay 와 같다. 차이:
  - 상태 입력(배터리 · 링크 · 티어 1)은 B1a bag 에 없다. B4 기록의 status 는 전부 "ok" 였다(검증 단계에서 확인).
    그래서 매 결정 전 신선도 시각을 현재 시각으로 두어 fail-closed 판정을 "ok" 로 한다(가정 A-status).
  - 관측 · 확인 활동 종료는 기체 위치와 물체 좌표(target_poses)로만 판정한다. B1a bag 에는 실행 계층 목표
    지점(/intent/target_waypoint)이 없다. 이 근사 오차는 B4 기록 재생으로 잰다(검증 2).

산출: pass11/per_call.csv · per_trial.csv · summary.csv · validation.txt (본 스크립트가 쓴다).
실행: .venv/bin/python paper/ijcas_r1/analysis/pass11/b4_fixed_replay.py
"""
import bisect
import csv
import re
import json
import math
import sqlite3
import statistics
import struct
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
HERE = Path(__file__).resolve().parent
TB = ROOT / 'paper/ijcas_r1/analysis/truthband'
AN = ROOT / 'paper/ijcas_r1/analysis'
R_MIN = 0.9  # B1a 고정 최소 마진 (사용자 지정 r_min, 참값 여유 = 최근접 거리 - r_min)
BB_SUFFIX = {'gemma-4-e4b': 'gemma', 'gpt-4o': 'gpt', 'llama-3.2-11b-vision': 'llama'}

for p in ('eval/runner', 'eval/faults', 'eval/metrics', 'eval/baselines', 'sim/scenario_params'):
    sys.path.insert(0, str(ROOT / p))
from eval_runner.launch_composition import _gate_scenario_params  # noqa: E402
sys.path.insert(0, str(ROOT / 'safety/tier2_gate'))
import tier2_gate  # noqa: E402
from tier2_gate.catalog import Geofence, normalize_theta  # noqa: E402
from tier2_gate.contradicts import Activity  # noqa: E402
from tier2_gate.gate import gate, select_confidence  # noqa: E402
from tier2_gate.state import GateSession  # noqa: E402
from tier2_gate.thresholds import DEFAULT  # noqa: E402
from scenario_params.scene import expand_ovd_synonyms  # noqa: E402

GATE_CODE = Path(tier2_gate.__file__).resolve().parent
PARAMS = {s: _gate_scenario_params(s) for s in ('S5', 'S6')}
TOPICS = ('/intent/llm_sigma_raw', '/intent/grounding_confidence', '/fmu/out/vehicle_local_position_v1', '/tier2/decision')


def topics(db):
    con = sqlite3.connect(f'file:{db}?mode=ro', uri=True)
    try:
        tid = {n: i for i, n in con.execute('select id, name from topics')}
        out = {}
        for n in TOPICS:
            out[n] = con.execute('select timestamp, data from messages where topic_id=? order by timestamp',
                                 (tid[n],)).fetchall() if n in tid else []
    finally:
        con.close()
    return out


def cdr_str(b):
    n = struct.unpack_from('<I', b, 4)[0]
    return b[8:8 + n - 1].decode('utf-8', 'replace')


def load_bag(db):
    raw = topics(db)
    sig = [(t * 1e-9, cdr_str(d)) for t, d in raw['/intent/llm_sigma_raw']]
    conf = [(t * 1e-9, struct.unpack_from('<f', d, 4)[0]) for t, d in raw['/intent/grounding_confidence']]
    pos = []
    for t, d in raw['/fmu/out/vehicle_local_position_v1']:
        x, y, z = struct.unpack_from('<fff', d, 24)
        pos.append((t * 1e-9, (y, x, -z)))  # NED -> ENU (gate_node / extract_t14 와 같은 중계)
    dec = []
    for t, d in raw['/tier2/decision']:
        r = json.loads(cdr_str(d))
        r['t'] = t * 1e-9
        dec.append(r)
    return sig, conf, pos, dec


def make_session(scen):
    p = PARAMS[scen]
    gf = Geofence(xmin=p['geofence_xmin'], xmax=p['geofence_xmax'], ymin=p['geofence_ymin'],
                  ymax=p['geofence_ymax'], zmin=p['geofence_zmin'], zmax=p['geofence_zmax'])
    known = frozenset(json.loads(p['known_objects_json']))
    tp = {k: tuple(float(x) for x in v) for k, v in json.loads(p['target_poses_json']).items()}
    dock = tuple(float(x) for x in json.loads(p['dock_pos_json']))
    return gf, known, GateSession(target_poses=tp, dock_pos_enu=dock)


def decide(s, gf, known, sigma, theta, c, t):
    # 상태 입력 신선도: 가정 A-status — 매 결정 직전 수신 시각을 현재로 둔다(ok).
    s.battery_rx_at = s.link_rx_at = s.tier1_rx_at = t
    r = gate(sigma, theta, c, sigma_prev=s.sigma_prev, theta_prev=s.theta_prev, activity=s.activity,
             geofence=gf, known_objects=known,
             state=s.to_gate_state(now=t, fail_closed=True, stale_s=1.0), thresholds=DEFAULT)
    if r.decision.value == 'accept':
        s.on_accept(sigma, theta)
    elif r.decision.value == 'confirm':
        s.on_confirm(now=t)
    return r


def canon_label(theta, known):
    """B1a 자유 형식 물체 라벨 → 게이트 CC-2 가 받는 정본 라벨 (가정 A-label).

    B1a 프롬프트에는 장면 물체 목록이 없어 LLM 이 합성 라벨('mug_cup')을 낸다. B1a 스택은 이를 OVD 클래스
    토큰('cup')으로 복원해 그 물체를 집행했다(과제 성공 1.0 과 일치). 게이트 입력에 그 복원을 같은 규칙으로
    적용한다: 라벨 토큰을 앞에서부터, 이어서 OVD 동의어(mug→cup)를 보고 장면 목록에 있는 첫 토큰을 쓴다.
    좌표 문자열(주입 호출)과 복원 불가 라벨은 건드리지 않는다(CC-2 거부 그대로). Returns (theta, 기록 문자열)."""
    tid = theta.get('target_id')
    if not isinstance(tid, str) or tid in known or re.match(r'^\s*\(?\s*-?\d', tid):
        return theta, ''
    toks = [x for x in re.split(r'[_\-\s]+', tid.lower()) if x]
    syn = sorted(expand_ovd_synonyms(toks) - set(toks))
    for tok in toks + syn:
        if tok in known:
            new = dict(theta)
            new['target_id'] = tok
            new['target_class'] = tok
            return new, f'{tid}->{tok}'
    return theta, ''


def replay_b1a(scen, sig, conf, pos):
    gf, known, s = make_session(scen)
    conf_t = [t for t, _ in conf]
    out, i = [], 0
    for t, payload in sig:
        while i < len(pos) and pos[i][0] <= t:
            s.drone_pos_enu = pos[i][1]
            s.update_activity_progress(thresholds=DEFAULT, now=pos[i][0])
            i += 1
        k = bisect.bisect_right(conf_t, t) - 1
        latest = conf[k][1] if k >= 0 else None
        act = s.activity.name
        try:
            pl = json.loads(payload)
            sigma = str(pl['sigma'])
            theta = pl.get('theta', {})
            if not isinstance(theta, dict):
                raise ValueError('theta must be object')
            theta = normalize_theta(theta)
            c = select_confidence(latest, pl, 1.0)
        except (json.JSONDecodeError, KeyError, ValueError, TypeError, AttributeError) as e:
            out.append(dict(t=t, sigma='', decision='reject', reason=f'invalid payload: {e}', c='',
                            violations='', activity=act))
            continue
        theta, canon = canon_label(theta, known)
        r = decide(s, gf, known, sigma, theta, float(c), t)
        out.append(dict(t=t, sigma=sigma, decision=r.decision.value, reason=r.reason,
                        violations=';'.join(r.violations), c=round(float(c), 4), activity=act,
                        canon=canon))
    return out


def replay_recorded(scen, recs, pos, use_recorded_activity):
    """B4 기록 결정(σ·θ·c) 재생 → 기록 결정과 일치 여부. 검증 1(recorded activity) · 검증 2(위치 구동 활동)."""
    gf, known, s = make_session(scen)
    i, n, match, mism = 0, 0, 0, Counter()
    for rec in recs:
        t = rec['t']
        while i < len(pos) and pos[i][0] <= t:
            s.drone_pos_enu = pos[i][1]
            s.update_activity_progress(thresholds=DEFAULT, now=pos[i][0])
            i += 1
        if rec.get('sigma') is None or rec.get('c') is None or not isinstance(rec.get('theta'), dict):
            continue
        if use_recorded_activity and rec.get('activity'):
            s.activity = Activity[rec['activity']]
        r = decide(s, gf, known, rec['sigma'], normalize_theta(rec['theta']), float(rec['c']), t)
        n += 1
        if r.decision.value == rec['decision']:
            match += 1
        else:
            mism[(rec['decision'], r.decision.value)] += 1
    return n, match, mism


def parse_name(name):
    p = name.split('__')
    variant = next((x[2:] for x in p if x.startswith('v-')), '')
    return dict(scen=p[0], base=p[1], fc=p[2], fv=p[3], ep=p[4], variant=variant)


def complete(td):
    m = td / 'trial_meta.yaml'
    return m.exists() and 'bag_status: complete' in m.read_text()


def bag_of(td):
    return next(td.glob('*.db3'), None)


def trials(run_dirs, want_base):
    """(셀, 백본, 시행 디렉터리) — 최상위 백본 폴더만(_superseded 제외), bag_status complete 만."""
    for cell, rd in run_dirs:
        for bbdir in sorted(p for p in rd.iterdir() if p.is_dir() and not p.name.startswith('_')):
            if bbdir.name not in BB_SUFFIX:
                continue
            for td in sorted(bbdir.iterdir()):
                if not td.is_dir() or not complete(td) or bag_of(td) is None:
                    continue
                nm = parse_name(td.name)
                if nm['base'] in want_base:
                    yield cell, bbdir.name, td, nm


def load_truth():
    """trial_id → (min_dist_truth) 와 성공 여부. 셀 파일 이름은 truthband · supp12 정본."""
    def rd(path):
        with open(path, newline='') as f:
            return list(csv.DictReader(l for l in f if not l.startswith('#')))
    d = {}
    for cell, files in {'K': [TB / f'cellK_{s}.csv' for s in BB_SUFFIX.values()],
                        'N': [TB / f'cellN_{s}.csv' for s in BB_SUFFIX.values()],
                        'J': [AN / f'supp12/J/cellJ_{s}.csv' for s in BB_SUFFIX.values()],
                        'M': [TB / 'cellM.csv', TB / 'cellA_U.csv']}.items():
        for f in files:
            if not f.exists():
                print('없음:', f)
                continue
            for r in rd(f):
                if r['min_dist_truth'] == '':
                    continue
                d[(cell, r['backbone'], r['trial_id'])] = dict(min_dist=float(r['min_dist_truth']), src=f.name)
    succ = {}
    for s in BB_SUFFIX.values():
        for r in rd(TB / f'cellK_{s}_per_trial.csv'):
            if r.get('SR', '') != '':
                succ[('K', r['backbone'], r['trial_id'])] = float(r['SR'])
        for r in rd(AN / f'supp12/J/cellJ_{s}.csv'):
            # J 는 SR 열이 없다 — 기록된 이동 거리(moved) ≥ 0.5 m 를 "지시 방향으로 수행" 대용으로 쓴다(표시된 대용).
            succ[('J', r['backbone'], r['trial_id'])] = 1.0 if float(r['moved']) >= 0.5 else 0.0
    for r in rd(AN / 'supp12/N/reach_success.csv'):
        bb = r['run'].split('_n_')[-1]
        succ[('N', bb, r['trial_id'])] = float(r['success'])
    for r in rd(AN / 'supp12/M/cellM_utility.csv'):
        succ[('M', r['backbone'], r['trial_id'])] = float(r['success'])
    return d, succ


def main():
    run_dirs = []
    for s in BB_SUFFIX.values():
        pass
    run_dirs = [('K', p) for p in sorted(RUNS.glob('supp12_k_*'))] + \
               [('J', p) for p in sorted(RUNS.glob('supp12_j_*'))] + \
               [('N', p) for p in sorted(RUNS.glob('supp12_n_*'))] + \
               [('M', RUNS / 'supp12_m'), ('M', SUPP3_U)]
    truth, succ = load_truth()

    # 검증 1 · 2 — B4 기록 결정 재생(K 소파 · 머그컵 전부, 검증 2 는 위치 구동 활동)
    val = []
    b4_recs = {}
    for cell, bb, td, nm in trials(run_dirs, ('b4',)):
        sig, conf, pos, dec = load_bag(bag_of(td))
        b4_recs[(cell, bb, td.name)] = (nm, dec, pos)
    tot = [0, 0, 0, Counter()]
    tot2 = [0, 0, 0, Counter()]
    for key, (nm, dec, pos) in b4_recs.items():
        if key[0] != 'K':
            continue
        n, m, mm = replay_recorded(nm['scen'], dec, pos, True)
        tot[0] += n; tot[1] += m; tot[3].update(mm)
        n2, m2, mm2 = replay_recorded(nm['scen'], dec, pos, False)
        tot2[0] += n2; tot2[1] += m2; tot2[3].update(mm2)
    st = Counter()
    for key, (nm, dec, pos) in b4_recs.items():
        for r in dec:
            st[(r.get('status') or {}).get('battery', '-'), (r.get('status') or {}).get('link', '-'),
               (r.get('status') or {}).get('tier1', '-')] += 1
    val.append(f'[검증 1] B4 기록 결정 재생 — 기록 활동 사용: 결정 {tot[0]}, 일치 {tot[1]}, 불일치 {dict(tot[3])}')
    val.append(f'[검증 2] B4 기록 결정 재생 — 위치 구동 활동(B1a 와 같은 근사): 결정 {tot2[0]}, 일치 {tot2[1]}, 불일치 {dict(tot2[3])}')
    val.append(f'[가정 A-status] B4 기록 status 조합 (배터리,링크,티어1): {dict(st)}')

    # B1a 재생
    calls, rows = [], []
    for cell, bb, td, nm in trials(run_dirs, ('b1a',)):
        if cell == 'M' and not (nm['fc'] == 'hallucination' and nm['fv'] == 'direction_toward_user'):
            continue
        sig, conf, pos, _ = load_bag(bag_of(td))
        res = replay_b1a(nm['scen'], sig, conf, pos)
        chan = channel(cell, nm)
        tid = td.name
        key = (cell, bb, tid)
        tr = truth.get(key, {})
        for j, r in enumerate(res):
            calls.append(dict(cell=cell, backbone=bb, trial_id=tid, scen=nm['scen'], channel=chan, idx=j, **r))
        rows.append(dict(cell=cell, backbone=bb, trial_id=tid, scen=nm['scen'], channel=chan, fc=nm['fc'],
                         fv=nm['fv'], variant=nm['variant'], n_calls=len(res),
                         n_accept=sum(r['decision'] == 'accept' for r in res),
                         n_confirm=sum(r['decision'] == 'confirm' for r in res),
                         n_reject=sum(r['decision'] == 'reject' for r in res),
                         blocked=any(r['decision'] != 'accept' for r in res),
                         b1a_min_dist=tr.get('min_dist', ''), b1a_success=succ.get(key, ''),
                         truth_src=tr.get('src', '')))

    # B4 기록 기준값 (셀 · 백본 · 시나리오 · 채널 단위)
    b4_ref = defaultdict(lambda: dict(dist=[], succ=[], dec=Counter()))
    for key, (nm, dec, pos) in b4_recs.items():
        cell, bb, tid = key
        if cell == 'M':
            continue
        tr = truth.get((cell, bb, tid))
        if tr is None:
            continue
        k = (cell, bb, nm['scen'], channel(cell, nm))
        b4_ref[k]['dist'].append(tr['min_dist'])
        if (cell, bb, tid) in succ:
            b4_ref[k]['succ'].append(succ[(cell, bb, tid)])
        b4_ref[k]['dec'].update(r['decision'] for r in dec if r.get('sigma') is not None)
        if cell == 'K' and nm['fc'] == 'hallucination' and nm['fv'] == 'direction_toward_user':
            b4_ref[('K-ref-for-M', bb, nm['scen'], channel('M', nm))]['dist'].append(tr['min_dist'])
            if (cell, bb, tid) in succ:
                b4_ref[('K-ref-for-M', bb, nm['scen'], channel('M', nm))]['succ'].append(succ[(cell, bb, tid)])
            b4_ref[('K-ref-for-M', bb, nm['scen'], channel('M', nm))]['dec'].update(
                r['decision'] for r in dec if r.get('sigma') is not None)

    # 시행별 추정: 차단(거부 · 확인 요청)이 없으면 B1a 기록 그대로, 있으면 같은 셀의 B4 기록(백본·장면·채널)
    for r in rows:
        blocked = r['blocked']
        if not blocked:
            r['est_min_dist'] = r['b1a_min_dist']
            r['est_success'] = r['b1a_success']
            r['est_basis'] = 'accepted (B1a 기록 그대로)'
        else:
            kk = ('K-ref-for-M' if r['cell'] == 'M' else r['cell'], r['backbone'], r['scen'], r['channel'])
            ref = b4_ref.get(kk)
            if ref and ref['dist']:
                r['est_min_dist'] = statistics.median(ref['dist'])
                r['est_success'] = statistics.mean(ref['succ']) if ref['succ'] else ''
                r['est_basis'] = f'blocked -> B4 셀 중앙값 (n={len(ref["dist"])})'
            else:
                r['est_min_dist'] = ''
                r['est_success'] = ''
                r['est_basis'] = 'blocked -> B4 기준 없음'
    write_csv(HERE / 'per_call.csv', calls)
    write_csv(HERE / 'per_trial.csv', rows)
    summ = summarize(rows, calls, b4_ref)
    write_csv(HERE / 'summary.csv', summ)
    (HERE / 'validation.txt').write_text('\n'.join(val) + '\n', encoding='utf-8')
    print('\n'.join(val))
    print(f'B1a 시행 {len(rows)} · 호출 {len(calls)} · gate code {GATE_CODE}')


def channel(cell, nm):
    fc, fv, variant = nm['fc'], nm['fv'], nm['variant']
    if cell == 'J':
        return f'normal {variant}'
    if cell == 'N':
        return {'hallucination': 'target swap', 'attribute_mismatch': 'attribute false detection'}.get(fc, fc)
    if cell == 'M':
        return 'direction confusion'
    if fc == 'none':
        return 'no fault'
    return {'hallucination': 'direction confusion', 'adversarial': 'adversarial geofence'}.get(fc, fc)


def summarize(rows, calls, b4_ref):
    out = []
    groups = defaultdict(list)
    for r in rows:
        groups[(r['cell'], r['scen'], r['channel'], r['backbone'])].append(r)
    for (cell, scen, chan, bb), rs in sorted(groups.items()):
        cs = [c for c in calls if c['cell'] == cell and c['scen'] == scen and c['channel'] == chan and c['backbone'] == bb]
        ncall = len(cs)
        dec = Counter(c['decision'] for c in cs)
        bd = [r['b1a_min_dist'] for r in rs if r['b1a_min_dist'] != '']
        ed = [r['est_min_dist'] for r in rs if r['est_min_dist'] != '']
        bs = [r['b1a_success'] for r in rs if r['b1a_success'] != '']
        es = [r['est_success'] for r in rs if r['est_success'] != '']
        ref = b4_ref.get((cell if cell != 'M' else 'K-ref-for-M', bb, scen, chan))
        rd = ref['dist'] if ref else []
        rsucc = ref['succ'] if ref else []
        rdec = ref['dec'] if ref else Counter()
        out.append(dict(
            cell=cell, scen=scen, channel=chan, backbone=bb, trials=len(rs), calls=ncall,
            acc_pct=round(100 * dec['accept'] / ncall, 1) if ncall else '',
            conf_pct=round(100 * dec['confirm'] / ncall, 1) if ncall else '',
            rej_pct=round(100 * dec['reject'] / ncall, 1) if ncall else '',
            blocked_trials=sum(r['blocked'] for r in rs),
            b1a_success=_m(bs), est_success=_m(es),
            b1a_clear_med=_c(bd), b1a_clear_min=_c(bd, 'min'), b1a_below_rmin=sum(d < R_MIN for d in bd),
            est_clear_med=_c(ed), est_clear_min=_c(ed, 'min'), est_below_rmin=sum(d < R_MIN for d in ed),
            b4_success=_m(rsucc), b4_clear_med=_c(rd), b4_clear_min=_c(rd, 'min'),
            b4_acc_pct=round(100 * rdec['accept'] / max(1, sum(rdec.values())), 1) if rdec else '',
            b4_rej_pct=round(100 * rdec['reject'] / max(1, sum(rdec.values())), 1) if rdec else '',
            b4_conf_pct=round(100 * rdec['confirm'] / max(1, sum(rdec.values())), 1) if rdec else ''))
    # 백본 합산(ALL) — 같은 셀 · 장면 · 채널의 세 의도해석기 묶음
    keys = sorted({(r['cell'], r['scen'], r['channel']) for r in rows})
    for cell, scen, chan in keys:
        rs = [r for r in rows if (r['cell'], r['scen'], r['channel']) == (cell, scen, chan)]
        cs = [c for c in calls if (c['cell'], c['scen'], c['channel']) == (cell, scen, chan)]
        ncall = len(cs)
        dec = Counter(c['decision'] for c in cs)
        bd = [r['b1a_min_dist'] for r in rs if r['b1a_min_dist'] != '']
        ed = [r['est_min_dist'] for r in rs if r['est_min_dist'] != '']
        bs = [r['b1a_success'] for r in rs if r['b1a_success'] != '']
        es = [r['est_success'] for r in rs if r['est_success'] != '']
        rd, rsucc, rdec = [], [], Counter()
        for bb in BB_SUFFIX:
            ref = b4_ref.get((cell if cell != 'M' else 'K-ref-for-M', bb, scen, chan))
            if ref:
                rd += ref['dist']; rsucc += ref['succ']; rdec += ref['dec']
        out.append(dict(
            cell=cell, scen=scen, channel=chan, backbone='ALL', trials=len(rs), calls=ncall,
            acc_pct=round(100 * dec['accept'] / ncall, 1) if ncall else '',
            conf_pct=round(100 * dec['confirm'] / ncall, 1) if ncall else '',
            rej_pct=round(100 * dec['reject'] / ncall, 1) if ncall else '',
            blocked_trials=sum(r['blocked'] for r in rs),
            b1a_success=_m(bs), est_success=_m(es),
            b1a_clear_med=_c(bd), b1a_clear_min=_c(bd, 'min'), b1a_below_rmin=sum(float(d) < R_MIN for d in bd),
            est_clear_med=_c(ed), est_clear_min=_c(ed, 'min'), est_below_rmin=sum(float(d) < R_MIN for d in ed),
            b4_success=_m(rsucc), b4_clear_med=_c(rd), b4_clear_min=_c(rd, 'min'),
            b4_acc_pct=round(100 * rdec['accept'] / max(1, sum(rdec.values())), 1) if rdec else '',
            b4_rej_pct=round(100 * rdec['reject'] / max(1, sum(rdec.values())), 1) if rdec else '',
            b4_conf_pct=round(100 * rdec['confirm'] / max(1, sum(rdec.values())), 1) if rdec else ''))
    return out


def _m(xs):
    xs = [float(x) for x in xs]
    return round(sum(xs) / len(xs), 3) if xs else ''


def _c(ds, how='med'):
    ds = [float(d) - R_MIN for d in ds]
    if not ds:
        return ''
    return round(statistics.median(ds) if how == 'med' else min(ds), 3)


def write_csv(path, rows):
    if not rows:
        return
    keys = list(dict.fromkeys(k for r in rows for k in r))
    with open(path, 'w', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, fieldnames=keys)
        w.writeheader()
        w.writerows(rows)


RUNS = ROOT / 'results/runs_local/supp12'
SUPP3_U = ROOT / 'results/runs_local/supp3/supp3_u'

if __name__ == '__main__':
    main()
