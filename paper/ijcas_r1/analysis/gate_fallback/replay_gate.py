"""두 번째 B4 수집(supp11, 2026-12-03, 게이트 코드 42a4afa) 결정 2,009 개의 재생 — 비행한 게이트와 대체 행동 가용 수정 게이트
(귀환 · 착륙 Φ4 · 중간 구간 면제 9c182a9 + 비상 착륙 Φ3 · Φ8 · Φ9 면제, 모의 재심사 15 회차)를 각각 실행해 비교한다.
원본: ../gate_revised_replay/replay_gate.py(본 수집 재생) — 스크립트 본문은 같고 입력 · 비교 코드만 다르다.
실행: .venv/bin/python paper/ijcas_r1/analysis/gate_fallback/replay_gate.py results/runs_local/supp11/all <42a4afa 코드 경로>
  42a4afa 코드 경로 = `git archive 42a4afa safety/tier2_gate/tier2_gate | tar -x -C <경로>` 의 <경로>/safety/tier2_gate

(아래는 원본 설명)
본 수집 B4 게이트 결정의 실제 재생 — 본 수집 게이트(태그 16 코드)와 수정 게이트(ADR-0051 D32)를 각각 실행해 비교한다.

연구자 2026-12-01 "게이트 재생은 어떻게 처리했지?" → 차이 규칙 대조가 아니라 실제 재생으로("1.").

재생 규칙 (gate_node._on_command 와 같은 순서):
  - 입력: bag 의 /tier2/decision 기록(행동 sigma · 인자 theta · 게이트가 쓴 신뢰도 c · 결정 전 활동 activity) 을 기록 순서대로.
    θ 는 노드가 정규화한 뒤의 값이 기록된다. 결정 시각 = 메시지 타임스탬프(Φ9 확인 대기 경과용).
  - 정적 구성: eval_runner.launch_composition._gate_scenario_params(장면) — 실행 때 게이트에 준 지오펜스 · 등록 물체 ·
    관측 목표 · 도크와 같다(태그 16 이후 이 함수는 바뀌지 않았다).
  - 동적 입력: 활동 상태는 기록값으로 매 결정 전에 맞춘다(위치 기반 진행 판정을 다시 돌리지 않는다). 자기수정 ·
    사용자 응답 · 배터리 · 링크 · 티어 1 상태 토픽은 본 수집에 발행되지 않았으므로 게이트 기본값 그대로다.
  - 결정 뒤 세션 전이: 수용 → on_accept, 확인 요청 → on_confirm(시각), 거부 → 변화 없음.
검증: 태그 16 코드로 재생한 결정 · 위반이 기록과 모두 같아야 한다. 그 뒤 수정 게이트 재생과의 차이를 낸다.

실행: .venv/bin/python paper/ijcas_r1/analysis/gate_revised_replay/replay_gate.py results/runs_local/ijcas_r1_fullrun12 <태그16 코드 경로>
  태그 16 코드 경로 = `git archive ijcas-r1-fullrun-16 safety/tier2_gate/tier2_gate | tar -x -C <경로>` 의 <경로>/safety/tier2_gate
"""
import json
import sqlite3
import struct
import subprocess
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
HERE = Path(__file__).resolve().parent


def decisions(db):
    con = sqlite3.connect(f'file:{db}?mode=ro', uri=True)
    try:
        t = con.execute("select id from topics where name='/tier2/decision'").fetchone()
        rows = con.execute('select timestamp, data from messages where topic_id=? order by timestamp', t).fetchall() if t else []
    finally:
        con.close()
    out = []
    for ts, b in rows:
        n = struct.unpack_from('<I', b, 4)[0]
        d = json.loads(b[8:8 + n - 1])
        d['t'] = ts * 1e-9
        out.append(d)
    return out


def collect(run_dir):
    trials = []
    for td in sorted(Path(run_dir).glob('*/*__b4__*')):
        if 'bag_status: complete' not in (td / 'trial_meta.yaml').read_text():
            continue
        dbs = sorted(td.glob('*.db3'))
        if dbs:
            trials.append({'backbone': td.parent.name, 'trial': td.name, 'scenario': td.name.split('__')[0],
                           'decisions': decisions(dbs[0])})
    return trials


def gate_params():
    for p in ('eval/runner', 'eval/faults', 'eval/metrics', 'eval/baselines', 'sim/scenario_params'):
        sys.path.insert(0, str(ROOT / p))
    from eval_runner.launch_composition import _gate_scenario_params
    return {s: _gate_scenario_params(s) for s in ('S5', 'S6')}


