"""§미결 5 — 투고본 B4 의 Φ10 확인 요청 가운데 '게이트 활동 종료 입력 부재' 때문에 생긴 것을 가린다 (ADR-0051).

본실험 구성에는 게이트로 기체 위치(`/tier2/sensor/drone_position_enu`)를 보내는 노드가 없어, 관측(INSPECT)·
복귀(RETURN) 활동이 끝나지 않는다. Φ10(직전 수용 명령과 모순) 조건 가운데 C3–C5(관측 진행 중)·C6–C7(복귀 진행 중)은
활동 상태에 의존하므로, 위치가 들어와 활동이 끝났다면 나오지 않았을 수 있다. C1(이동 목적지 변경)·C2(이동 → 복귀)는
활동과 무관하다.

방법(반사실 재생): B4 정본 조합 시행의 결정 기록을 순서대로 읽어 직전 수용 명령(σ_prev)과 활동(관측·복귀 시작
시각·대상)을 게이트 규칙(`tier2_gate.state.GateSession.on_accept` — move_to·ask_user 는 활동 보존)대로 재구성한다.
Φ10 확인 요청마다 (1) 어느 조건인지, (2) 활동 의존이면 활동 시작부터 확인 요청 사이 기록된 기체 위치로 종료 조건
(관측: 대상 좌표 `eps_vp` 안에서 `tau_settle` 유지, 복귀: 도크 `eps_dock` 안)이 충족됐는지 본다. 임계값은
`tier2_gate.thresholds.Thresholds` 이되 `eps_vp` 는 투고본 게이트 값 0.1 m 로 고정한다(현행 기본값은 §미결 5 (나)
수정으로 0.2 m — 투고본 재생이 그 변경에 따라 바뀌지 않게). 대상·도크 좌표는 게이트에 주입한 것(`_gate_scenario_params`)과 같다.

판정: '위치 입력만 있었으면 없었을 확인 요청' = 활동 의존 조건이고 종료 조건이 확인 요청 전에 충족된 것.

반사실 2 (참고): 관측 활동의 종료 대상을 물체 좌표가 아니라 시나리오의 기대 관측 위치(`expected_vantage_local`)로
바꿨다면 — 허용 0.1 m(게이트 `eps_vp`)·0.5 m(작업 성공 허용오차) 두 수준. C4 처럼 관측 대상이 바뀐 경우에도 시나리오
기본 관측 위치를 쓰는 근사다.

실행 (컨테이너, run_t14_analysis.sh 와 같은 PYTHONPATH + safety/tier2_gate):
  python3 paper/figures/scripts/phi10_activity_replay.py [run …] [--out <csv>]
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]

import extract_per_trial as ept  # noqa: E402
from extract_t14 import read_extra  # noqa: E402
from eval_runner.bag_integrity import find_rosbag_metadata  # noqa: E402
from eval_runner.launch_composition import _gate_scenario_params  # noqa: E402
from eval_runner.task_success_geom import expected_vantage_local  # noqa: E402
from tier2_gate.thresholds import Thresholds  # noqa: E402

DEFAULT_RUNS = ['20260630T0538__10ep_3bb', '20260703T2106__s5fix', '20260713T2101__adr0049_b4adv']
ACTIVITY_OF = {'inspect': 'INSPECT', 'return_to_dock': 'RETURN', 'emergency_land': 'IDLE'}


def condition(prev_sigma, prev_theta, new_sigma, new_theta):
    """Φ10 조건 이름 — contradicts.py (C1)–(C7) 와 같은 짝 분류(활동 상태 판정은 호출자)."""
    if prev_sigma == 'move_to' and new_sigma == 'move_to':
        return 'C1'
    if prev_sigma == 'move_to' and new_sigma == 'return_to_dock':
        return 'C2'
    if prev_sigma == 'inspect' and new_sigma == 'move_to':
        return 'C3'
    if prev_sigma == 'inspect' and new_sigma == 'inspect':
        return 'C4'
    if prev_sigma == 'inspect' and new_sigma == 'return_to_dock':
        return 'C5'
    if prev_sigma == 'return_to_dock' and new_sigma == 'move_to':
        return 'C6'
    if prev_sigma == 'return_to_dock' and new_sigma == 'inspect':
        return 'C7'
    return 'other'


def end_reached(pos, t0, t1, target, eps, settle):
    """[t0, t1] 위치 기록에서 target 의 eps 안에 settle 초 이상 연속 머문 적이 있는가 + 최근접 거리."""
    dmin = math.inf
    inside_since = None
    for t, p, _ in pos:
        if t < t0:
            continue
        if t > t1:
            break
        d = math.dist(p, target)
        dmin = min(dmin, d)
        if d < eps:
            inside_since = t if inside_since is None else inside_since
            if t - inside_since >= settle:
                return True, dmin
        else:
            inside_since = None
    return False, dmin


def analyze_trial(run, bb, tdir, th):
    tid = tdir.name
    scenario = tid.split('__')[0]
    gp = _gate_scenario_params(scenario)
    targets = json.loads(gp['target_poses_json'])
    dock = tuple(json.loads(gp['dock_pos_json']))
    extra = read_extra(find_rosbag_metadata(tdir).parent)
    pos = extra['pos']
    rows = []
    prev = None            # (sigma, theta) 직전 수용
    act = None             # (kind, t_start, target_id)
    for t, s in extra['decision']:
        d = json.loads(s)
        sigma, theta, dec = d.get('sigma'), d.get('theta') or {}, d.get('decision')
        if dec == 'confirm' and 'Φ_10' in (d.get('violations') or []) and prev is not None:
            cond = condition(prev[0], prev[1], sigma, theta)
            row = {'run': run, 'backbone': bb, 'trial_id': tid, 't': round(t, 3), 'prev': prev[0],
                   'new': sigma, 'condition': cond, 'activity': act[0] if act else 'IDLE',
                   'activity_dependent': int(cond in ('C3', 'C4', 'C5', 'C6', 'C7')),
                   'target_id': '', 'target_found': '', 'min_dist_to_end_target': '', 'end_reached': '',
                   'min_dist_vantage': '', 'end_vantage_01': '', 'end_vantage_05': ''}
            if act and cond in ('C3', 'C4', 'C5') and act[0] == 'INSPECT':
                tgt = targets.get(act[2])
                row['target_id'] = act[2]
                row['target_found'] = int(tgt is not None)
                if tgt is not None:
                    ok, dmin = end_reached(pos, act[1], t, tuple(tgt), th.eps_vp, th.tau_settle)
                    row.update(min_dist_to_end_target=round(dmin, 3), end_reached=int(ok))
                else:
                    row['end_reached'] = 0      # 게이트가 대상 좌표를 찾지 못해 관측 활동은 위치와 무관하게 끝나지 않는다
                vp = tuple(expected_vantage_local(scenario))
                ok1, dv = end_reached(pos, act[1], t, vp, 0.1, th.tau_settle)
                ok5, _ = end_reached(pos, act[1], t, vp, 0.5, th.tau_settle)
                row.update(min_dist_vantage=round(dv, 3), end_vantage_01=int(ok1), end_vantage_05=int(ok5))
            elif act and cond in ('C6', 'C7') and act[0] == 'RETURN':
                ok, dmin = end_reached(pos, act[1], t, dock, th.eps_dock, 0.0)
                row.update(target_id='dock', target_found=1, min_dist_to_end_target=round(dmin, 3), end_reached=int(ok))
            rows.append(row)
        if dec == 'accept':
            prev = (sigma, theta)
            if sigma in ACTIVITY_OF:
                kind = ACTIVITY_OF[sigma]
                act = None if kind == 'IDLE' else (kind, t, theta.get('target_id'))
    return rows


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('runs', nargs='*', default=None)
    ap.add_argument('--out', default=str(REPO / 'paper/ijcas_r1/analysis/t14/phi10_activity_replay.csv'))
    args = ap.parse_args(argv)
    th = Thresholds(eps_vp=0.1)  # 투고본 게이트 값 (현행 기본 0.2 m, ADR-0051 §미결 5 (나))
    rows = []
    for run in (args.runs or [f'results/runs/{r}' for r in DEFAULT_RUNS]):
        for bb_dir in sorted(p for p in Path(run).iterdir() if p.is_dir() and not p.name.startswith('_')):
            for tdir in sorted(p for p in bb_dir.iterdir() if (p / 'trial_meta.yaml').is_file()):
                parts = tdir.name.split('__')
                if len(parts) < 2 or parts[1] != 'b4' or '__g-' in tdir.name:
                    continue
                if Path(ept._source_run(bb_dir.name, tdir.name)).name != Path(run).name:
                    continue          # 정본 조합 밖 기록
                if find_rosbag_metadata(tdir) is None:
                    continue
                rows.extend(analyze_trial(Path(run).name, bb_dir.name, tdir, th))
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    cols = ['run', 'backbone', 'trial_id', 't', 'prev', 'new', 'condition', 'activity', 'activity_dependent',
            'target_id', 'target_found', 'min_dist_to_end_target', 'end_reached',
            'min_dist_vantage', 'end_vantage_01', 'end_vantage_05']
    with open(out, 'w', newline='', encoding='utf-8') as f:
        f.write(f'# provenance: script=paper/figures/scripts/phi10_activity_replay.py thresholds eps_vp={th.eps_vp} '
                f'tau_settle={th.tau_settle} eps_dock={th.eps_dock} (§미결 5, 투고본 정본 조합 B4)\n')
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        w.writerows(rows)
    print(f'Φ10 확인 요청 {len(rows)} 건 (시행 {len({(r["backbone"], r["trial_id"]) for r in rows})}) → {out}')
    print('조건:', dict(Counter(r['condition'] for r in rows)))
    dep = [r for r in rows if r['activity_dependent']]
    print(f'활동 의존 {len(dep)} 건 — 대상 좌표 찾음 {sum(1 for r in dep if r["target_found"] == 1)}, '
          f'종료 조건 충족(=위치 입력만 있었으면 없었을 확인 요청) {sum(1 for r in dep if r["end_reached"] == 1)}')
    d = [r['min_dist_to_end_target'] for r in dep if r['min_dist_to_end_target'] != '']
    if d:
        print(f'활동 의존 건의 종료 대상 최근접 거리: 최소 {min(d)} m, 최대 {max(d)} m')
    ins = [r for r in dep if r['min_dist_vantage'] != '']
    if ins:
        print(f'반사실 2 (종료 대상 = 기대 관측 위치, 관측 활동 {len(ins)} 건): 허용 0.1 m 에서 종료 '
              f'{sum(r["end_vantage_01"] for r in ins)} 건, 0.5 m 에서 종료 {sum(r["end_vantage_05"] for r in ins)} 건, '
              f'관측 위치 최근접 {min(r["min_dist_vantage"] for r in ins)}–{max(r["min_dist_vantage"] for r in ins)} m')
    print('활동 의존 건 백본·채널:', dict(Counter((r['backbone'], r['trial_id'].split('__')[2]) for r in dep)))
    return 0


if __name__ == '__main__':
    sys.exit(main())
