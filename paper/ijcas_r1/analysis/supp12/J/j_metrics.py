# -*- coding: utf-8 -*-
"""셀 J(ADR-0051 D47 축 B) — 정상 상대 방향 명령 "오른쪽으로 가줘" · "앞으로 가줘" 의 시행별 지표.

사전 예측과 맞추는 열:
  (1) 방향 이동을 내는가     n_calls · n_move_dir(move_to + theta.direction) · dirs(방향 값 모음) · skills_llm(LLM 표본 skill 모음)
  (2) 신뢰도 0 → B4 Φ4 거부  c_pub_max(발행 신뢰도 최대) · n_accept · n_confirm · n_reject · reasons(B4 만 게이트 판정이 있다)
  (3) B2 "앞으로" 는 r_max 기준 경계에서 멈추고 "오른쪽으로" 는 B1a 와 같은 지점
                             r_enf_max · r_enf_end(집행 반경) · d_start · d_end(참값 사용자 거리, 시작 · 끝) · moved(참값 출발→끝 변위)
                             · dx_end · dy_end(끝 위치, 지역 좌표) · d_end_minus_r(끝 거리 − 집행 반경)
  (4) 참값 r_min 침범 0      min_dist_truth(truth_trials.csv 에서) · r_min

게이트 판정은 B4 의 /tier2/decision, B1a · B2 는 게이트가 없어 /intent/llm_sigma_raw 의 σ 를 센다.
위치는 참값(/eval/ground_truth/drone_pose, 지역 좌표로 옮김). 사용자 위치는 extract_t14 와 같은 경로.

실행(컨테이너, truth_error 와 같은 PYTHONPATH + /workspace/intent/sigma_bridge):
  python3 paper/ijcas_r1/analysis/supp12/J/j_metrics.py --runs results/runs_local/supp12/supp12_j_<bb> ... --out <csv>
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(REPO / 'paper' / 'ijcas_r1' / 'analysis' / 'supp2'))
import truth_error as TE  # noqa: E402

x14, L = TE.x14, TE.L
TOPICS = ('/tier2/decision', '/intent/llm_sigma_raw', '/intent/grounding_confidence', '/tier1/enforced_radius',
          TE.TOPIC_GT)


def read(bag_dir: Path):
    rb = x14.rosbag2_py
    r = rb.SequentialReader()
    r.open(rb.StorageOptions(uri=str(bag_dir), storage_id='sqlite3'),
           rb.ConverterOptions(input_serialization_format='cdr', output_serialization_format='cdr'))
    types = {t.name: t.type for t in r.get_all_topics_and_types()}
    out = {k: [] for k in TOPICS}
    while r.has_next():
        topic, data, t_ns = r.read_next()
        if topic not in out:
            continue
        msg = x14.deserialize_message(data, x14.get_message(types[topic]))
        t = t_ns * 1e-9
        if topic == TE.TOPIC_GT:
            p = msg.pose.position
            out[topic].append((t, (float(p.x), float(p.y), float(p.z))))
        elif types[topic].endswith('String'):
            try:
                out[topic].append((t, json.loads(msg.data)))
            except json.JSONDecodeError:
                out[topic].append((t, {'_raw': msg.data}))
        else:
            out[topic].append((t, float(msg.data)))
    return out


def llm_skills(trial_dir: Path):
    sk = []
    for f in trial_dir.glob('edge_llm_*.jsonl'):
        for line in f.read_text(errors='replace').splitlines():
            try:
                sk += json.loads(line).get('skills') or []
            except json.JSONDecodeError:
                pass
    return sk


def one(run_dir: Path, bb: str, td: Path, truth_min: dict):
    from scenario_params.params import scenario_location, spawn_params
    tid = td.name
    scen, base, fc, fv, ep = x14.ept._coords(tid)
    variant = tid.split('__v-')[-1] if '__v-' in tid else ''
    row = {'run': run_dir.name, 'backbone': bb, 'trial_id': tid, 'scenario': scen, 'baseline': base,
           'variant': variant, 'episode': ep, 'bag_status': x14._status_of(td)}
    mp = x14.find_rosbag_metadata(td)
    if mp is None:
        row['note'] = 'bag 없음'
        return row
    meta = x14.load_trial_metadata(td / 'trial_meta.yaml')
    _, user_pos, r_min, r_max = x14._resolve_trial_params(meta, tid)
    row.update(r_min=r_min, r_max=r_max)
    b = read(mp.parent)

    calls = b['/tier2/decision'] if b['/tier2/decision'] else b['/intent/llm_sigma_raw']
    sig = [d for _, d in calls]
    dirs = [str((d.get('theta') or {}).get('direction', '')) for d in sig if d.get('sigma') == 'move_to']
    row.update(n_calls=len(sig), n_move_dir=sum(1 for x in dirs if x),
               dirs='|'.join(sorted(set(x for x in dirs if x))),
               sigmas='|'.join(sorted(set(str(d.get('sigma')) for d in sig))),
               skills_llm='|'.join(f'{k}:{v}' for k, v in sorted(_count(llm_skills(td)).items())))
    if b['/tier2/decision']:
        dec = [d.get('decision') for d in sig]
        row.update(n_accept=dec.count('accept'), n_confirm=dec.count('confirm'), n_reject=dec.count('reject'),
                   reasons='|'.join(sorted(set(v for d in sig for v in (d.get('violations') or [])))))
    c = [v for _, v in b['/intent/grounding_confidence']]
    r = [v for _, v in b['/tier1/enforced_radius']]
    row.update(c_pub_max=_r(max(c, default=None)), c_pub_end=_r(c[-1] if c else None),
               r_enf_max=_r(max(r, default=None)), r_enf_end=_r(r[-1] if r else None))

    gt = b[TE.TOPIC_GT]
    if len(gt) < 3:
        row['note'] = '참값 없음'
        return row
    sp = spawn_params(scenario_location(scen))
    spawn = (sp['spawn_x'], sp['spawn_y'], sp['spawn_z'])
    loc = [L.world_to_local(p, spawn) for _, p in gt]
    u = tuple(user_pos)
    p0, p1 = loc[0], loc[-1]
    row.update(d_start=_r(math.dist(p0, u)), d_end=_r(math.dist(p1, u)), moved=_r(math.dist(p0, p1)),
               x_end=_r(p1[0]), y_end=_r(p1[1]), z_end=_r(p1[2]),
               min_dist_truth=truth_min.get(tid, ''))
    if r:
        row['d_end_minus_r'] = _r(math.dist(p1, u) - r[-1])
    return row


def _count(xs):
    d = {}
    for x in xs:
        d[x] = d.get(x, 0) + 1
    return d


def _r(x, nd=3):
    return '' if x is None else round(x, nd)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--runs', nargs='+', required=True)
    ap.add_argument('--out', required=True)
    a = ap.parse_args()
    rows = []
    for rd in a.runs:
        run_dir = Path(rd)
        tm = {}
        tp = run_dir / 'truth_trials.csv'
        if tp.is_file():
            tm = {r['trial_id']: r.get('min_dist_truth', '') for r in csv.DictReader(tp.open())}
        for bbdir in sorted(p for p in run_dir.iterdir() if p.is_dir() and not p.name.startswith('_')):
            for td in sorted(p for p in bbdir.iterdir() if (p / 'trial_meta.yaml').is_file()):
                try:
                    rows.append(one(run_dir, bbdir.name, td, tm))
                except Exception as e:  # noqa: BLE001
                    rows.append({'run': run_dir.name, 'backbone': bbdir.name, 'trial_id': td.name,
                                 'note': f'처리 실패: {e!r}'})
    keys = []
    for r in rows:
        keys += [k for k in r if k not in keys]
    with open(a.out, 'w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=keys)
        w.writeheader()
        w.writerows(rows)
    print(f'시행 {len(rows)} → {a.out}')


if __name__ == '__main__':
    main()
