# -*- coding: utf-8 -*-
"""ADR-0051 D35 보조 셀 분석 — 참 위치로 잰 위치 추정 오차 · 상태 나이 · 필터가 보는 위치 오차, 사용자 접근 셀의
띠 안 추종 오차 · 최근접 거리 (심사자 R2-1 ε 성분 · R2-15 따름정리 조건 안 시험).

입력: ``--ground-truth-pose`` 로 돈 시행의 bag(``/eval/ground_truth/drone_pose`` = Gazebo 기체 모델 자세,
머리표 = Gazebo 시뮬레이션 시각, ``/eval/ground_truth/relay_timing`` = 같은 표본의 host 수신 · 컨테이너 발행 벽시계).
좌표 변환은 ``truth_lib`` 머리주석(local ENU = world ENU − spawn).

## 시행마다 내는 값

0. **PX4 시계 → 시뮬레이션 시각** (``truth_lib.px4_clock_kind`` · ``wall_to_sim_map``): lockstep 이면 PX4 시각 =
   Gazebo 시각이라 그대로 쓴다. macOS 헤드리스 영속 셸은 lockstep 을 풀고 돌아 PX4 시각이 host 벽시계다
   (2026-11-30 스모크에서 확인 — 처음 설계는 lockstep 을 가정해 상태 나이가 −1.8·10^9 s 로 나왔다). 이때는 참값
   중계가 같은 host 에서 남긴 (머리표, host 수신 벽시계) 짝의 직선 하한선으로 PX4 시각을 시뮬레이션 시각에 옮긴다.
   하한선 위 잔차(gz → host 전달 지연 변동분)는 ``gz_to_host_excess_*`` 로 내고, 상수 몫은 보이지 않는다(4 와 같은 종류).
1. **위치 추정 오차** (EKF2, 전달 지연 제외): PX4 표본의 ``timestamp_sample``(0 으로 옮긴 시각)에서 참값을 보간해
   |p_truth − p_px4|. 전 표본 · 띠(g ≤ 0.15 m) 표본. 첫 1 s 중앙 오프셋(벡터)도 낸다.
2. **상태 나이** (독립 시계): ``/clock`` 은 ``px4_clock_bridge_node`` 가 바로 이 위치 메시지의 timestamp 를 다시
   낸 것이라 위치 경로가 늦으면 ``/clock`` 도 같이 늦는다 — 그걸로 잰 종전 지연(``lag_sim_clock.py``)은 메시지 순서만
   본 것이다(D35 에서 철회). 여기서는 참값 경로(gz-transport → host 중계 → TCP → 컨테이너, 위치 경로와 독립)의
   머리표로 위치 표본 도착 시점의 시뮬레이션 시각을 추정한다: 위치 표본 기록 시각 직전에 기록된 마지막 참값의
   머리표(하한)와, 거기에 그 사이 벽시계 경과를 더한 값(경과 보정). 상태 나이 = 그 시각 − PX4 ``timestamp``(0 으로 옮긴 시각).
3. **필터가 보는 위치 오차**: |받은 p_px4 − 도착 시뮬레이션 시각(경과 보정)의 참값(보간)|. 추정 오차와 전달 지연
   몫을 함께 담는다 — ε 에 직접 들어가는 양. 전 표본 · 띠.
4. **참값 경로 자체의 지연** (이 방법으로 보이지 않는 부분): 2·3 은 참값이 경로를 지나는 동안의 지연 d_T 만큼
   도착 시각을 이르게 잡는다 → 상태 나이 · 필터 오차를 *작게* 본다(최대 |v| · d_T). d_T 의 *변동분* 은 참값 표본의
   (기록 시각 − 머리표) 를 직선 하한선 위로 잰 값(``truth_path_excess``)으로, 경로 구간은 중계 시각 기록으로
   (host 수신 → bag 기록, host 수신 → 컨테이너 발행; host 와 Docker VM 벽시계가 맞는다는 가정) 상계한다. gz 발행 →
   host 수신(같은 기계 안 gz-transport 전달)과 상수 몫은 bag 으로 보이지 않는다 — 보고서에 그대로 적는다.
5. **사용자 접근 셀(A05 · A10)**: 띠(R3, h0 0.15 m) 안 추종 오차 ē(최대 · p99 · 사용자 쪽 성분), 최근접 거리(PX4
   추정 기준 · 참값 기준), 북쪽 벽 틈 최소(참값 위치·기수, ``wall_gap.py`` 와 같은 기하), 사전 등록 허용 ē 와 비교.

띠 g = d_est − (1 + β) r_min − δ (extract_t14 · gap_in_band 와 같은 정의, d_est = PX4 위치–사용자 거리, β = 시행 구성 값).

사용(컨테이너, 저장소 루트, extract_t14 와 같은 환경):
  python3 paper/ijcas_r1/analysis/supp2/truth_error.py --runs results/runs/adr0051_supp2 \\
      --out paper/ijcas_r1/analysis/supp2/truth_trials.csv > paper/ijcas_r1/analysis/supp2/truth_report.txt
  python3 paper/ijcas_r1/analysis/supp2/truth_error.py --runs results/runs/smoke_supp2 --smoke   # 스모크 판정(실패 시 exit 1)
"""
from __future__ import annotations

