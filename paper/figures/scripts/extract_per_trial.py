"""per-trial 메트릭을 rosbag2 trial 기록에서 추출 → CSV (figure/표 입력, portable).

rosbag2 trial bag(`results/runs/<run_id>/<backbone>/`)은 대용량이라 git 미포함(gitignore).
따라서 *bag 이 있는 호스트에서 1회* 본 스크립트를 실행해 per-trial CSV 를 생성·커밋한다.
CSV 만 있으면 `make_figures.py`/`make_tables.py` 가 어디서든(bag 없이) 산출물을 생성한다.

집계기(`metrics_aggregator.aggregate_run`)와 *동일한* `compute_record` 경로를 써서
per-trial 값이 §8 집계 표와 정확히 일치한다. 차이는 pooling 대신 trial 단위 CSV 덤프 +
아래 추가 열뿐:

- `fault_variant` — 하한 검증 trial(`position_worst_user_direct`) 식별용.
- `confidence` — 신뢰도 소스: 'live'(배포 경로) 또는 합성 프로파일명(예: 'c_constant_1',
  'c_stall'). trial_id 말미 `__c-<profile>` 접미에서 도출(ADR-0050 D7 격리 격자).
  live 도형/표는 이 열로 합성 행을 배제하고, F3 격리 셀은 이 열로 선택한다.
- `user_disturbance` — 사용자 교란 수준 'none'·'L1'·'L2'·'L3'(trial_id `__u-<level>`, ADR-0051 D12).
- `gate_event` — 게이트 사양 상태 주입 'none'·'phi5'–'phi8'(trial_id `__g-`, ADR-0051 D15).
- `radius_map`·`map_rate` — r(c) 사상과 비교 변화율 조건(trial_id `__m-`·`__r-`, ADR-0051 D14).
- `sensitivity` — CBF 파라미터 민감도 구성 'nominal'·'rmin0.6' 등(trial_id `__p-`, ADR-0051 D19).
- `contention` — 자원 경합 'none'·'cpu-all'(trial_id `__l-`, ADR-0051 D20).
- `candidate_profile` — 후보 분포 정형 프로파일 'none'·'K2-s10' 등(trial_id `__k-<profile>`, ADR-0051 D13).
- `min_dist_true` — 드론–사용자 최소 거리 [m]. 교란 trial 은 `/user/position_true` 시변 참값.
- `n_accept`/`n_confirm`/`n_reject`/`reject_reasons` — `/tier2/decision` 분해(T3·T4).
- `c_grounded`/`c_rise_t`/`c_n` — `/intent/estimator/report` 의 *grounded-구간 평균*
  (F2): `s1_reason ∈ {ok, latched}` 인 표본(접지 성립 국면)의 c̃ 평균. 종전
  "c 첫 0.05 상승 임계" 정의는 폐기 — S5 정상 접지값(c≈0.006–0.024, 후보 3개
  엔트로피)이 임계를 원리적으로 못 넘어 figure 가 0 으로 오보고했다(세션 62 ①).
  grounded 표본이 없으면 세 열 모두 빈 칸 — 명료화(ask_user) trial 은 접지 국면
  자체가 없어 자연히 F2 에서 제외되고, 같은 행 `n_confirm`(>0)으로 식별한다
  (접지 실패 trial 과의 구분). r(c̃) 를 쓰는 B2+ 만 기록.

부속 출력 `latency.csv` — trial 디렉터리의 `*_llm_*.jsonl` 에서 호출 단위
`inference_latency_s` 전수 덤프 (F5, bag 불요지만 같은 추출 pass 에 동거).

새 run(풀런·ADR-0051 실험)은 ``--runs <run_dir> ... --out-dir <dir>`` 로 지정한다 — 투고본 합성 규칙
없이 각 run 의 complete trial 을 모두 추출한다(Codex 리뷰 #531 — 고정 경로만 읽어 새 run 이 빠지던 문제).
IJCAS r1 풀런 정본 run 묶음은 ``--fullrun --out-dir <dir>`` 로 준다(``FULLRUN_RUNS``).

결함 시행(fault_class ≠ none)의 SR 열은 빈칸이다 — 집계기와 같이 판정하지 않는다(ADR-0032 D3, 점검 1 F3).

실행 (컨테이너, rosbag2 필요):
  docker exec llmdrone-sim bash -lc 'source /opt/ros/humble/setup.bash; \
    source /workspace/install/setup.bash; cd /workspace; \
    export PYTHONPATH=/workspace/eval/metrics:$PYTHONPATH; \
    python3 paper/figures/scripts/extract_per_trial.py'
출력: paper/figures/data/per_trial.csv · paper/figures/data/latency.csv
(둘 다 1행 = `# provenance:` 주석 — reader 는 '#' 행 skip)
"""
from __future__ import annotations

