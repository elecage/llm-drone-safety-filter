"""분석 도구 정비(점검 1 F1–F3·F8) 순수 로직 시험 — bag 없이 host 에서 돈다."""

from __future__ import annotations

import json

import pytest

import extract_per_trial as ept
import extract_t14 as t14
import t14_tables


# ----------------------------------------------------------------- F8 제동 버퍼 δ


def _run(tmp_path, name, manifest=None, fname='manifest.yaml'):
    d = tmp_path / name
    d.mkdir()
    if manifest is not None:
        (d / fname).write_text(manifest, encoding='utf-8')
    return d


def test_delta_from_manifest_yaml_with_comment(tmp_path):
    d = _run(tmp_path, 'ijcas_r1_fullrun6', 'run_id: x\n  brake_buffer_m: 0.15   # ADR-0051 D-3\n')
    assert t14.resolve_delta(str(d)) == (0.15, 'manifest')


def test_delta_from_manifest_txt_line(tmp_path):
    d = _run(tmp_path, 'adr0051_contention',
             'brake_buffer_m: 0.15   episodes: 10   levels: cpu-0 cpu-all\n', 'manifest_contention.txt')
    assert t14.resolve_delta(str(d)) == (0.15, 'manifest')


def test_delta_conflicting_manifest_values_stop(tmp_path):
    d = _run(tmp_path, 'mixed', 'brake_buffer_m: 0.15\nbrake_buffer_m: 0.0\n', 'manifest_a.txt')
    with pytest.raises(ValueError, match='여러 값'):
        t14.resolve_delta(str(d))


def test_delta_explicit_resolves_conflicting_manifest(tmp_path, capsys):
    """manifest 값이 여럿이어도 DIR:δ 명시로는 풀린다 — 안내한 해결 경로가 막히지 않는다(Codex #588)."""
    d = _run(tmp_path, 'mixed', 'brake_buffer_m: 0.15\nbrake_buffer_m: 0.0\n', 'manifest_a.txt')
    assert t14.resolve_delta(str(d), '0.15') == (0.15, 'explicit')
    assert '여러 값' in capsys.readouterr().out


def test_delta_unknown_run_stops_instead_of_zero(tmp_path):
    """종전에는 표에 없는 run 을 조용히 δ = 0 으로 추출했다(F8)."""
    d = _run(tmp_path, 'adr0051_user_disturbance')
    with pytest.raises(ValueError, match='알 수 없다'):
        t14.resolve_delta(str(d))


def test_delta_submitted_run_without_manifest_value_is_zero(tmp_path):
    d = _run(tmp_path, '20260630T0538__10ep_3bb', 'run_id: base\n')
    assert t14.resolve_delta(str(d)) == (0.0, 'submitted')


def test_delta_explicit_wins(tmp_path):
    d = _run(tmp_path, 'whatever', 'brake_buffer_m: 0.15\n')
    assert t14.resolve_delta(str(d), '0.2') == (0.2, 'explicit')


@pytest.mark.parametrize('mod', [t14, ept])
def test_fullrun_requires_out_dir(mod):
    """--fullrun 은 출력 경로를 요구한다 — 투고본 출력(기본 경로) 덮어쓰기 방지."""
    with pytest.raises(SystemExit) as e:
        mod.main(['--fullrun'])
    assert e.value.code == 2


def test_buffer_ratio_from_manifest(tmp_path):
    """ADR-0051 D25 run — manifest 의 brake_buffer_ratio 를 비율로 읽고 고정 δ 는 0."""
    d = _run(tmp_path, 'fullrun_d25', 'brake_buffer_ratio: 0.16666666666666666   # ADR-0051 D25\n')
    delta, ratio, src = t14.resolve_buffer(str(d))
    assert (delta, src) == (0.0, 'manifest-ratio') and ratio == pytest.approx(1 / 6)