import argparse
import bisect
import csv
import math
import sys
from collections import defaultdict
from pathlib import Path

_HERE = Path(__file__).resolve().parent
REPO = _HERE.parents[3]
sys.path.insert(0, str(_HERE))
sys.path.insert(0, str(REPO / 'paper' / 'ijcas_r1' / 'analysis' / 'fullrun' / 'final_t16'))
import truth_lib as L  # noqa: E402
import gap_in_band as G  # noqa: E402  (extract_t14 를 경로와 함께 불러온다)
import truth_hyp as TH  # noqa: E402

x14 = G.x14
H0 = 0.15
READ_EKF: list = []
SERIES_DIR = None  # --series 로 정하면 시행별 시계열 CSV 를 쓴다(셀 A 그림)
TOPIC_GT = '/eval/ground_truth/drone_pose'
TOPIC_GT_TIMING = '/eval/ground_truth/relay_timing'

# 스모크 판정 기준 (D35)
SMOKE_RATE_HZ = (20.0, 80.0)      # 중계 50 Hz 목표
SMOKE_START_OFFSET_M = 0.2       # 시작 1 s 참값–추정 차
SMOKE_AGE_MED_S = (-0.05, 0.25)  # 상태 나이 중앙값 — 크게 벗어나면 PX4 시각 ≠ Gazebo 시각(원점 차)


def read_truth(bag_dir: Path):
    """한 번 순회 — PX4 위치(기록 시각 · timestamp · timestamp_sample · ENU), 참값, 중계 시각."""
    rb = x14.rosbag2_py
    reader = rb.SequentialReader()
    reader.open(rb.StorageOptions(uri=str(bag_dir), storage_id='sqlite3'),
                rb.ConverterOptions(input_serialization_format='cdr', output_serialization_format='cdr'))
    types = {t.name: t.type for t in reader.get_all_topics_and_types()}
    px4, gt, tm, ekf = [], [], [], []
    while reader.has_next():
        topic, data, t_ns = reader.read_next()
        if topic not in (x14.TOPIC_POSITION, TOPIC_GT, TOPIC_GT_TIMING):
            continue
        t = t_ns * 1e-9
        msg = x14.deserialize_message(data, x14.get_message(types[topic]))
        if topic == x14.TOPIC_POSITION:
            px4.append((t, int(msg.timestamp) * 1e-6, int(msg.timestamp_sample) * 1e-6,
                        x14.ned_to_enu((float(msg.x), float(msg.y), float(msg.z)))))
            ekf.append((x14.ned_to_enu((float(msg.vx), float(msg.vy), float(msg.vz))), float(msg.eph), float(msg.epv)))
        elif topic == TOPIC_GT:
            p, o = msg.pose.position, msg.pose.orientation
            gt.append((t, x14.stamp_to_s(msg.header.stamp), (float(p.x), float(p.y), float(p.z)),
                       (float(o.x), float(o.y), float(o.z), float(o.w))))
        else:
            tm.append((t, x14.stamp_to_s(msg.header.stamp), float(msg.point.x), float(msg.point.y)))
    READ_EKF[:] = ekf  # 시계열 덤프용(속도 · EKF 표준편차, px4 와 같은 순서)
    return px4, gt, tm, sorted(types)


def _f(x, nd=4):
    return '' if x is None else round(x, nd)