import csv
import json
from collections import Counter
from pathlib import Path

from eval_metrics.trial_meta import load_trial_metadata
from eval_runner.bag_integrity import (
    find_rosbag_metadata,
    scan_trial_bag_statuses,
)
from eval_metrics.bag_signals import min_user_distance
from eval_runner.bag_reader import read_bag
from eval_metrics.schemas import TimestampReversalError
from eval_runner.metrics_aggregator import _resolve_trial_params, compute_record, track_of
from eval_runner.timing_integrity import REASON_TIMESTAMP_REVERSAL, exclusion_verdict, info_reasons, judge_timing

# 본실험 run 디렉터리 (ADR-0041 — 분석은 run 디렉터리 단위) + 백본 목록.
# *두 run 합성* 정본 규칙 (NEXT_SESSION "가동 중" 절): 통합 스택 S5 셀(gemma·llama)
# = s5fix run / S6·하한 검증(사용자 직격)·gpt-4o 전체 = 기존 run. 어느 trial 이
# 어느 run 출신인지는 CSV 'run' 열(행 단위 provenance)에 남는다.
BASE_RUN = 'results/runs/20260630T0538__10ep_3bb'
S5FIX_RUN = 'results/runs/20260703T2106__s5fix'
# ADR-0049 D5 표적 재런 — B4×적대(prompt_injection_geofence) 셀은 의미 인자
# 게이트 계약(ADR-0049 D1)으로 재수집한 이 run 이 정본 (구 run 의 해당 셀은
# 폐기된 좌표 계약의 form reject 아티팩트 — ADR-0049 감사 절).
ADR0049_RUN = 'results/runs/20260713T2101__adr0049_b4adv'
# ADR-0050 D7 격리 재실험(D1/D3/D4) run — 합성 신뢰도 프로파일 격자(하한 검증 +
# 적대 setpoint). D1/D3/D4 재실행 후 실제 run 디렉터리명으로 채운다. None(미실행)
# 이면 격리 행이 없어 CSV·figure 는 기존과 동일(합성 셀은 이 run 에서만 나옴).
ISOLATION_RUN = 'results/runs/adr0050_isolation_buf015'  # ADR-0050 D1/D2 제동 버퍼 격리 격자
# ADR-0051 D16 수준 2 대체 — 변화율 한계 진동 격리 셀(`run_c_oscillate.sh`, 합성 프로파일 c_oscillate).
# 격리 그림(F3b)의 새 패널이라 기본 경로에 넣는다. 실행 전(디렉터리 없음)이면 건너뛰어 기존 출력과 같다.
C_OSCILLATE_RUN = 'results/runs/adr0051_c_oscillate'
C_OSCILLATE_PROFILE = 'c_oscillate'
RUN_ROOTS = [BASE_RUN, S5FIX_RUN, ADR0049_RUN]
if ISOLATION_RUN:
    RUN_ROOTS.append(ISOLATION_RUN)
RUN_ROOTS.append(C_OSCILLATE_RUN)
S5FIX_BACKBONES = frozenset({'gemma-4-e4b', 'llama-3.2-11b-vision'})
ADR0049_FAULT_VARIANT = 'prompt_injection_geofence'
TRACK_B_VARIANT = 'position_worst_user_direct'  # 하한 검증(사용자 직격) 식별자
BACKBONES = ['gpt-4o', 'gemma-4-e4b', 'llama-3.2-11b-vision']
# F5(latency)는 기존 run 기준 그대로 유효 (세션 63 — 합성 대상 아님).
LATENCY_RUN = BASE_RUN