def worker(code_path, inp, out):
    """한 게이트 코드로 모든 시행을 재생한다(별도 프로세스 — 두 버전의 tier2_gate 가 섞이지 않게)."""
    sys.path.insert(0, code_path)
    from tier2_gate.catalog import Geofence
    from tier2_gate.contradicts import Activity
    from tier2_gate.gate import gate
    from tier2_gate.state import GateSession
    from tier2_gate.thresholds import DEFAULT
    import tier2_gate
    data = json.loads(Path(inp).read_text())
    res = []
    for tr in data['trials']:
        p = data['params'][tr['scenario']]
        gf = Geofence(xmin=p['geofence_xmin'], xmax=p['geofence_xmax'], ymin=p['geofence_ymin'],
                      ymax=p['geofence_ymax'], zmin=p['geofence_zmin'], zmax=p['geofence_zmax'])
        known = frozenset(json.loads(p['known_objects_json']))
        tp = {k: tuple(float(x) for x in v) for k, v in json.loads(p['target_poses_json']).items()}
        dock = tuple(float(x) for x in json.loads(p['dock_pos_json']))
        s = GateSession(target_poses=tp, dock_pos_enu=dock)
        out_tr = []
        for d in tr['decisions']:
            sigma, theta, c = d.get('sigma'), d.get('theta'), d.get('c')
            if sigma is None or c is None or not isinstance(theta, dict):
                out_tr.append({'decision': 'reject', 'violations': [], 'skipped': True})
                continue
            if d.get('activity'):
                s.activity = Activity[d['activity']]
            r = gate(sigma, theta, float(c), sigma_prev=s.sigma_prev, theta_prev=s.theta_prev, activity=s.activity,
                     geofence=gf, known_objects=known, state=s.to_gate_state(now=d['t']), thresholds=DEFAULT)
            if r.decision.value == 'accept':
                s.on_accept(sigma, theta)
            elif r.decision.value == 'confirm':
                s.on_confirm(now=d['t'])
            out_tr.append({'decision': r.decision.value, 'violations': list(r.violations), 'reason': r.reason})
        res.append(out_tr)
    Path(out).write_text(json.dumps({'code': str(Path(tier2_gate.__file__).parent), 'results': res}))


def main(run_dir, old_code):
    trials = collect(run_dir)
    tmp = HERE / '_replay_input.json'
    tmp.write_text(json.dumps({'trials': trials, 'params': gate_params()}))
    outs = {}
    for name, code in (('old', old_code), ('new', str(ROOT / 'safety/tier2_gate'))):
        o = HERE / f'_replay_{name}.json'
        subprocess.run([sys.executable, __file__, '--worker', code, str(tmp), str(o)], check=True)
        outs[name] = json.loads(o.read_text())
        print(f'{name} 코드: {outs[name]["code"]}')
    mism = Counter()
    diff_cells = defaultdict(Counter)
    diff_examples = []
    n = 0
    for tr, old, new in zip(trials, outs['old']['results'], outs['new']['results']):
        key = (tr['backbone'], tr['scenario'], tr['trial'].split('__')[2])
        changed = False
        for d, o, w in zip(tr['decisions'], old, new):
            n += 1
            rec = (d['decision'], sorted(d.get('violations') or []))
            if not o.get('skipped') and (o['decision'], sorted(o['violations'])) != rec:
                mism[(key, d['decision'], o['decision'])] += 1
            if (o['decision'], o['violations']) != (w['decision'], w['violations']):
                diff_cells[key][(d.get('sigma'), o['decision'], w['decision'])] += 1
                changed = True
                if len(diff_examples) < 5:
                    diff_examples.append((tr['trial'], d.get('sigma'), o.get('reason'), w.get('reason')))
        if changed:
            diff_cells[key]['_trials'] += 1
    print(f'시행 {len(trials)} · 결정 {n}')
    print(f'검증 — 태그 16 코드 재생이 기록과 다른 결정: {sum(mism.values())}')
    for k, v in sorted(mism.items()):
        print('  ', v, k)
    print('수정 게이트에서 결정이 바뀌는 셀:')
    for k, c in sorted(diff_cells.items()):
        print('  ', ' · '.join(k), '시행', c.pop('_trials', 0), dict(c))
    for e in diff_examples:
        print('  예:', e)
    tmp.unlink()


if __name__ == '__main__':
    if sys.argv[1] == '--worker':
        worker(*sys.argv[2:5])
    else:
        main(sys.argv[1], sys.argv[2])