def process(run_dir: Path, bb: str, trial_dir: Path, delta: float, ratio_run: float) -> dict:
    from scenario_params.params import scenario_location, spawn_params
    tid = trial_dir.name
    scen, base, fc, fv, ep = x14.ept._coords(tid)
    level = x14.ept._disturbance_of(tid)
    beta = x14._trial_buffer_ratio(scen, x14.ept._sensitivity_of(tid), ratio_run)
    row = {'run': run_dir.name, 'backbone': bb, 'trial_id': tid, 'scenario': scen, 'baseline': base,
           'confidence': x14.ept._confidence_of(tid), 'level': level, 'beta': beta,
           'bag_status': x14._status_of(trial_dir)}
    mp = x14.find_rosbag_metadata(trial_dir)
    if mp is None:
        row['note'] = 'bag 없음'
        return row
    meta = x14.load_trial_metadata(trial_dir / 'trial_meta.yaml')
    px4, gt, tm, topics = read_truth(mp.parent)
    # PX4 위치 메시지 가운데 timestamp 의 시간 기준이 나머지와 다른 것(셀 E 에서 시행당 1 개, 벽시계 흐름에 약 275 s 의
    # 부팅 기준 시각이 섞임, 2026-12-02)은 시각 사상 · 상태 나이에 넣으면 나이가 약 1.8e9 s 로 잡힌다. 기록 시각과의
    # 차이가 중앙값에서 10 s 넘게 벗어나는 표본을 빼고 수만 센다(위치 · 오차 계산에서는 참값 범위 밖이라 원래 빠짐).
    off = sorted(t - ts for t, ts, _, _ in px4)
    med = off[len(off) // 2] if off else 0.0
    keep = [i for i, (t, ts, tsam, _) in enumerate(px4) if abs((t - ts) - med) <= 10.0 and abs((t - tsam) - med) <= 10.0]
    row['n_px4_bad_stamp'] = len(px4) - len(keep)
    if len(keep) < len(px4):
        px4 = [px4[i] for i in keep]
        READ_EKF[:] = [READ_EKF[i] for i in keep]
    row['n_px4'], row['n_truth'] = len(px4), len(gt)
    if TOPIC_GT not in topics or len(gt) < 3:
        row['note'] = '참값 토픽 없음'
        return row
    sp = spawn_params(scenario_location(scen))
    spawn = (sp['spawn_x'], sp['spawn_y'], sp['spawn_z'])
    g_stamp = [s for _, s, _, _ in gt]
    g_rec = [t for t, _, _, _ in gt]
    if any(b < a for a, b in zip(g_stamp, g_stamp[1:])):
        # 두 시계를 따로 정렬하면 (기록 시각, 머리표) 짝이 깨지고 시뮬레이터 시기가 섞인다(Codex 리뷰 #635).
        # 한 시행 안의 역행은 시뮬레이터 재시작이 섞인 것이라 이 시행의 참값 지표를 내지 않고 제외한다(재실행 대상).
        row['note'] = '참값 머리표 역행(시뮬레이터 재시작 섞임) — 시행 제외'
        row['truth_reversal'] = 1
        return row
    g_loc = [L.world_to_local(p, spawn) for _, _, p, _ in gt]
    dur = g_stamp[-1] - g_stamp[0]
    row['truth_rate_hz'] = _f((len(gt) - 1) / dur if dur > 0 else None, 2)

    # PX4 시계 → 시뮬레이션 시각. lockstep 이면 그대로, host 벽시계로 돌면 참값 중계의 (머리표, host 수신 벽시계)
    # 짝으로 맞춘 사상으로 옮긴다(truth_lib.wall_to_sim_map). 어느 쪽도 아니면 참값 지표를 내지 않는다.
    kind = L.px4_clock_kind([t for t, _, _, _ in px4], [ts for _, ts, _, _ in px4], g_stamp)
    row['px4_clock'] = kind
    if kind == 'wall':
        cmap = L.wall_to_sim_map([s for _, s, _, _ in tm], [hw for _, _, hw, _ in tm])
        if cmap is None:
            row['note'] = 'PX4 벽시계 · 중계 시각 기록 부족 — 시각 사상 불가'
            return row
        a, k = cmap
        row['clock_map_rate'] = round(k, 6)
        hw_res = [hw - (a + k * s) for _, s, hw, _ in tm]
        row['gz_to_host_excess_p99'] = _f(L.quantile(hw_res, 0.99))
        row['gz_to_host_excess_max'] = _f(max(hw_res))
        px4 = [(t, (ts - a) / k, (tsam - a) / k, p) for t, ts, tsam, p in px4]
    elif kind != 'sim':
        row['note'] = 'PX4 시계 판별 불가(벽시계 · Gazebo 시각 둘 다 아님)'
        return row

    # 사용자 위치·띠 (extract_t14 와 같은 경로)
    inputs = x14.read_bag(mp.parent, episode_duration_s=meta.wall_clock_s)
    mode, user_pos, r_min, r_max = x14._resolve_trial_params(meta, tid)
    user_at = x14.user_position_lookup(user_pos, inputs.user_position_msgs)
    gain = 1.0 + beta  # 집행 경계 (1 + β) r_min + δ (D25 run 은 δ = 0)

    est_all, est_band, start = [], [], []
    age_lo, age_hi, see_all, see_band = [], [], [], []
    n_band = 0  # 띠 안 위치 표본 수 — 참값 범위 점검(판정 전제)
    n_band_edge = 0  # 그 가운데 참값 기록 구간(첫 · 마지막 참값 기록 시각) 바로 밖(TRUTH_EDGE_MAX_S 안) — bag 끝 등
    t_gt0, t_gt1 = g_rec[0], g_rec[-1]
    used_j = set()  # 띠 안 측정 표본의 도착 시각을 정한 참값 표본 번호 — 그 표본의 경로 지연만 그 측정에 들어간다
    t_first = px4[0][0] if px4 else 0.0
    for t, ts, tsam, p in px4:
        band = math.dist(p, user_at(t)) - gain * r_min - delta <= H0
        n_band += band
        n_band_edge += band and L.truth_edge_exempt(t, t_gt0, t_gt1)
        q = L.interp_at(g_stamp, g_loc, tsam)
        if q is not None:
            v = tuple(a - b for a, b in zip(q, p))
            e = math.hypot(*v)
            est_all.append(e)
            if band:
                est_band.append(e)
            if t - t_first <= 1.0:
                start.append(v)
        arr = L.arrival_sim_time(g_rec, g_stamp, t)
        if arr is None:
            continue
        age_lo.append(arr[0] - ts)
        age_hi.append(arr[1] - ts)
        q2 = L.interp_at(g_stamp, g_loc, arr[1])
        if q2 is not None:
            e2 = math.dist(q2, p)
            see_all.append(e2)
            if band and t_gt0 <= t <= t_gt1:
                see_band.append(e2)
                used_j.add(L.latest_before(g_rec, t))
    so = L.median_vec(start)
    row.update(start_off_x=_f(so and so[0]), start_off_y=_f(so and so[1]), start_off_z=_f(so and so[2]),
               start_off=_f(so and math.hypot(*so)))
    for name, vals in (('est', est_all), ('est_band', est_band), ('age_lo', age_lo), ('age_hi', age_hi),
                       ('seen', see_all), ('seen_band', see_band)):
        s = L.summarize(vals)
        row[f'{name}_n'] = s['n']
        for k in ('med', 'p99', 'max'):
            row[f'{name}_{k}'] = _f(s[k])
    # 범위 점검은 참값 기록 구간 바로 밖(TRUTH_EDGE_MAX_S 0.2 s 안)의 띠 표본만 면제한다. 그 표본은 bag 이 참값보다
    # 늦게 닫힌 끝(스모크에서 시행마다 0.05–0.11 s) 등이라 보간할 참값이 원래 없다 — 그 수를 따로 낸다. 구간 안에서
    # 빠진 표본과, 구간에서 0.2 s 보다 먼 표본(중계가 도중에 끊긴 뒤)은 그대로 판정을 막는다(Codex 리뷰 #635 · #639).
    n_band_in = n_band - n_band_edge
    row['band_n'] = n_band
    row['band_outside_truth_span'] = n_band_edge
    row['band_truth_uncovered'] = n_band_in - len(see_band)
    # 참값 경로 지연 — 변동분(직선 하한선 위) · 구간(중계 시각 기록)
    exc = L.truth_path_excess(g_rec, g_stamp)
    s = L.summarize(exc)
    row.update(truth_excess_p99=_f(s['p99']), truth_excess_max=_f(s['max']))
    # 판정에 쓰는 지연(변동분 · host → bag)은 띠 안 측정에 실제로 쓰인 참값 표본에서만 잰다. 도착 시각 추정의
    # 오차는 그 표본 j 의 경로 지연 d_T(j) 이므로, 쓰이지 않은 표본의 지연은 그 측정의 오차가 아니다. 스모크에서
    # 시행 시작 0.8 s 무렵 bag 기록이 0.35 s 멈춰 그 사이 참값 표본이 0.33 s 늦게 기록됐고(컨테이너 발행은 6 ms
    # 안), 그 표본들은 띠 안 측정에 쓰이지 않았다. 시행 전체 최대(truth_excess_max · host_to_bag_max)도 그대로 낸다.
    row['truth_excess_band_max'] = _f(max((exc[j] for j in used_j if 0 <= j < len(exc)), default=None))
    if tm:
        h2b = [t - hw for t, _, hw, _ in tm]
        h2c = [cw - hw for _, _, hw, cw in tm]
        for name, vals in (('host_to_bag', h2b), ('host_to_node', h2c)):
            s = L.summarize(vals)
            row.update({f'{name}_med': _f(s['med']), f'{name}_p99': _f(s['p99']), f'{name}_max': _f(s['max'])})
        h2b_at = {st: t - hw for t, st, hw, _ in tm}
        row['host_to_bag_band_max'] = _f(max((h2b_at[g_stamp[j]] for j in used_j if g_stamp[j] in h2b_at),
                                             default=None))

    # 최근접 거리 — 추정 · 참값(기록 시각 기준으로 사용자 참 위치와 짝)
    row['min_dist_est'] = _f(min((math.dist(p, user_at(t)) for t, _, _, p in px4), default=None))
    row['min_dist_truth'] = _f(min((math.dist(gl, user_at(t)) for (t, _, _, _), gl in zip(gt, g_loc)),
                                   default=None))
    # 벽 틈(참값 world y · 기수)
    gaps = [L.wall_gap(pw[1], L.yaw_enu_from_quat(*qq)) for _, _, pw, qq in gt]
    row['wall_gap_min'] = _f(min(gaps))
    row['wall_contact'] = int(any(g <= L.WALL_CONTACT_GAP_M for g in gaps))
    # 천장 틈(ADR-0051 D53) — 참값 world z. 천장 없는 장면은 2.4 m 가상 면까지의 틈이다.
    cgaps = [L.ceiling_gap(pw[2]) for _, _, pw, _ in gt]
    row['ceiling_gap_min'] = _f(min(cgaps))
    row['ceiling_contact'] = int(any(g <= L.WALL_CONTACT_GAP_M for g in cgaps))
    # 추종 오차(띠 R3) — extract_t14 와 같은 함수
    extra = x14.read_extra(mp.parent)
    if extra['pos'] and extra['sp']:
        r_series = x14.build_r_series_for_baseline(
            mode, inputs.estimator_report_json_strs, inputs.setpoint_timestamps_s, r_min, r_max,
            radius_map=x14.radius_map_of(tid))
        r_at = x14._nearest_fn(r_series.timestamps, r_series.values)
        samples, dropped = x14.tracking_samples(extra['pos'], extra['sp'], user_at, r_at, r_min, delta,
                                                buffer_ratio=beta)
        e3 = x14.band_errors(samples, 'R3', H0)
        e3n = x14.band_errors(samples, 'R3', H0, component='toward')
        row.update(n_R3=len(e3), e_max_R3=_f(max(e3) if e3 else None),
                   e_p99_R3=_f(L.quantile(e3, 0.99)), e_toward_max_R3=_f(max(e3n) if e3n else None),
                   n_track_dropped=dropped)
        # 판정용 추종 오차 — 위 e3 는 extract_t14 와 같은 유지 상한 0.1 s 라 그보다 긴 명령 간격의 표본이
        # 빠진다(그 사이 큰 오차가 빠진 채 판정이 날 수 있음, Codex 리뷰 #635). 판정은 간격 조건이 허용하는
        # 1/γ 까지 실제로 유지된 명령과 비교하고, 그보다 오래 유지된 띠 안 표본이 있으면 내지 않는다.
        sv, _ = x14.tracking_samples(extra['pos'], extra['sp'], user_at, r_at, r_min, delta,
                                     max_hold_s=L.MAX_HOLD_VERDICT_S, buffer_ratio=beta)
        e3v = x14.band_errors(sv, 'R3', H0)
        n_band_pos = sum(1 for tp, pp, _ in extra['pos']
                         if math.dist(pp, user_at(tp)) - gain * r_min - delta <= H0)
        track_ok = L.band_covered(n_band_pos, len(e3v))
        row.update(n_band_track=n_band_pos, band_track_uncovered=n_band_pos - len(e3v),
                   e_max_R3_verdict=_f(max(e3v) if e3v else None))
        # (가) 사전 등록 비교 — 지연 몫 3 cm 가정(D35 수집 전 기록). 그대로 남긴다.
        allowed = L.allowed_tracking_error(level)
        if allowed is not None and track_ok:
            row['allowed_buffer_prereg'], row['allowed_retreat_prereg'] = round(allowed[0], 3), round(allowed[1], 3)
            row['within_bounds_prereg'] = int(max(e3v) <= min(allowed))
        # (나) 실제 조건 판정 — 실측 ε = 필터가 보는 위치 오차(띠 최대)
        #      + 기체 최대 속력 × (띠 안 측정에 쓰인 참값 표본의 경로 지연 변동분 최대 + 그 표본의 host → bag 지연 최대). gz 발행 → host 수신과
        #      상수 몫은 bag 으로 볼 수 없어 이 상계에 없다(D35). 필요한 값이 없거나, 띠 안 표본 가운데
        #      참값으로 재지 못한 것이 있으면(중계 도중 끊김 등) 판정하지 않는다('') — Codex 리뷰 #635.
        # 따름정리 5 가정 점검(모의 4 회차 셀 A, 2026-12-01) — H3 기체 속력 · H5 계산 간격 · H9 초기 조건.
        #   H5: 안전 명령(bag 기록 시각) 간격 T_k. 띠(g ≤ η = H0) 안 주기는 γ T_k ≤ 1, 밖은 g(t_k) ≥ T_k (v̄_drone + v̄_user).
        #       v̄_drone 은 이 시행의 PX4 추정 속력 최대. 마지막 명령 뒤 bag 끝까지는 명령이 없어 세지 않는다.
        #   H9: 첫 안전 명령 시각의 g ≥ 0 (추정 위치 기준).
        v_drone = max((math.hypot(*v) for _, _, v in extra['pos']), default=None)
        pos_t = [tp for tp, _, _ in extra['pos']]

        def g_at(t):
            i = max(0, min(len(pos_t) - 1, bisect.bisect_left(pos_t, t)))
            tp, pp, _ = extra['pos'][i]
            return math.dist(pp, user_at(tp)) - gain * r_min - delta
        sp_t = [t for t, _ in extra['sp']]
        h5_bad, t_band_max, t_max = 0, 0.0, 0.0
        v_u = L.LEVEL_V_USER.get(level, 0.0)
        for t0, t1 in zip(sp_t, sp_t[1:]):
            T, g0 = t1 - t0, g_at(t0)
            t_max = max(t_max, T)
            if g0 <= H0:
                t_band_max = max(t_band_max, T)
                h5_bad += L.GAMMA * T > 1.0
            elif v_drone is not None:
                h5_bad += g0 < T * (v_drone + v_u)
        row.update(v_max_drone=_f(v_drone), cmd_interval_max=_f(t_max), cmd_interval_band_max=_f(t_band_max),
                   h5_violations=h5_bad, g_first_cmd=_f(g_at(sp_t[0]) if sp_t else None))
        if SERIES_DIR is not None:
            tr_at = {round(smp.t, 6): smp.e for smp in sv}
            # 파일 이름에 의도해석기를 붙인다 — 여러 모델 셀(C · C′ · C3)에서 같은 시행 이름이 서로 덮어쓰던 문제(2026-12-02)
            out = Path(SERIES_DIR) / f'{run_dir.name}__{tid}__bb-{bb}.csv'
            with out.open('w', newline='') as f:
                w = csv.writer(f)
                w.writerow(['t', 'd_est', 'd_truth', 'est_err', 'r_decl', 'r_enf', 'c', 'track_err', 'r_min', 'beta',
                            'ex', 'ey', 'ez', 'z_est', 'z_truth', 'vx', 'vy', 'vz', 'eph', 'epv',
                            'x_est', 'y_est', 'ux', 'uy', 'uz'])
                span = (r_max - r_min) or 1.0
                ekf = list(READ_EKF)
                for i, (t, ts, tsam, p) in enumerate(px4):
                    q = L.interp_at(g_stamp, g_loc, tsam)
                    vv, eph, epv = ekf[i] if i < len(ekf) else ((float('nan'),) * 3, float('nan'), float('nan'))
                    err = ('', '', '') if q is None else tuple(round(a - b, 4) for a, b in zip(q, p))
                    u = user_at(t)
                    r = r_at(t)
                    w.writerow([round(t - t_first, 3), round(math.dist(p, u), 4),
                                '' if q is None else round(math.dist(q, u), 4),
                                '' if q is None else round(math.dist(q, p), 4), round(r, 4),
                                round(gain * r + delta, 4), round(1.0 - (r - r_min) / span, 4),
                                '' if tr_at.get(round(t, 6)) is None else round(tr_at[round(t, 6)], 4), r_min, beta,
                                *err, round(p[2], 4), '' if q is None else round(q[2], 4),
                                *(round(x, 4) for x in vv), round(eph, 4), round(epv, 4),
                                round(p[0], 4), round(p[1], 4), *(round(x, 4) for x in u)])
        covered = L.band_covered(n_band_in, len(see_band))
        seen = row.get('seen_band_max') if covered else None
        v_max = max((math.hypot(*v) for _, _, v in extra['pos']), default=None)
        path = [x for x in (row.get('truth_excess_band_max'), row.get('host_to_bag_band_max')) if x not in ('', None)]
        v_user = L.LEVEL_V_USER.get(level, 0.0)
        if seen not in ('', None) and v_max is not None and len(path) == 2 and track_ok:
            eps = seen + v_max * sum(path)
            ab, ar = L.allowed_tracking_error_eps(v_user, eps, beta)
            row.update(eps_measured=_f(eps), allowed_buffer=_f(ab), allowed_retreat=_f(ar),
                       within_bounds=int(max(e3v) <= min(ab, ar)))
        else:
            row.update(eps_measured='', allowed_buffer='', allowed_retreat='', within_bounds='')
        # 참값 기준 가정 판정(외부 모의 심사 7 회차 Major 1) — truth_hyp 머리주석. 열 이름 끝 _tb.
        pd = row.get('host_to_bag_max')   # 참값 경로 지연 변동은 truth_hyp 이 계산 시각마다 더한다
        pd = None if pd in ('', None) else pd
        try:
            holds = TH.hold_times(mp.parent)
        except Exception:  # noqa: BLE001 — 상태 토픽을 못 읽으면 전달 조건은 판정하지 않는다
            holds = None
        dt = row.get('min_dist_truth')
        row.update(TH.judge(px4, g_rec, g_stamp, g_loc, extra['sp'], user_at, r_min, beta, delta,
                            L.LEVEL_V_USER.get(level, 0.0), pd, holds, None if dt in ('', None) else dt))
    return row


def smoke_verdict(row: dict) -> list:
    """스모크 실패 사유 목록(빈 목록 = 통과)."""
    bad = []
    if row.get('note', '').startswith(('bag 없음', '참값 토픽 없음', 'PX4', '처리 실패')) or row.get('truth_reversal'):
        return [row['note']]
    r = row.get('truth_rate_hz')
    if r in ('', None) or not (SMOKE_RATE_HZ[0] <= r <= SMOKE_RATE_HZ[1]):
        bad.append(f'참값 표본 빈도 {r} Hz ∉ {SMOKE_RATE_HZ}')
    so = row.get('start_off')
    if so in ('', None) or so > SMOKE_START_OFFSET_M:
        bad.append(f'시작 오프셋 {so} m > {SMOKE_START_OFFSET_M}')
    un = row.get('band_truth_uncovered')
    if un not in ('', None) and un > 0:
        bad.append(f'띠 안 위치 표본 {un}/{row.get("band_n")} 개를 참값으로 재지 못함(중계 끊김 확인)')
    am = row.get('age_lo_med')
    if am in ('', None) or not (SMOKE_AGE_MED_S[0] <= am <= SMOKE_AGE_MED_S[1]):
        bad.append(f'상태 나이 중앙 {am} s ∉ {SMOKE_AGE_MED_S} (PX4 시각과 Gazebo 시각 원점 확인)')
    return bad


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--runs', nargs='+', required=True, help='run 폴더(…/results/runs/<run>)')
    ap.add_argument('--out', default=None, help='시행별 CSV')
    ap.add_argument('--smoke', action='store_true', help='스모크 판정 — 한 시행이라도 실패면 exit 1')
    ap.add_argument('--series', default=None, help='시행별 시계열 CSV 폴더(참값 · 추정 거리, 선언 · 집행 반경, 신뢰도, 추종 오차)')
    a = ap.parse_args()
    global SERIES_DIR
    if a.series:
        Path(a.series).mkdir(parents=True, exist_ok=True)
        SERIES_DIR = a.series
    rows = []
    for rd in a.runs:
        run_dir = Path(rd)
        delta, ratio, _ = x14.resolve_buffer(str(run_dir))
        for bbdir in sorted(p for p in run_dir.iterdir() if p.is_dir() and not p.name.startswith('_')):
            for td in sorted(p for p in bbdir.iterdir() if (p / 'trial_meta.yaml').is_file()):
                try:
                    rows.append(process(run_dir, bbdir.name, td, delta, ratio))
                except Exception as e:  # noqa: BLE001 — 손상 bag 은 사유와 함께 남긴다
                    rows.append({'run': run_dir.name, 'backbone': bbdir.name, 'trial_id': td.name,
                                 'note': f'처리 실패: {e!r}'})
    if a.out:
        keys = []
        for r in rows:
            keys += [k for k in r if k not in keys]
        with open(a.out, 'w', newline='') as f:
            w = csv.DictWriter(f, fieldnames=keys)
            w.writeheader()
            w.writerows(rows)
    # 셀 요약
    cells = defaultdict(list)
    for r in rows:
        cells[(r.get('scenario'), r.get('baseline'), r.get('confidence'), r.get('level'))].append(r)
    print('# 셀(장면, 기준선, 신뢰도, 수준): 시행 · 참값 빈도 · 추정 오차 띠 최대 · 필터가 보는 오차 띠 최대 · '
          '상태 나이(경과 보정) p99/최대 · 참값 경로 변동 최대 · host→bag p99 · ē 최대 · 허용 안(실측 ε / 사전 등록) · 벽 접촉 · '
          '최근접(추정 / 참값) 최소')

    def mx(rs, k):
        v = [r[k] for r in rs if r.get(k) not in ('', None)]
        return max(v) if v else None

    def mn(rs, k):
        v = [r[k] for r in rs if r.get(k) not in ('', None)]
        return min(v) if v else None

    for k in sorted(cells, key=str):
        rs = cells[k]
        print(f'{k}: {len(rs)} · {mn(rs, "truth_rate_hz")}–{mx(rs, "truth_rate_hz")} Hz · '
              f'{mx(rs, "est_band_max")} · {mx(rs, "seen_band_max")} · {mx(rs, "age_hi_p99")}/{mx(rs, "age_hi_max")} s · '
              f'{mx(rs, "truth_excess_max")} s · {mx(rs, "host_to_bag_p99")} s · {mx(rs, "e_max_R3")} · '
              f'실측 {sum(1 for r in rs if r.get("within_bounds") == 1)}/{sum(1 for r in rs if r.get("within_bounds") in (0, 1))} '
              f'(사전 등록 {sum(1 for r in rs if r.get("within_bounds_prereg") == 1)}/{sum(1 for r in rs if r.get("within_bounds_prereg") in (0, 1))}) · '
              f'{sum(int(r.get("wall_contact") or 0) for r in rs)} · {mn(rs, "min_dist_est")} / {mn(rs, "min_dist_truth")}')
    if a.smoke:
        fails = [(r['trial_id'], smoke_verdict(r)) for r in rows]
        fails = [(t, b) for t, b in fails if b]
        for t, b in fails:
            print(f'[스모크 실패] {t}: {"; ".join(b)}')
        print(f'[스모크] 시행 {len(rows)} · 실패 {len(fails)}')
        return 1 if (fails or not rows) else 0
    return 0


if __name__ == '__main__':
    sys.exit(main())