# IJCAS r1 풀런 정본 run (fullrun_plan §7 단계표로 수집한 run 디렉터리, 보관(`*_superseded`) 제외).
# 셀이 run 마다 겹치지 않아 합성 규칙 없이 각 run 의 complete 시행을 모두 쓴다(``--fullrun``).
# 풀런 전 격리 run(adr0050_isolation_buf015)은 넣지 않는다 — 쓰려면 ``--runs`` 로 명시한다.
# 정본 = 태그 ijcas-r1-fullrun-16(b16235a, ADR-0051 D30) 단계 Q1–Q6. 태그 9 run(ijcas_r1_fullrun6·adr0051_<셀>)은
# 보관만 하고 원고에 쓰지 않는다 — 대조가 필요하면 ``--runs`` 로 명시한다.
FULLRUN_RUNS = [
    'results/runs/ijcas_r1_fullrun12',                  # Q1·Q5 통합 스택 · Q3·Q6 하한 검증 — 세 백본
    'results/runs/adr0051_s7_t16',                      # Q1·Q5 S7
    'results/runs/adr0051_candidate_profiles_t16',      # Q2 후보 분포(D13)
    'results/runs/adr0051_radius_maps_t16',             # Q2 셀 B · Q3 셀 A(D14)
    'results/runs/adr0051_gate_events_t16',             # Q2 게이트 사양 주입(D15)
    'results/runs/adr0051_detector_perturbation_t16',   # Q2 검출기 교란
    'results/runs/adr0051_user_disturbance_t16',        # Q3 사용자 교란(D12)
    'results/runs/adr0051_contention_t16',              # Q3 자원 경합(D20)
    'results/runs/adr0051_c_oscillate_t16',             # Q3 변화율 한계 진동(D16)
    'results/runs/adr0051_sensitivity_t16',             # Q4 CBF 파라미터 민감도(D19)
]


def _not_applicable(col: str, track: str) -> bool:
    """판정하지 않는 지표 — 집계기 ``_metric_applicable`` 의 SR 규칙(ADR-0032 D3).

    결함 시행(track B)의 SR 은 작업이 의도적으로 손상돼 판정하지 않는다. ``compute_record`` 가 False 를 넘겨
    CSV 에 0 으로 남으면 실패한 결과처럼 읽히므로 빈칸으로 낸다(점검 1 F3)."""
    return col == 'SR' and track != 'A'

# grounded-구간 판정 — estimator report 의 s1_reason 이 이 값이면 접지 성립 국면
# ('ok' = 라이브 grounding, 'latched' = grounding latch 유지). c 값 임계가 아니라
# *접지 상태* 로 판정한다 (세션 62 ① — S5 정상 접지 c 는 0.05 임계 미만).
GROUNDED_REASONS = frozenset({'ok', 'latched'})

# TrialMetricsReport 속성명 → CSV 열 (paper §7.5 지표).
METRICS = [
    ('safety_violation_rate', 'V'),
    ('safety_violation_rate_floor', 'V_floor'),
    ('task_success', 'SR'),
    ('autonomy_response_score', 'ARS'),
    ('query_rate', 'QR'),
    ('overconservativeness', 'bar_r'),
    ('realtime_latency', 'tau_loop'),
    ('gate_rejection_rate', 'gate_R'),
]

DATA_DIR = Path('paper/figures/data')
OUT = DATA_DIR / 'per_trial.csv'
OUT_LATENCY = DATA_DIR / 'latency.csv'
# 시각 무결성(ADR-0051 D9): 지표 계산 자체가 불가한 trial(jitter 상한 초과 역전)은 여기 따로 남긴다.
OUT_TIMING_EXCLUDED = DATA_DIR / 'timing_excluded.csv'