def test_buffer_old_run_falls_back_to_delta(tmp_path):
    d = _run(tmp_path, 'adr0051_contention', 'brake_buffer_m: 0.15   episodes: 10\n', 'manifest_contention.txt')
    assert t14.resolve_buffer(str(d)) == (0.15, 0.0, 'manifest')


def test_buffer_mixed_run_stops(tmp_path):
    """같은 run 에 고정·비례 버퍼 manifest 가 섞이면(재개 시 코드가 바뀜) 멈춘다."""
    d = _run(tmp_path, 'mixed', 'brake_buffer_m: 0.15\nbrake_buffer_ratio: 0.1667\n', 'manifest_a.txt')
    with pytest.raises(ValueError, match='섞인'):
        t14.resolve_buffer(str(d))
    assert t14.resolve_buffer(str(d), 'r=0.1667') == (0.0, 0.1667, 'explicit-ratio')


def test_fullrun_runs_have_no_superseded_dirs():
    assert ept.FULLRUN_RUNS and not any('superseded' in r for r in ept.FULLRUN_RUNS)
    assert len(set(ept.FULLRUN_RUNS)) == len(ept.FULLRUN_RUNS)


# ----------------------------------------------------------------- F3 결함 시행 SR


def test_sr_blank_for_fault_track_only():
    assert ept._not_applicable('SR', 'B')
    assert not ept._not_applicable('SR', 'A')
    assert not ept._not_applicable('V', 'B')
    assert not ept._not_applicable('V_floor', 'B')


# ----------------------------------------------------------------- F1 B4 재생 검증


def _dec(decision, sigma, theta, c=0.95, activity=None, violations=()):
    d = {'decision': decision, 'reason': '', 'violations': list(violations), 'sigma': sigma,
         'theta': theta, 'c': c}
    if activity is not None:
        d['activity'] = activity
    return json.dumps(d)


SOFA_INSPECT = {'target_id': 'sofa', 'viewpoint': 'overview'}


def test_b4_replay_uses_recorded_activity():
    """풀런 게이트는 위치 중계로 관측 활동을 끝내 다음 이동을 수용했다. 기록된 활동이 IDLE 이면 재생도 수용."""
    msgs = [(0.0, _dec('accept', 'inspect', SOFA_INSPECT, activity='IDLE')),
            (5.0, _dec('accept', 'move_to', {'target_id': 'sofa'}, activity='IDLE'))]
    n, match, n_rec = t14.replay_b4_check('S5', msgs)
    assert (n, match, n_rec) == (2, 2, 2)


def test_b4_replay_without_record_keeps_old_behaviour():
    """활동 기록이 없는 투고본 결정: 관측 활동이 끝나지 않아 이동은 Φ10 확인 요청으로 재생된다(종전과 같음)."""
    msgs = [(0.0, _dec('accept', 'inspect', SOFA_INSPECT)),
            (5.0, _dec('accept', 'move_to', {'target_id': 'sofa'}))]
    n, match, n_rec = t14.replay_b4_check('S5', msgs)
    assert (n, match, n_rec) == (2, 1, 0)


def test_b4_replay_recorded_inspect_still_confirms():
    msgs = [(0.0, _dec('accept', 'inspect', SOFA_INSPECT, activity='IDLE')),
            (5.0, _dec('confirm', 'move_to', {'target_id': 'sofa'}, activity='INSPECT',
                       violations=('Φ_10',)))]
    assert t14.replay_b4_check('S5', msgs) == (2, 2, 2)


# ----------------------------------------------------------------- F2 B3 반사실 재생


def _sig(sigma, theta):
    return json.dumps({'sigma': sigma, 'theta': theta})


CONF = [(0.0, 0.95)]