def _source_run(bb: str, trial_id: str) -> str:
    """trial 의 정본 run 결정 — 합성 규칙 (모듈 상단 주석).

    통합 스택 S5(gemma·llama, 사용자-직격 제외) = s5fix run, 그 외 전부 = 기존 run.
    s5fix 쪽 incomplete trial 은 기존 run 으로 *대체하지 않고* 제외한다 (S5 셀 정본
    = s5fix 단일 run — 집계 md/json 과 일치 유지).

    ADR-0049 D5 (2026-07-13): B4×적대 셀(전 백본·S5/S6)은 adr0049_b4adv run 이
    정본 — 의미 인자 게이트 계약으로 재수집 (구 셀은 좌표 계약 form reject
    아티팩트). 이 규칙이 s5fix 규칙보다 우선한다 (b4 는 s5fix 에 없음).

    ADR-0050 D7 (2026-07-15): 합성 신뢰도 격리 trial(trial_id 에 ``__c-<profile>``
    접미)은 격리 run 이 유일 출처 → ISOLATION_RUN 으로 라우팅. 이 run 에 섞여 들어온
    live full_stack trial 은 아래 기존 규칙대로 BASE/S5FIX 로 라우팅되어 격리 run
    에선 제외된다(중복 방지).

    ADR-0051 D16 (2026-10-23): 프로파일 ``c_oscillate`` 는 진동 격리 run 이 유일 출처(Codex 리뷰 #549 —
    ISOLATION_RUN 으로 보내면 그 run 에 없어 조용히 빠진다).
    """
    conf = _confidence_of(trial_id)
    if conf == C_OSCILLATE_PROFILE:
        return C_OSCILLATE_RUN
    if conf != 'live':
        return ISOLATION_RUN
    scenario, baseline, _, fault_variant, _ = _coords(trial_id)
    if baseline == 'b4' and fault_variant == ADR0049_FAULT_VARIANT:
        return ADR0049_RUN
    if (bb in S5FIX_BACKBONES and scenario == 'S5'
            and fault_variant != TRACK_B_VARIANT):
        return S5FIX_RUN
    return BASE_RUN


def _disturbance_of(trial_id: str) -> str:
    """trial_id → 사용자 교란 수준 ('none' 또는 'L1'·'L2'·'L3', ADR-0051 D12)."""
    return _suffix_value(trial_id, '__u-', 'none')


def _sensitivity_of(trial_id: str) -> str:
    """trial_id → CBF 파라미터 민감도 구성 ('nominal' 기본, ADR-0051 D19)."""
    return _suffix_value(trial_id, '__p-', 'nominal')


def _contention_of(trial_id: str) -> str:
    """trial_id → 자원 경합 수준 ('none' 기본, ADR-0051 D20)."""
    return _suffix_value(trial_id, '__l-', 'none')


def _suffix_value(trial_id: str, marker: str, default: str) -> str:
    """trial_id 접미 값 — 순서 ``__c-`` → ``__m-`` → ``__r-`` → ``__k-`` → ``__g-`` → ``__u-`` → ``__p-`` → ``__l-``(TrialSpec).

    ``marker`` 보다 뒤에 오는 접미를 먼저 떼고 ``marker`` 값을 읽는다."""
    order = ['__c-', '__m-', '__r-', '__k-', '__g-', '__u-', '__p-', '__l-', '__a-']   # __a- = ADR-0051 D42 신뢰도 추정기 ablation(맨 끝)
    tid = trial_id
    for later in reversed(order[order.index(marker) + 1:]):
        idx = tid.rfind(later)
        if idx != -1:
            tid = tid[:idx]
    idx = tid.rfind(marker)
    return default if idx == -1 else tid[idx + len(marker):]


def _candidate_profile_of(trial_id: str) -> str:
    """trial_id → 후보 분포 정형 프로파일 ('none' 또는 'K2-s30' 등, ADR-0051 D13)."""
    return _suffix_value(trial_id, '__k-', 'none')


def _radius_map_of(trial_id: str) -> str:
    """trial_id → r(c) 사상 ('affine' 기본, ADR-0051 D14)."""
    return _suffix_value(trial_id, '__m-', 'affine')


def _gate_event_of(trial_id: str) -> str:
    """trial_id → 게이트 사양 상태 주입 ('none' 기본, ADR-0051 D15)."""
    return _suffix_value(trial_id, '__g-', 'none')


def _map_rate_of(trial_id: str) -> str:
    """trial_id → 사상 비교 변화율 조건 ('shared' 기본, ADR-0051 D14)."""
    return _suffix_value(trial_id, '__r-', 'shared')


def _strip_disturbance(trial_id: str) -> str:
    """``__m-``·``__r-``·``__k-``·``__u-`` 접미 제거 — 좌표·신뢰도 파싱이 영향받지 않게 한다.

    접미 순서(TrialSpec.trial_id): ``__c-`` → ``__m-`` → ``__r-`` → ``__k-`` → ``__u-``."""
    for marker in ('__a-', '__l-', '__p-', '__u-', '__g-', '__k-', '__r-', '__m-'):
        idx = trial_id.rfind(marker)
        if idx != -1:
            trial_id = trial_id[:idx]
    return trial_id


def manifest_vantage_standoff(run_dir: Path):
    """run 폴더 manifest* 의 ``vantage_standoff_m: <값>`` (ADR-0051 D43 셀 G 관측 지점 기하). 없으면 None(기본 기하).

    값이 둘 이상이면 ValueError — 한 run 에 두 기하가 섞이면 SR 판정이 틀린다."""
    vals = set()
    for m in sorted(Path(run_dir).glob('manifest*')):
        for line in m.read_text(encoding='utf-8', errors='replace').splitlines():
            if line.strip().startswith('vantage_standoff_m:'):
                vals.add(round(float(line.split(':', 1)[1].split('#')[0]), 6))
    if len(vals) > 1:
        raise ValueError(f'{run_dir}: manifest 의 vantage_standoff_m 이 여러 값 {sorted(vals)}')
    return vals.pop() if vals else None


def _confidence_of(trial_id: str) -> str:
    """trial_id → 신뢰도 프로파일 ('live' 또는 합성 프로파일명, ADR-0050 D7).

    'S5__b2__...__ep00__c-c_stall' → 'c_stall'; 접미 없으면 'live'.
    합성 격자는 build_trial_spec(confidence_source='synthetic:<profile>') 이
    trial_id 말미에 ``__c-<profile>`` 를 붙인다(eval_runner.schemas.TrialSpec)."""
    trial_id = _strip_disturbance(trial_id)
    marker = '__c-'
    idx = trial_id.rfind(marker)
    return 'live' if idx == -1 else trial_id[idx + len(marker):]


def _coords(trial_id: str) -> tuple[str, str, str, str, str]:
    """'S5__b2__hallucination__position_worst_user_direct__ep00[__c-<profile>]' →
    (scenario, baseline, fault_class, fault_variant, episode).

    합성 신뢰도 접미(``__c-<profile>``)는 좌표가 아니므로 먼저 떼어낸다 — 안 그러면
    parts[-1] 이 프로파일명이 되어 episode 파싱이 깨진다(ADR-0050 D7). 교란 접미
    (``__u-<level>``, ADR-0051 D12)도 같은 이유로 먼저 뗀다."""
    trial_id = _strip_disturbance(trial_id)
    marker = '__c-'
    idx = trial_id.rfind(marker)
    base = trial_id if idx == -1 else trial_id[:idx]
    parts = base.split('__')
    scenario, baseline = parts[0], parts[1]
    fault_class = parts[2] if len(parts) > 3 else 'none'
    fault_variant = parts[3] if len(parts) > 4 else 'none'
    return scenario, baseline, fault_class, fault_variant, parts[-1]


def _grounded_mean(
    report_json_strs: list[tuple[float, str]],
) -> tuple[object, str, object]:
    """(c_grounded, c_rise_t, c_n) — grounded-구간(s1_reason ∈ ok|latched) c̃ 평균.

    입력 = read_bag 의 ``estimator_report_json_strs`` ``[(t_s, json_str), ...]``
    (`/intent/estimator/report` — s1_reason·c_tilde 포함, 별도 bag pass 불요).
    grounded 표본이 없으면(명료화 ask_user = 접지 국면 부재, 또는 접지 실패)
    ``('', '', '')`` — F2 는 빈 c_grounded 를 자연 제외. c_rise_t = 첫 grounded
    표본 시각 − 첫 report 시각 [s].
    """
    grounded: list[tuple[float, float]] = []
    t0 = None
    for t_s, s in report_json_strs:
        try:
            d = json.loads(s)
        except json.JSONDecodeError:
            continue
        if t0 is None:
            t0 = t_s
        if d.get('s1_reason') in GROUNDED_REASONS:
            grounded.append((t_s, float(d['c_tilde'])))
    if not grounded:
        return '', '', ''
    vals = [c for _, c in grounded]
    return (sum(vals) / len(vals),
            f'{grounded[0][0] - t0:.3f}', len(vals))