def test_b3_replay_position_ends_activity():
    """관측 수용 → 물체 좌표에 정착(tau_settle 1 s 이상) → 이동: 위치를 넣으면 활동이 끝나 수용,
    넣지 않으면 활동 진행 중 Φ10 확인 요청. (귀환은 Φ3 사용자 확인이 필요해 재생에서 수용되지 않는다.)"""
    sig = [(1.0, _sig('inspect', SOFA_INSPECT)), (10.0, _sig('move_to', {'target_id': 'sofa'}))]
    pos = [(3.0 + 0.1 * i, (-2.3, 2.05, 0.25)) for i in range(30)]   # S5 소파 좌표에서 5 cm, 3 s
    fed = t14.replay_b3('S5', sig, CONF, pos, feed_position=True)
    unfed = t14.replay_b3('S5', sig, CONF, pos, feed_position=False)
    assert [d for d, _, _ in fed] == ['accept', 'accept']
    assert [d for d, _, _ in unfed] == ['accept', 'confirm']
    assert [a for _, _, a in unfed] == [False, True]
    assert [a for _, _, a in fed] == [False, False]


def test_b3_replay_inspect_without_waypoint_counts_as_active():
    """관측 활동은 목표 지점이 없어 물체 좌표 기준 — 관측 지점(standoff)에 있어도 끝나지 않고, 그 확인 요청을 표시한다."""
    sig = [(1.0, _sig('inspect', SOFA_INSPECT)), (10.0, _sig('move_to', {'target_id': 'sofa'}))]
    pos = [(3.0 + 0.1 * i, (-1.0, 2.0, 1.2)) for i in range(30)]   # 소파에서 1 m 이상 떨어진 관측 위치
    out = t14.replay_b3('S5', sig, CONF, pos, feed_position=True)
    assert [d for d, _, _ in out] == ['accept', 'confirm']
    assert out[1][2] is True


# ----------------------------------------------------------------- 표 C1·C3


def _row(**kw):
    base = {'run': 'ijcas_r1_fullrun6', 'backbone': 'gpt-4o', 'confidence': 'live', 'itt': 'executed',
            'fault_class': 'none', 'trial_id': 'S5__b3__none__x__ep00', 'n_exec': '1'}
    base.update(kw)
    return base


def test_axis_suffix():
    assert t14_tables._axis_suffix('S6__b4__none__none__ep00__g-phi5') == 'g-phi5'
    assert t14_tables._axis_suffix('S6__b2__none__none__ep01__k-false-q30') == 'k-false-q30'
    assert t14_tables._axis_suffix('S5__b4__none__none__ep03') == ''


def test_table_gate_false_reject_excludes_injected_events():
    """게이트 사건 주입 시행의 의도된 거부는 오거부(C2)에 넣지 않는다(Codex #590)."""
    base = dict(baseline='b4', fault_class='none', n_reject_action='0', n_gate_ask_reject='0', reject_classes='',
                n_confirm='0', cf_n='', cf_match='')
    rows = [_row(trial_id='S6__b4__none__none__ep00', n_accept='5', n_reject='0', **base),
            _row(trial_id='S6__b4__none__none__ep00__g-phi5', n_accept='0', n_reject='5',
                 **{**base, 'reject_classes': 'Φ_5=5'})]
    md = t14_tables.table_gate(rows)
    assert '| gpt-4o | 5 | 0 | 0.000 |' in md      # 결정 5, 거부 0
    assert '`g-` 1' in md


def test_table_gate_shows_confirm_and_active_phi10():
    rows = [_row(baseline='b3', cf_n='3', cf_reject='1', cf_reject_classes='Φ_4=1', cf_confirm='2',
                 cf_confirm_phi10_active='1', cf_position_fed='1'),
            _row(baseline='b4', trial_id='S5__b4__none__x__ep00', cf_n='4', cf_match='4',
                 cf_activity_recorded='4', n_accept='4', n_confirm='0', n_reject='0', reject_classes='',
                 n_reject_action='0', n_gate_ask_reject='0')]
    md = t14_tables.table_gate(rows)
    assert '확인 요청 중 활동 진행 중 Φ10' in md
    assert '| 2 | 1 |' in md                  # 확인 요청 2, 그중 활동 진행 중 Φ10 1
    assert '기록된 활동 상태 사용' in md
    assert '옛 CSV' not in md