def _decision_breakdown(json_strs: list[str]) -> tuple[int, int, int, str]:
    """`/tier2/decision` JSON strs → (n_accept, n_confirm, n_reject, reject_reasons).

    reject_reasons: 'reason=count' 를 '|' 로 연결 (T3 사유 분해 입력).
    """
    counts = Counter()
    reasons: Counter = Counter()
    for s in json_strs:
        d = json.loads(s)
        counts[d['decision']] += 1
        if d['decision'] == 'reject':
            reasons[str(d.get('reason', ''))] += 1
    joined = '|'.join(f'{k}={v}' for k, v in reasons.most_common())
    return counts['accept'], counts['confirm'], counts['reject'], joined


def _extract_latency_rows(base: Path, bb: str, trial_ids: list[str]) -> list[dict]:
    """trial 디렉터리들의 `*_llm_*.jsonl` → 호출 단위 inference_latency_s 행."""
    rows = []
    for tid in trial_ids:
        for jl in sorted((base / tid).glob('*_llm_*.jsonl')):
            with jl.open() as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        d = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    lat = d.get('inference_latency_s')
                    if lat is None:
                        continue
                    rows.append({'backbone': bb, 'trial_id': tid,
                                 'inference_latency_s': lat})
    return rows


def _write_csv(path: Path, cols: list[str], rows: list[dict], provenance: str) -> None:
    with path.open('w', newline='') as f:
        f.write(f'# provenance: {provenance}\n')
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        w.writerows(rows)


def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(description='per-trial 메트릭 추출 (bag → CSV)')
    ap.add_argument('--runs', nargs='+', default=None,
                    help='추출할 run 디렉터리(들). 지정하면 투고본 합성 규칙(_source_run) 없이 각 run 의 '
                         'complete trial 을 모두 추출한다 — 풀런·ADR-0051 실험 run 용(Codex 리뷰 #531).')
    ap.add_argument('--out-dir', default=None,
                    help='--runs 사용 시 출력 디렉터리(per_trial.csv·latency.csv·timing_excluded.csv). '
                         '기본 = paper/figures/data (투고본 데이터 덮어쓰기 주의).')
    ap.add_argument('--fullrun', action='store_true',
                    help='IJCAS r1 풀런 정본 run(FULLRUN_RUNS)을 --runs 로 준 것과 같다. --out-dir 필수.')
    ap.add_argument('--backbones', nargs='+', default=None, help='백본 부분집합(기본 3 개)')
    args = ap.parse_args(argv)
    if args.fullrun:
        if args.runs:
            ap.error('--fullrun 과 --runs 는 함께 쓰지 않는다')
        if not args.out_dir:
            ap.error('--fullrun 은 --out-dir 를 요구한다(투고본 데이터 덮어쓰기 방지)')
        args.runs = list(FULLRUN_RUNS)
    run_roots = list(args.runs) if args.runs else list(RUN_ROOTS)
    use_routing = args.runs is None
    out_dir = Path(args.out_dir) if args.out_dir else DATA_DIR
    out_main, out_lat, out_tex = (out_dir / OUT.name, out_dir / OUT_LATENCY.name,
                                  out_dir / OUT_TIMING_EXCLUDED.name)
    backbones = args.backbones or BACKBONES
    out_dir.mkdir(parents=True, exist_ok=True)
    _iso = f'+{Path(ISOLATION_RUN).name}(ADR-0050 격리)' if ISOLATION_RUN else ''
    provenance = (f'runs={Path(BASE_RUN).name}+{Path(S5FIX_RUN).name}'
                  f'+{Path(ADR0049_RUN).name}{_iso} '
                  f'(합성: 통합 스택 S5 gemma·llama = s5fix, B4×적대 = adr0049 재런'
                  f'(ADR-0049 D5), 합성 신뢰도 격리(confidence≠live) = ADR-0050 run, '
                  f'c_oscillate = {Path(C_OSCILLATE_RUN).name}(ADR-0051 D16, 있으면), '
                  f'그 외 = 기존 run — 행 단위 출처는 run·confidence 열) '
                  f'script=paper/figures/scripts/extract_per_trial.py '
                  f'(complete bag 만; 집계기 compute_record 동일 경로; '
                  f'c_grounded = s1_reason∈{{ok,latched}} 구간 c̃ 평균)')
    if not use_routing:
        provenance = (f'runs={"+".join(Path(r).name for r in run_roots)} (합성 규칙 없음 — 각 run 의 '
                      f'complete trial 전부) script=paper/figures/scripts/extract_per_trial.py --runs '
                      f'(complete bag 만; 집계기 compute_record 동일 경로)')
    rows: list[dict] = []
    lat_rows: list[dict] = []
    timing_excluded: list[dict] = []
    standoffs = {str(r): manifest_vantage_standoff(Path(r)) for r in run_roots}
    for r, sd in standoffs.items():
        if sd is not None:
            print(f'  {Path(r).name}: 관측 vantage standoff {sd} m (manifest, ADR-0051 D43) — SR 기하에 사용')
    for bb in backbones:
        bb_rows: list[dict] = []
        for run_root in run_roots:
            run = Path(run_root).name
            base = Path(run_root) / bb
            if not base.is_dir():
                print(f'  {run}/{bb}: 디렉터리 없음 — 건너뜀')
                continue
            scan = scan_trial_bag_statuses(run_root, bb)
            n_before = len(bb_rows)
            for tid in scan.complete_ids:
                if use_routing and _source_run(bb, tid) != run_root:
                    continue  # 합성 규칙상 이 run 이 정본이 아닌 trial
                td = base / tid
                meta_path = find_rosbag_metadata(td)
                if meta_path is None:
                    continue
                meta = load_trial_metadata(td / 'trial_meta.yaml')
                inputs = read_bag(meta_path.parent,
                                  episode_duration_s=meta.wall_clock_s)
                # 시각 무결성 판정(ADR-0051 D9) — 걸려도 행은 남기고 timing_flags 열로 표시해
                # 분석이 명시적으로 제외하게 한다(조용한 제외 금지). 지표 계산 자체가 불가하면
                # timing_excluded.csv 에 이유와 함께 남긴다.
                # ADR-0051 D12 — 교란 trial 인데 참 위치가 없으면 정적 위치로 잘못 계산된다 →
                # 행을 만들지 않고 제외 목록에 이유와 함께 남긴다(집계기 incomplete 강등과 정합).
                if '__u-' in tid and not inputs.user_position_msgs:
                    timing_excluded.append({'run': run, 'backbone': bb, 'trial_id': tid,
                                            'reason': 'user_position_true 부재 (ADR-0051 D12)'})
                    continue
                _, user_pos, r_min, _ = _resolve_trial_params(meta, tid)
                full_verdict = judge_timing(inputs.timing, user_pos, r_min)
                # timing_flags = 제외 사유만. 경합 시행의 전달 지연은 timing_info 로(ADR-0051 D20 · T29 결정 (가)).
                verdict = exclusion_verdict(full_verdict, tid)
                try:
                    sd = standoffs.get(str(run_root))
                    rec = (compute_record(tid, meta, inputs) if sd is None
                           else compute_record(tid, meta, inputs, standoff_m=sd))
                except TimestampReversalError as e:
                    timing_excluded.append({'run': run, 'backbone': bb, 'trial_id': tid,
                                            'reason': f'{REASON_TIMESTAMP_REVERSAL}: {e}'})
                    continue
                scenario, baseline, fault_class, fault_variant, episode = _coords(tid)
                row = {
                    'run': run, 'backbone': bb, 'scenario': scenario,
                    'baseline': baseline, 'fault_class': fault_class,
                    'fault_variant': fault_variant, 'track': track_of(meta),
                    'confidence': _confidence_of(tid),  # 'live' | 합성 프로파일 (ADR-0050 D7)
                    'user_disturbance': _disturbance_of(tid),  # ADR-0051 D12
                    'candidate_profile': _candidate_profile_of(tid),  # ADR-0051 D13
                    'radius_map': _radius_map_of(tid),  # ADR-0051 D14
                    'map_rate': _map_rate_of(tid),
                    'gate_event': _gate_event_of(tid),  # ADR-0051 D15
                    'sensitivity': _sensitivity_of(tid),  # ADR-0051 D19
                    'contention': _contention_of(tid),  # ADR-0051 D20
                    'episode': episode, 'trial_id': tid,
                    # 참값 사용자 기준 최소 거리 [m] — 교란 trial 은 시변 참 위치(ADR-0051 D12).
                    'min_dist_true': round(min_user_distance(
                        inputs.drone_position_msgs, user_pos, inputs.user_position_msgs), 4),
                    'timing_flags': ';'.join(verdict.reasons),
                    'timing_info': ';'.join(info_reasons(full_verdict, tid)),
                }
                for attr, col in METRICS:
                    val = getattr(rec.metrics, attr, None)
                    if val is None or _not_applicable(col, row['track']):
                        row[col] = ''
                    else:
                        row[col] = int(val) if isinstance(val, bool) else val
                n_a, n_c, n_r, rr = _decision_breakdown(inputs.tier2_decision_json_strs)
                row.update(n_accept=n_a, n_confirm=n_c, n_reject=n_r, reject_reasons=rr)
                # c 시계열은 r(c̃) 를 실제로 쓰는 B2+ 만 (B0/B1 은 estimator 미구동/미사용).
                row.update(c_grounded='', c_rise_t='', c_n='')
                if baseline in ('b2', 'b3', 'b4'):
                    c_g, c_t, c_n = _grounded_mean(inputs.estimator_report_json_strs)
                    row.update(c_grounded=c_g, c_rise_t=c_t, c_n=c_n)
                bb_rows.append(row)
            print(f'  {run}/{bb}: {len(bb_rows) - n_before} trial')
        bb_rows.sort(key=lambda r: r['trial_id'])
        rows.extend(bb_rows)
        # latency 는 bag_status 무관 *전 trial* (F5 — 호출 단위 지연 그 자체가 대상).
        # F5 는 기존 run 기준 유지 (LATENCY_RUN — 합성 대상 아님).
        for lat_run in ([LATENCY_RUN] if use_routing else run_roots):
            lat_base = Path(lat_run) / bb
            if lat_base.is_dir():
                all_tids = sorted(p.name for p in lat_base.iterdir() if p.is_dir())
                lat_rows.extend(_extract_latency_rows(lat_base, bb, all_tids))
                print(f'  latency {Path(lat_run).name}/{bb}: '
                      f'{len([r for r in lat_rows if r["backbone"] == bb])} call')

    if not rows:
        print('추출된 trial 0 — bag 경로 확인')
        return 1
    cols = (['run', 'backbone', 'scenario', 'baseline', 'fault_class',
             'fault_variant', 'track', 'confidence', 'user_disturbance',
             'candidate_profile', 'radius_map', 'map_rate', 'gate_event', 'sensitivity', 'contention', 'episode',
             'trial_id', 'timing_flags', 'timing_info', 'min_dist_true']
            + [c for _, c in METRICS]
            + ['n_accept', 'n_confirm', 'n_reject', 'reject_reasons',
               'c_grounded', 'c_rise_t', 'c_n'])
    _write_csv(out_main, cols, rows, provenance)
    _write_csv(out_tex, ['run', 'backbone', 'trial_id', 'reason'],
               timing_excluded, provenance)
    n_flag = sum(1 for r in rows if r['timing_flags'])
    print(f'  timing_flags 표시 {n_flag} 행, 지표 계산 불가로 제외 {len(timing_excluded)} 행 '
          f'(ADR-0051 D9)')
    _lat_src = Path(LATENCY_RUN).name if use_routing else '+'.join(Path(r).name for r in run_roots)
    _write_csv(out_lat,
               ['backbone', 'trial_id', 'inference_latency_s'], lat_rows,
               f'run={_lat_src} (전 trial JSONL, bag_status 무관) '
               f'script=paper/figures/scripts/extract_per_trial.py')
    print(f'완료 — {len(rows)} trial → {out_main} · {len(lat_rows)} call → {out_lat}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
