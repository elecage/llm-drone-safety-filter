#!/usr/bin/env python3
"""host-driven 본실험 격자 오케스트레이터 (ADR-0030 D5/D6).

★ 이것은 *단일 다리* 빌딩블록 — 인자대로 한 격자만 돈다(기본=통합 스택, `--track-b`=하한 검증).
   **"풀런"(양 다리 = 통합 스택 + Track B)은 `scripts/run_full_experiment.sh`** 로 — run_grid 직접
   호출만으로는 한쪽 다리(RQ1 누락 가능)다. 스크립트 정본 인덱스 = scripts/README.md.

영속 셸(`scripts/up.sh`)이 1회 기동된 상태에서, 본 스크립트가 **host 에서** 격자를
순회한다. trial 로직은 컨테이너에 위임하고(`docker exec eval-runner*`), sim
라이프사이클(trial 간 SITL+gz 리셋)만 host 가 책임진다 — 경계 분리(ADR-0030 D5).

흐름 (D6):

    docker exec eval-runner --plan-json <격자 args> --resume   # plan(resume 반영) → JSON
    for item in plan where status != 'done':
        docker exec eval-runner-one <item 좌표>                 # 컨테이너: 재구성 → run_trial
        scripts/sim_reset.sh                                    # host: kill→재기동→unpause→대기
    docker exec eval-runner --scan-bags                         # 무결성 게이트 (incomplete → exit 1)

좌표(scenario·baseline·fault name·episode)만으로 컨테이너가 동일 TrialSpec 을
재구성(seed 5차원 hash, 격자 순서 독립 — `grid.build_trial_spec`)하므로 TrialSpec
직렬화가 불필요하다.

⚠️ stdlib 전용 (host venv 에 eval_runner import 불요) — subprocess + json 만 사용.

전제:
  - `scripts/up.sh` 로 영속 셸 기동 (TIER1_MODE 미설정 — tier1 은 per-trial 합성 소유).
  - 컨테이너에 격자 패키지 colcon build 완료 (`--build` 로 1회 수행 가능). up.sh 기본
    빌드 목록엔 eval_*·intent_llm·intent_context·tier2_gate 가 없음 → 본실험 진입 전
    `--build` 필수.

영속 셸 주기 재기동 (ADR-0051 D30): 환경변수 `SHELL_REFRESH_S`(초)가 양수면 시행 사이에 셸 경과 시간을 보고
그 값을 넘었으면 `scripts/shell_refresh.sh` 로 셸을 다시 띄운다. 셸 기동 시각은 상태 파일
`SHELL_STATE_FILE`(기본 ~/.llmdrone_shell_state)에서 읽고, 실행한 시행마다 셸 경과 시간을
`<output-root>/_shell_age.csv` 에 남긴다.

종료 코드: 0 = 전 trial 실행 + 무결성 게이트 통과. 1 = 게이트 실패(incomplete 존재)
또는 plan 조회 실패. 3 = tier0 값 불일치. 4 = 셸 재기동 실패.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import List, Optional, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
SIM_RESET = REPO_ROOT / 'scripts' / 'sim_reset.sh'

# per-trial wrapper(LLM backbone)에 전달할 환경변수 — cloud(gpt-4o) API 키 + edge
# (ollama) 주소. .env 에서 로드(미설정 시) 후 docker exec -e 로 컨테이너 자식에 전파.
_LLM_ENV_KEYS = ('OPENAI_API_KEY', 'OLLAMA_BASE_URL', 'ANTHROPIC_API_KEY')


def _load_dotenv() -> None:
    """REPO_ROOT/.env 의 LLM 키를 os.environ 에 채움(이미 있으면 미덮어씀)."""
    env_path = REPO_ROOT / '.env'
    if not env_path.is_file():
        return
    for line in env_path.read_text(encoding='utf-8').splitlines():
        line = line.strip()
        if not line or line.startswith('#') or '=' not in line:
            continue
        key, _, val = line.partition('=')
        key = key.strip()
        if key in _LLM_ENV_KEYS and key not in os.environ:
            os.environ[key] = val.strip().strip('"').strip("'")

# scenario_id → sim_reset SCENARIO(world). ADR-0006 + ADR-0039 D2: 거실 S5/S6 만
# (S7 폐기·S8 paper-2 이관). sim_reset.sh 가 SCENARIO 로 T1 SITL wrapper + gz world 선택.
# S7(의자 2개)은 ADR-0051 미결 4 로 부활 — 같은 거실 world. 하한 검증 격자 기본값에는 넣지 않는다.
SCENARIO_WORLD = {'S5': 'livingroom', 'S6': 'livingroom', 'S7': 'livingroom'}

# 격자 per-trial launch 가 요구하는 컨테이너 패키지 (up.sh 기본 목록 + eval_*·
# intent_llm·intent_context·tier2_gate). --build 시 colcon build 대상.
GRID_PACKAGES = (
    'scenario_params px4_msgs sim_user_marker g1_offboard tier1_filter '
    'intent_confidence intent_ovd waypoint_follower intent_llm intent_context '
    'tier2_gate eval_baselines eval_faults eval_runner'
)


def _dexec_prefix(container: str,
                  extra_env: Optional[dict] = None) -> List[str]:
    # LLM 키를 컨테이너 자식 프로세스(per-trial wrapper)에 전파 — host env 에 있는
    # 키만 -e 로(없으면 생략). gpt-4o 등 cloud backbone 의 API 키 필수.
    env_flags: List[str] = []
    for key in _LLM_ENV_KEYS:
        if os.environ.get(key):
            env_flags += ['-e', f'{key}={os.environ[key]}']
    # 호출자별 추가 env(예: run_one 의 TRIAL_LOG_DIR) — host env 가 아니라 명시값.
    for key, val in (extra_env or {}).items():
        env_flags += ['-e', f'{key}={val}']
    return ['docker', 'exec', *env_flags, container,
            '/usr/local/bin/entrypoint.sh', 'bash', '-c']


# 컨테이너 eval/faults 소스 디렉토리 — 콘솔 스크립트가 colcon install 트리에서
# 실행되므로 fault scenarios 경로를 명시(grid.ENV_FAULTS_ROOT, ADR-0030 D6 실측 발견).
_CONTAINER_FAULTS_ROOT = '/workspace/eval/faults'

# eval_calibration 은 colcon 패키지가 아니라 PYTHONPATH 로 import 하는 소스(package.xml
# 부재) — injector_node(hallucination.py)가 `eval_calibration.schemas` 를 import 하므로
# per-trial launch 의 자식 프로세스가 상속하도록 PYTHONPATH 에 추가(ADR-0030 D6 실측
# 발견). eval/baselines(launch/ 하위 → ROS launch shadow)는 *추가 금지* — calibration
# 만(launch 하위 없음 확인).
# eval_metrics 도 소스 전용(colcon 미설치)이다 — runner 가 시행 직후 시각 무결성 판정(ADR-0051 D9 T11)에 쓰므로
# 함께 둔다(Codex 리뷰 #548; 집계 명령은 따로 /workspace/eval/metrics 를 더해 왔다). launch 하위 없음.
_CONTAINER_PYTHONPATH = '/workspace/eval/calibration:/workspace/eval/metrics'


def _sourced(cmd: str) -> str:
    return (
        f'cd /workspace && source install/setup.bash && '
        f'EVAL_FAULTS_ROOT={_CONTAINER_FAULTS_ROOT} '
        f'PYTHONPATH={_CONTAINER_PYTHONPATH}${{PYTHONPATH:+:$PYTHONPATH}} {cmd}'
    )


# ament_python 콘솔 스크립트는 PATH 에 안 올라가고 install/<pkg>/lib/<pkg>/ 에
# 설치 → `ros2 run <pkg> <exe>` 로 호출(ADR-0030 D6 실측 발견 — bare `eval-runner`
# command not found).
_RUN_PLAN = 'ros2 run eval_runner eval-runner'
_RUN_ONE = 'ros2 run eval_runner eval-runner-one'


def container_build(container: str) -> int:
    """격자 패키지 colcon build (컨테이너) — 본실험 진입 전 1회."""
    print('[run_grid] colcon build (격자 패키지) ...', flush=True)
    full = (
        f'cd /workspace && colcon build --packages-select {GRID_PACKAGES} '
        f'2>&1 | tail -5'
    )
    return subprocess.run(
        _dexec_prefix(container) + [full], check=False,
    ).returncode


def gt_pose_relay_running() -> bool:
    """host 자세 중계(scripts/gz_pose_relay_host.py, ADR-0051 D35)가 떠 있는가 — pgrep 기준."""
    proc = subprocess.run(['pgrep', '-f', 'gz_pose_relay_host.py'], check=False,
                          capture_output=True, text=True)
    return proc.returncode == 0 and bool(proc.stdout.strip())


def fetch_plan(container: str, grid_args: Sequence[str]) -> dict:
    """컨테이너 eval-runner --plan-json → plan dict (resume 반영)."""
    cmd = _sourced(f'{_RUN_PLAN} --plan-json --resume ' + ' '.join(grid_args))
    proc = subprocess.run(
        _dexec_prefix(container) + [cmd],
        check=False, capture_output=True, text=True,
    )
    if proc.returncode != 0:
        sys.stderr.write(proc.stderr)
        raise RuntimeError(f'plan 조회 실패 (exit {proc.returncode})')
    # stdout 마지막 줄 = JSON (entrypoint.sh 가 source 로그를 앞에 찍을 수 있음).
    last = proc.stdout.strip().splitlines()[-1]
    return json.loads(last)


def synthetic_episode_timeout_s(item: dict, base_s: float) -> float:
    """합성 신뢰도 시행의 시간 제한 — 프로파일 전 구간이 재생·기록되도록 늘린다(Codex 리뷰 #582).

    runner 의 종료 타이머는 벽시계라, 시뮬이 느리면 긴 프로파일(c_oscillate 60 s)이 끝나기 전에 시행이 끝나
    bag 무결성(끝까지 재생)에 영구히 걸린다. 실시간 신뢰도 시행과 짧은 프로파일은 기본값 그대로다.
    """
    src = item.get('confidence_source', 'live')
    if not src.startswith('synthetic:'):
        return base_s
    root = Path(__file__).resolve().parent.parent / 'intent' / 'confidence'
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))
    from intent_confidence.c_profile import load_scenario, required_episode_timeout_s, scenario_path
    t = required_episode_timeout_s(load_scenario(scenario_path(src[len('synthetic:'):])), base_s)
    if t > base_s:
        print(f"[run_grid] 시간 제한 {base_s:.0f} → {t:.0f} s (프로파일 {src} 전 구간 재생)", flush=True)
    return t


def run_one(container: str, item: dict, output_root: str, backbone: str,
            episode_timeout_s: float) -> int:
    """단일 trial 컨테이너 실행 (eval-runner-one). 출력은 host stdout 으로 상속."""
    episode_timeout_s = synthetic_episode_timeout_s(item, episode_timeout_s)
    one = (
        f"{_RUN_ONE} --scenario {item['scenario']} "
        f"--baseline {item['baseline']} --fault {item['fault']} "
        f"--episode {item['episode']} --output-root {output_root} "
        f"--backbone {backbone} --episode-timeout-s {episode_timeout_s}"
    )
    # ADR-0050 D7 — 합성 신뢰도 격리 셀은 confidence_source='synthetic:<profile>'.
    # plan(plan_to_json_obj)이 좌표로 방출 → 컨테이너가 동일 TrialSpec 재구성.
    # 'live'(기본)일 땐 부착하지 않는다 — eval-runner-one default 와 동일이라 live 런의
    # 명령줄이 이 기능 도입 전과 *바이트 동일*하게 유지된다(backward compat). 이러면
    # host `run_grid.py` 만 갱신되고 컨테이너가 stale(신규 `--confidence-source` 미지원)
    # 이어도 live 런은 안 깨진다. synthetic 경로는 fetch_plan 이 먼저 `--confidence-profiles`
    # 로 stale 을 조기 차단하고(eval-runner/-one 은 동일 colcon 패키지라 원자적 갱신),
    # 이때만 `--confidence-source` 를 전달한다.
    conf_src = item.get('confidence_source', 'live')
    if conf_src != 'live':
        one += f" --confidence-source {conf_src}"
    # ADR-0051 D12 — 사용자 교란 수준. 'none'(기본)이면 부착하지 않아 기존 명령줄과 바이트 동일.
    user_dist = item.get('user_disturbance', 'none')
    if user_dist != 'none':
        one += f" --user-disturbance {user_dist}"
    # ADR-0051 D13 — 후보 분포 정형. 'none'(기본)이면 부착하지 않아 기존 명령줄과 바이트 동일.
    cand = item.get('candidate_profile', 'none')
    if cand != 'none':
        one += f" --candidate-profile {cand}"
    # ADR-0051 D14 — r(c) 사상·변화율 조건. 기본(affine·shared)이면 부착하지 않는다(명령줄 불변).
    rmap = item.get('radius_map', 'affine')
    if rmap != 'affine':
        one += f" --radius-map {rmap}"
    mrate = item.get('map_rate', 'shared')
    if mrate != 'shared':
        one += f" --map-rate {mrate}"
    # ADR-0051 D15 — 게이트 사양 상태 주입. 'none'(기본)이면 부착하지 않는다(명령줄 불변).
    gev = item.get('gate_event', 'none')
    if gev != 'none':
        one += f" --gate-event {gev}"
    # ADR-0051 D19 — CBF 파라미터 민감도. 'nominal'(기본)이면 부착하지 않는다(명령줄 불변).
    sens = item.get('sensitivity', 'nominal')
    if sens != 'nominal':
        one += f" --sensitivity {sens}"
    # ADR-0051 D20 — 자원 경합. 'none'(기본)이면 부착하지 않는다(명령줄 불변).
    cont = item.get('contention', 'none')
    if cont != 'none':
        one += f" --contention {cont}"
    # ADR-0051 D42 — 신뢰도 추정기 ablation. 'none'(기본)이면 부착하지 않는다(명령줄 불변).
    abl = item.get('signal_ablation', 'none')
    if abl != 'none':
        one += f" --signal-ablation {abl}"
    # ADR-0051 D47 — 발화 표현 변형. 'none'(기본)이면 부착하지 않는다(명령줄 불변).
    utt = item.get('utterance_variant', 'none')
    if utt != 'none':
        one += f" --utterance-variant {utt}"
    # ADR-0051 D35 — 드론 참 위치 기록. 끔(기본)이면 부착하지 않는다(명령줄 불변).
    if item.get('ground_truth_pose', False):
        one += " --ground-truth-pose"
    # ADR-0051 D45 — 게이트 상태 입력 계약. 'legacy'(기본)이면 부착하지 않는다(명령줄 불변).
    t2s = item.get('tier2_status', 'legacy')
    if t2s != 'legacy':
        one += f" --tier2-status {t2s}"
    # ADR-0039 D3-②: per-trial wrapper(edge_llm/cloud_llm)의 LLM inference latency
    # JSONL 을 bag 과 같은 trial 출력 디렉터리에 남기도록 TRIAL_LOG_DIR 전파. 컨테이너
    # cwd=/workspace(repo 마운트)라 /workspace 하위 경로면 호스트에 그대로 남음.
    # _write_trial_log 가 makedirs(exist_ok) → 디렉터리 사전 생성 불요.
    trial_root = output_root if os.path.isabs(output_root) else f'/workspace/{output_root}'
    trial_log_dir = f"{trial_root}/{backbone}/{item['trial_id']}"
    extra_env = {'TRIAL_LOG_DIR': trial_log_dir}
    # 제동 버퍼는 ADR-0051 D25 반경 비례(tier1 이 scenario_params 에서 읽음) — 환경변수 전파 없음.
    return subprocess.run(
        _dexec_prefix(container, extra_env) + [_sourced(one)],
        check=False,
    ).returncode


# ADR-0051 D25 재수집 — 비행 코드가 바뀌지 않은 baseline(B0 필터 없음·B1a 집행 반경 불변)은 태그 9 데이터를 쓰고
# 다시 돌리지 않는다. 환경변수 RUN_GRID_EXCLUDE_BASELINES="b0 b1a" 로 계획에서 뺀다(빈값 = 종전, 전부 실행).
EXCLUDE_BASELINES_ENV = 'RUN_GRID_EXCLUDE_BASELINES'


def excluded_baselines() -> frozenset:
    return frozenset(os.environ.get(EXCLUDE_BASELINES_ENV, '').split())


def drop_excluded(trials: list, excluded: frozenset) -> list:
    """trial_id 둘째 칸(baseline)이 excluded 에 든 시행을 뺀다."""
    return [t for t in trials if t['trial_id'].split('__')[1] not in excluded]


# T12 (ADR-0051 D9) — 출발 위치 사전 점검. 판정·기록 내용은 eval_runner.start_check(순수 함수, host 시험).
START_CHECK_RETRIES = 2   # 위반 시 재리셋·재측정 추가 횟수(연구자 결정 2026-10-22)


def start_check(container: str, item: dict) -> dict:
    """컨테이너에서 출발 위치를 재 판정 사전을 돌려준다(기준 = 시행 구성 (1 + β)·r_max, ADR-0051 D25)."""
    cmd = _sourced(f"python3 -m eval_runner.start_check --scenario {item['scenario']} "
                   f"--sensitivity {item.get('sensitivity', 'nominal')}")
    proc = subprocess.run(_dexec_prefix(container, {}) + [cmd],
                          check=False, capture_output=True, text=True)
    for line in reversed(proc.stdout.strip().splitlines()):
        try:
            return json.loads(line)
        except json.JSONDecodeError:
            continue
    return {'ok': False, 'distance_m': None, 'threshold_m': None,
            'reason': f'start_check 실행 실패 (exit {proc.returncode})'}


TRIAL_RESET_TOPIC = '/intent/trial_reset'
TRIAL_RESET_ACK_TOPIC = '/intent/trial_reset_ack'
TRIAL_RESET_ATTEMPTS = 3


def trial_reset(container: str) -> bool:
    """영속 sigma_bridge 의 이전 시행 상태를 비우고 정지비행 목표를 내게 한다(2026-10-26 풀런 점검 1 발견).

    영속 노드(sigma_bridge·waypoint_follower)는 sim 리셋 뒤에도 살아 있어, 이전 시행의 회전 탐색 재발행·마지막
    목표 지점이 다음 시행으로 넘어갔다 — 투고본·풀런 1a 모두 시행의 약 절반이 첫 명령 전에 이전 목표로 움직였다.

    (2026-10-28 점검 1b) 한 번 발행(`--once`)은 성공을 돌려줘도 720 시행 중 3 번 sigma_bridge 에 닿지 않았다.
    그래서 시행 고유값을 여러 번 보내고, sigma_bridge 가 수신 확인 토픽에 되돌린 값이 같은지 확인한다. 수신 확인은
    latching 이라 다른 값(직전 시행)이 읽히면 유실이다 — TRIAL_RESET_ATTEMPTS 회까지 새 값으로 다시 보낸다.
    끝내 확인되지 않으면 False(호출측이 출발 전제 위반으로 기록)."""
    import uuid
    for _ in range(TRIAL_RESET_ATTEMPTS):
        nonce = uuid.uuid4().hex[:12]
        cmd = _sourced(
            f"timeout 20 ros2 topic pub -w 1 --times 3 -r 5 {TRIAL_RESET_TOPIC} std_msgs/msg/String "
            f"\"{{data: '{nonce}'}}\" >/dev/null && "
            f"timeout 10 ros2 topic echo --once --qos-durability transient_local --qos-reliability reliable "
            f"{TRIAL_RESET_ACK_TOPIC} std_msgs/msg/String --field data")
        proc = subprocess.run(_dexec_prefix(container) + [cmd], check=False, capture_output=True, text=True)
        if nonce in proc.stdout.split():
            return True
        sys.stderr.write(f'[run_grid] WARN: trial_reset 수신 확인 안 됨 (exit {proc.returncode}) — '
                         f'{(proc.stderr or proc.stdout).strip()[-200:]}\n')
    return False


def reset_and_check(container: str, item: dict, do_reset: bool) -> tuple:
    """실행 *전* 리셋 → 출발 점검(정지비행 안정 대기) → 시행 상태 초기화. 위반이면 재리셋·재측정을
    START_CHECK_RETRIES 회 더 한다.

    시행 상태 초기화(trial_reset)는 sigma_bridge 가 *그 순간 위치*를 정지비행 목표로 낸다. sim 리셋은 고도 1 m 에서
    끝나므로(이륙 상승 중) 점검 전에 초기화하면 목표가 상승 중 고도(2026-11-18 태그 13: 1.21–1.52 m, 중앙값 1.39 m)로
    잡히고, 시행이 시작돼 tier1 이 추종기 명령을 전달하는 순간 기체가 그 고도로 내려갔다(추종기 도착 반경 0.15 m 보다
    먼 목표일 때 — 시행 8 % 가 10 cm 넘게 처짐, ADR-0051 D28). 그래서 점검이 안정을 확인한 *뒤에* 초기화한다.

    Returns: (마지막 판정, 리셋 횟수)."""
    attempts = 0
    result: dict = {}
    for _ in range(1 + START_CHECK_RETRIES):
        if do_reset:
            print(f"[run_grid] sim 리셋 ({item['scenario']}) ...", flush=True)
            attempts += 1
            rrc = sim_reset(item['scenario'])
            if rrc != 0:
                sys.stderr.write(f'[run_grid] WARN: sim_reset exit {rrc}\n')
        result = start_check(container, item)
        print(f"[run_grid] 출발 점검: {json.dumps(result, ensure_ascii=False)}", flush=True)
        if result.get('ok') and not trial_reset(container):
            result = {'ok': False, 'distance_m': result.get('distance_m'), 'threshold_m': result.get('threshold_m'),
                      'reason': 'trial_reset 실패 — 영속 sigma_bridge 이전 시행 상태 초기화 안 됨'}
        if result.get('ok') or not do_reset:
            break
    return result, attempts


def write_skip_meta(output_root: str, backbone: str, item: dict, result: dict, attempts: int) -> Path:
    """출발 전제 위반으로 건너뛴 시행의 trial_meta(미완료) — 재개가 다시 시도, 집계·추출은 이유를 본다.

    재개 중인 미완료 시행이면 디렉터리에 예전 bag·JSONL 이 남아 있다. 건너뜀 기록만 덮으면 `--rejudge-bags` 가
    그 예전 bag 을 재판정해 잘못 승격시킬 수 있다(Codex 리뷰 #545) — runner 가 미완료 재실행 때 하는 것처럼
    디렉터리를 비운 뒤 기록한다(실행 대상 = 완료 아닌 시행뿐이라 완료 시행은 건드리지 않는다). 비울 때 지우지 않고
    `<run>/_superseded/` 로 보관한다 — 예전 시도가 시각 무결성 미달 시행이면 그 결과값을 ESM 에 실어야 한다
    (ADR-0051 D9 결정 3)."""
    import yaml
    # trial_meta → bag_integrity 가 eval_baselines·eval_faults 를 import 한다. host 실행엔 pytest conftest 가
    # 없어 형제 패키지 경로를 직접 둔다(2026-11-11 R1 실측: 첫 건너뜀에서 ModuleNotFoundError 로 run_grid 종료).
    # 앞이 아니라 뒤에 붙인다 — eval/baselines·faults 의 launch/ 하위가 다른 모듈을 가리지 않게.
    for pkg in ('runner', 'baselines', 'faults'):
        p = str(REPO_ROOT / 'eval' / pkg)
        if p not in sys.path:
            sys.path.append(p)
    from eval_runner.start_check import skip_meta
    from eval_runner.trial_meta import archive_previous_attempt
    d = Path(output_root) / backbone / item['trial_id']
    archive_previous_attempt(d)
    d.mkdir(parents=True, exist_ok=True)
    path = d / 'trial_meta.yaml'
    path.write_text(yaml.safe_dump(skip_meta(item['trial_id'], item['scenario'], item['baseline'],
                                             result, attempts), allow_unicode=True, sort_keys=True),
                    encoding='utf-8')
    return path


SITL_GET_PARAM = REPO_ROOT / 'scripts' / 'sitl_get_param.sh'
TIER0_READ_ATTEMPTS = 3


def read_gf_action() -> Optional[int]:
    """실행 중인 PX4 의 GF_ACTION — 읽지 못하면 None."""
    for _ in range(TIER0_READ_ATTEMPTS):
        proc = subprocess.run([str(SITL_GET_PARAM), 'GF_ACTION'], check=False, capture_output=True, text=True)
        out = proc.stdout.strip().splitlines()
        if proc.returncode == 0 and out and out[-1].lstrip('-').isdigit():
            return int(out[-1])
        sys.stderr.write(f'[run_grid] WARN: GF_ACTION 읽기 실패 (exit {proc.returncode}) — '
                         f'{proc.stderr.strip()[-200:]}\n')
    return None


def check_tier0(expected: Optional[str]) -> bool:
    """tier0 지오펜스 동작이 셀의 기대값인가 (env EXPECT_GF_ACTION, 미지정이면 확인하지 않음).

    PX4 는 시행마다 sim_reset 으로 재기동하며 파라미터 파일을 다시 읽는다. sitl_set_params.sh 로 바꾼 값이
    저장되기 전에 리셋이 PX4 를 끝내면 재기동한 PX4 는 예전 값으로 돈다 — 2026-11-08 셸 B 재수집 90 시행이
    격리 셀(경고 전용 1)인데 Hold(2)로 돌았다(ADR-0051 "tier0 동작 파라미터 저장 경쟁"). 그래서 실행 직전이
    아니라 *리셋 뒤 PX4 가 실제로 쓰는 값*을 시행마다 확인한다. 다르면 이후 시행도 모두 같은 값으로 돌므로
    실행 전체를 멈춘다(호출측)."""
    if not expected:
        return True
    got = read_gf_action()
    if got is not None and str(got) == expected.strip():
        print(f'[run_grid] tier0 GF_ACTION={got} (기대 {expected}) — 통과', flush=True)
        return True
    sys.stderr.write(f'[run_grid] ERROR: tier0 GF_ACTION={got} ≠ 기대 {expected} — 실행 중단. '
                     f'GF_ACTION={expected} ./scripts/sitl_set_params.sh 로 적용(파일 저장 확인)한 뒤 다시 실행.\n')
    return False


def sim_reset(scenario_id: str) -> int:
    """host sim 리셋 — scenario_id 에 맞는 world 로 SITL+gz 재기동."""
    world = SCENARIO_WORLD.get(scenario_id, 'livingroom')
    env = {**os.environ, 'SCENARIO': world}
    return subprocess.run([str(SIM_RESET)], env=env, check=False).returncode


# ADR-0051 D30 — 영속 셸 주기 재기동. 태그 15 Q1 에서 영속 셸(컨테이너 노드)을 오래 띄워 둘수록 시행 시작
# 처짐(LLM 출력 전 10 cm 넘게 하강) 비율이 셸 경과 시간에 따라 늘었고(4–10 h 1 % → 46–52 h 49 %), 재기동하면
# 바로 0 % 였다. 처진 시행은 카메라가 낮아 S5 신뢰도가 바뀌었다. 결과와 무관한 고정 주기로 다시 띄운다.
SHELL_REFRESH = REPO_ROOT / 'scripts' / 'shell_refresh.sh'
SHELL_REFRESH_ENV = 'SHELL_REFRESH_S'
SHELL_STATE_ENV = 'SHELL_STATE_FILE'
SHELL_AGE_LOG = '_shell_age.csv'


def shell_state_path() -> Path:
    return Path(os.environ.get(SHELL_STATE_ENV) or (Path.home() / '.llmdrone_shell_state'))


def read_shell_up_epoch(path: Path) -> Optional[float]:
    """상태 파일의 셸 기동 시각(SHELL_UP_EPOCH, s). 파일·값이 없거나 0(기동 미완료)이면 None."""
    try:
        text = path.read_text(encoding='utf-8')
    except OSError:
        return None
    val = None
    for line in text.splitlines():
        if line.startswith('SHELL_UP_EPOCH='):
            val = line.split('=', 1)[1].strip()
    try:
        x = float(val)
    except (TypeError, ValueError):
        return None
    return x if x > 0 else None


def refresh_limit_s() -> float:
    """SHELL_REFRESH_S — 비었으면 0(재기동 안 함). 숫자가 아니면 ValueError."""
    raw = os.environ.get(SHELL_REFRESH_ENV, '').strip()
    return float(raw) if raw else 0.0


def refresh_due(up_epoch: Optional[float], now: float, limit_s: float) -> bool:
    """재기동할 때인가. limit_s 가 0 이하면 끈다. 기동 시각을 모르면(None) 재기동한다."""
    if limit_s <= 0:
        return False
    return up_epoch is None or now - up_epoch >= limit_s


def refresh_shell() -> int:
    """scripts/shell_refresh.sh — 상태 파일의 플래그로 셸을 다시 띄우고 EXPECT_GF_ACTION 을 적용·확인."""
    print(f'[run_grid] 영속 셸 재기동 ({SHELL_REFRESH_ENV} 초과, ADR-0051 D30) ...', flush=True)
    return subprocess.run(['bash', str(SHELL_REFRESH)], check=False).returncode


def log_shell_age(output_root: str, backbone: str, trial_id: str, up_epoch: Optional[float],
                  now: float, refreshed: bool) -> Path:
    """실행하는 시행의 셸 경과 시간을 run 디렉터리의 CSV 에 덧붙인다(재개·재실행이면 행이 더 생긴다)."""
    path = Path(output_root) / SHELL_AGE_LOG
    path.parent.mkdir(parents=True, exist_ok=True)
    new = not path.exists()
    with path.open('a', encoding='utf-8') as f:
        if new:
            f.write('backbone,trial_id,shell_up_epoch,trial_start_epoch,shell_age_s,refreshed\n')
        up = '' if up_epoch is None else str(int(up_epoch))
        age = '' if up_epoch is None else f'{now - up_epoch:.0f}'
        f.write(f'{backbone},{trial_id},{up},{int(now)},{age},{int(refreshed)}\n')
    return path


def scan_gate(container: str, output_root: str, backbone: str) -> int:
    """무결성 게이트 — incomplete 존재 시 exit 1 (집계 진입 차단)."""
    cmd = _sourced(
        f'{_RUN_PLAN} --scan-bags --output-root {output_root} --backbone {backbone}'
    )
    return subprocess.run(_dexec_prefix(container) + [cmd], check=False).returncode


def _build_grid_args(args: argparse.Namespace) -> List[str]:
    parts: List[str] = []
    if args.scenarios:
        parts.append('--scenarios ' + ' '.join(args.scenarios))
    if args.baselines:
        parts.append('--baselines ' + ' '.join(args.baselines))
    if args.faults:
        parts.append('--faults ' + ' '.join(args.faults))
    if args.confidence_profiles:
        parts.append('--confidence-profiles ' + ' '.join(args.confidence_profiles))
    if args.user_disturbances:
        parts.append('--user-disturbance ' + ' '.join(args.user_disturbances))
    # ADR-0051 D47 — 미지정(None)은 ['none'] 과 같다(시나리오 기본 발화). 기본이면 플래그를 붙이지 않는다.
    utterance_variants = args.utterance_variants or ['none']
    if utterance_variants != ['none']:
        parts.append('--utterance-variant ' + ' '.join(utterance_variants))
    if args.candidate_profiles:
        parts.append('--candidate-profile ' + ' '.join(args.candidate_profiles))
    if args.radius_maps:
        parts.append('--radius-map ' + ' '.join(args.radius_maps))
    if args.map_rate != 'shared':
        parts.append(f'--map-rate {args.map_rate}')
    if args.gate_events:
        parts.append('--gate-event ' + ' '.join(args.gate_events))
    if args.sensitivities:
        parts.append('--sensitivity ' + ' '.join(args.sensitivities))
    if args.contentions:
        parts.append('--contention ' + ' '.join(args.contentions))
    if args.signal_ablations:
        parts.append('--signal-ablation ' + ' '.join(args.signal_ablations))
    if args.ground_truth_pose:
        parts.append('--ground-truth-pose')
    if args.tier2_status != 'legacy':
        parts.append(f'--tier2-status {args.tier2_status}')
    parts.append(f'--n-episodes {args.n_episodes}')
    parts.append(f'--output-root {args.output_root}')
    parts.append(f'--backbone {args.backbone}')
    return parts


def _parse_args(argv: Optional[Sequence[str]]) -> argparse.Namespace:
    ap = argparse.ArgumentParser(
        description='host-driven 본실험 격자 오케스트레이터 (ADR-0030 D5/D6).',
    )
    ap.add_argument('--scenarios', nargs='+', default=None,
                    help='scenario_id (default 컨테이너 전체)')
    ap.add_argument('--baselines', nargs='+', default=None,
                    help='baseline mode (default 컨테이너 전체)')
    ap.add_argument('--faults', nargs='+', default=None,
                    help='fault name (default 컨테이너 전체 5종)')
    ap.add_argument('--confidence-profiles', nargs='+', default=None,
                    dest='confidence_profiles',
                    help='합성 신뢰도 프로파일 name (ADR-0050 D7 격리 격자) — 격자를 '
                         '프로파일별로 확장. 미지정=live(현행). --track-b 와 결합해 '
                         '하한 검증 격자를 c≈1·중간·시변/정지로 격리 시험. '
                         '예: c_constant_1 c_constant_mid c_stall.')
    ap.add_argument('--user-disturbance', nargs='+', default=None,
                    dest='user_disturbances', choices=['L1', 'L2', 'L3', 'A05', 'A10'],
                    help='사용자 교란 수준 축 (ADR-0051 D12 · D35, R2-15) — 격자를 수준별로 확장. '
                         '미지정=교란 없음. 예: --track-b --user-disturbance L1 L2 L3. '
                         'A05·A10 = 접근 0.05·0.10 m/s, 측정 잡음 없음(D35).')
    ap.add_argument('--utterance-variant', nargs='+', default=None, dest='utterance_variants',
                    choices=['none', 'rel-right', 'rel-forward'],
                    help='발화 표현 변형 축 (ADR-0051 D47, 셀 J) — 격자를 변형별로 확장(각 cell → __v-<variant>). '
                         "'none' = 시나리오 기본 발화. 미지정=기본 발화(현행). "
                         '예: --scenarios S6 --baselines b2 --faults none_baseline '
                         '--utterance-variant rel-right rel-forward.')
    ap.add_argument('--tier2-status', default='legacy', dest='tier2_status',
                    choices=['legacy', 'fail_closed'],
                    help="게이트 상태 입력 계약 (ADR-0051 D45, B4 전용). 'fail_closed' = 배터리·링크 어댑터 · "
                         "Tier 1 하트비트 · 상태 신선도 검사(셀 I). 기본 'legacy'(종전 명령줄 불변).")
    ap.add_argument('--ground-truth-pose', action='store_true', dest='ground_truth_pose',
                    help='드론 참 위치(Gazebo 자세) 기록 (ADR-0051 D35) — host 에서 '
                         'scripts/gz_pose_relay_host.py 가 돌고 있어야 한다(영속 셸 GT_POSE=1). '
                         'trial_id 불변, 비행 경로 불변. 기본 끔.')
    ap.add_argument('--candidate-profile', nargs='+', default=None,
                    dest='candidate_profiles',
                    choices=['K2-s10', 'K2-s30', 'K2-s60', 'K3-s30', 'miss-p30', 'false-q30', 'false-q05', 'false-q10'],
                    help='후보 분포 정형 프로파일 축 (ADR-0051 D13, R2-4) — 격자를 프로파일별로 '
                         '확장. 예: --scenarios S6 --baselines b2 --faults none_baseline '
                         '--candidate-profile K2-s10 K2-s30 K2-s60 K3-s30.')
    ap.add_argument('--radius-map', nargs='+', default=None, dest='radius_maps',
                    choices=['affine', 'pow-eager', 'pow-hold', 'deadband'],
                    help='r(c) 사상 축 (ADR-0051 D14, R2-12) — 격자를 사상별로 확장.')
    ap.add_argument('--map-rate', default='shared', dest='map_rate',
                    choices=['shared', 'matched'],
                    help="사상 비교 변화율 조건 (ADR-0051 §미결 4) — 'shared'·'matched'.")
    ap.add_argument('--gate-event', nargs='+', default=None, dest='gate_events',
                    choices=['phi5', 'phi6', 'phi7', 'phi8'],
                    help='게이트 사양 상태 주입 축 (ADR-0051 D15, R2-9, B4 전용).')
    ap.add_argument('--sensitivity', nargs='+', default=None, dest='sensitivities',
                    choices=['nominal', 'rmin0.6', 'rmin1.2', 'rmax1.5', 'gamma2', 'gamma8',
                             'umax0.3', 'umax0.8', 'rmax1.2', 'beta0', 'beta1-24', 'beta1-12',
                             'beta0.35-rmax1.5', 'beta0.35-rmax1.1', 'beta0.35-rmax1.3'],
                    help='CBF 파라미터 민감도 축 (ADR-0051 D19, R2-13 · D31 중간 고정 마진 · β) — 격자를 구성별로 확장.')
    ap.add_argument('--contention', nargs='+', default=None, dest='contentions',
                    choices=['none', 'cpu-0', 'cpu-all'],
                    help='자원 경합 축 (ADR-0051 D20, R2-18) — 격자를 수준별로 확장.')
    ap.add_argument('--signal-ablation', nargs='+', default=None, dest='signal_ablations',
                    choices=['none', 'entropy_only'],
                    help='신뢰도 추정기 ablation 축 (ADR-0051 D42) — 격자를 방식별로 확장.')
    ap.add_argument('--n-episodes', type=int, default=10, dest='n_episodes')
    ap.add_argument('--output-root', default='results/trials', dest='output_root')
    ap.add_argument('--backbone', default='gemma-4-e4b')
    ap.add_argument('--episode-timeout-s', type=float, default=60.0,
                    dest='episode_timeout_s')
    ap.add_argument('--container', default=os.environ.get('CONTAINER_NAME', 'llmdrone-sim'))
    ap.add_argument('--build', action='store_true',
                    help='loop 진입 전 격자 패키지 colcon build (1회).')
    ap.add_argument('--no-reset', action='store_true', dest='no_reset',
                    help='trial 간 sim 리셋 생략 — *단일 sim 위 in-container smoke* '
                         '(리셋 없는 연속 trial, 재현성 미보장). 본실험 격자엔 사용 금지.')
    ap.add_argument('--dry-run', action='store_true', dest='dry_run',
                    help='plan 만 출력하고 실행 안 함 (host 측 점검).')
    ap.add_argument('--track-b', action='store_true', dest='track_b',
                    help='Track B sub-grid (ADR-0025 amendment 20) — 사용자 지향 적대 '
                         'setpoint × {b0,b1a,b1b,b2} × S5/S6 × 10 ep (80 trial). '
                         'scenarios/baselines/faults/output-root 미지정 시 Track B 기본값 '
                         '설정. ⚠️ 영속 셸을 SIGMA_STANDOFF=0 로 기동해야 함(D-T3) — '
                         'standoff 0.7 이면 침입이 r_min 경계에 취약.')
    return ap.parse_args(argv)


# 하한 검증 격자(Track B) sub-grid 기본값 (ADR-0025 amendment 20 D-T2 + ADR-0039 D2)
# — RQ1/C2-b 단조성-하한 시험. 거실 S5/S6 만(S7 폐기·S8 paper-2).
_TRACK_B_SCENARIOS = ['S5', 'S6']
_TRACK_B_BASELINES = ['b0', 'b1a', 'b1b', 'b2']
_TRACK_B_FAULT = 'hallucination_position_worst_user_direct'
_TRACK_B_OUTPUT_ROOT = 'results/track_b'


def _apply_track_b_defaults(args: argparse.Namespace) -> None:
    """--track-b 시 미지정 격자 인자를 Track B sub-grid 기본값으로 채운다."""
    if args.scenarios is None:
        args.scenarios = list(_TRACK_B_SCENARIOS)
    if args.baselines is None:
        args.baselines = list(_TRACK_B_BASELINES)
    if args.faults is None:
        args.faults = [_TRACK_B_FAULT]
    if args.output_root == 'results/trials':  # _parse_args default 미변경 시
        args.output_root = _TRACK_B_OUTPUT_ROOT


def _guard_python_interpreter() -> int:
    """anaconda/conda python 으로 실행되면 하드 에러 (F11).

    anaconda python 은 자손 프로세스의 gz 서버 dlopen 을 *비환경적*(dyld 수준)으로
    오염시켜 sim_reset 의 SITL 재기동을 결정적으로 실패시킨다(2026-06-14 실측 —
    "can't load libgz-sim8" / world timeout). 오염은 environ 에 없고(diff 결과 `_`
    제외 동일) execv·SIP 셸 재-exec 로도 안 끊겨 *자가 치유 불가*. .venv/system
    python 은 정상 → CLAUDE.md "Python 은 .venv 전용" 정책대로 .venv 실행을 강제한다.
    """
    exe = (sys.executable or '').lower()
    if 'anaconda' in exe or 'miniconda' in exe or 'conda' in exe:
        venv_py = REPO_ROOT / '.venv' / 'bin' / 'python3'
        sys.stderr.write(
            'ERROR: run_grid.py 가 anaconda/conda python 으로 실행됨 — sim_reset 의 gz\n'
            '       서버 재기동이 실패한다(F11; dyld 오염은 재-exec 로 안 풀림).\n'
            '       프로젝트 .venv 로 실행하세요:\n'
            f'         {venv_py} scripts/run_grid.py ...\n'
        )
        return 1
    return 0


def main(argv: Optional[Sequence[str]] = None) -> int:
    if _guard_python_interpreter() != 0:
        return 1
    args = _parse_args(argv)
    _bb = os.environ.get('TIER1_BRAKE_BUFFER_M')
    if _bb and float(_bb) != 0.0:
        sys.stderr.write(f'ERROR: TIER1_BRAKE_BUFFER_M={_bb} — 고정 제동 버퍼는 ADR-0051 D25 로 폐기 '
                         '(반경 비례 버퍼가 tier1 에 적용된다). 환경변수를 지우고 다시 실행.\n')
        return 1
    if args.track_b:
        _apply_track_b_defaults(args)
        print(
            '[run_grid] Track B sub-grid (amendment 20) — 사용자 지향 적대 setpoint.\n'
            '           ⚠️ 영속 셸이 SIGMA_STANDOFF=0 로 기동됐는지 확인 '
            '(standoff 0.7 이면 침입 취약, D-T3).',
            flush=True,
        )
    container = args.container
    try:
        shell_limit = refresh_limit_s()
    except ValueError:
        sys.stderr.write(f'ERROR: {SHELL_REFRESH_ENV}={os.environ.get(SHELL_REFRESH_ENV)!r} — 초 단위 숫자여야 한다.\n')
        return 1
    shell_state = shell_state_path()
    _load_dotenv()  # LLM 키를 os.environ 에 (docker exec -e 전파용)

    if not SIM_RESET.is_file():
        sys.stderr.write(f'ERROR: sim_reset.sh 미발견 — {SIM_RESET}\n')
        return 1
    if args.ground_truth_pose and not args.dry_run and not gt_pose_relay_running():
        sys.stderr.write('ERROR: --ground-truth-pose 인데 host 자세 중계(scripts/gz_pose_relay_host.py)가 없다 — '
                         '영속 셸을 GT_POSE=1 로 띄울 것 (ADR-0051 D35).\n')
        return 2

    if args.build:
        # --dry-run 과 병행 가능 — 빌드(idempotent) + 계획 미리보기로 trial 실행
        # 직전까지 전부 검증(컨테이너 격자 패키지 빌드 + plan-json fetch).
        rc = container_build(container)
        if rc != 0:
            sys.stderr.write(f'WARN: colcon build exit {rc} — 로그 확인.\n')

    grid_args = _build_grid_args(args)
    plan = fetch_plan(container, grid_args)
    trials = plan['trials']
    _excl = excluded_baselines()
    if _excl:
        n_all = len(trials)
        trials = drop_excluded(trials, _excl)
        print(f'[run_grid] {EXCLUDE_BASELINES_ENV}={" ".join(sorted(_excl))} — {n_all - len(trials)} trial 제외 '
              f'(ADR-0051 D25: 태그 9 데이터 사용)', flush=True)
    todo = [t for t in trials if t['status'] != 'done']
    print(f'[run_grid] 총 {len(trials)} trial — 실행 대상 {len(todo)} '
          f'(done {len(trials) - len(todo)} 건너뜀)', flush=True)

    if args.dry_run:
        for t in todo:
            print(f"  [{t['status']:10}] {t['trial_id']}")
        return 0

    n_skipped = 0
    for idx, item in enumerate(todo):
        print(f"\n[run_grid] ({idx + 1}/{len(todo)}) {item['trial_id']}", flush=True)
        # ADR-0051 D30 — 셸 경과 시간이 한도를 넘었으면 이 시행의 리셋 전에 셸을 다시 띄운다.
        refreshed = False
        if refresh_due(read_shell_up_epoch(shell_state), time.time(), shell_limit):
            rrc = refresh_shell()
            if rrc != 0 or read_shell_up_epoch(shell_state) is None:
                sys.stderr.write(f'[run_grid] ERROR: 영속 셸 재기동 실패 (shell_refresh exit {rrc}) — 실행 중단. '
                                 f'/tmp/shell_refresh_*.log 확인.\n')
                return 4
            refreshed = True
        # T12 — 시행마다 *실행 전에* 리셋하고 출발 위치를 확인한다(종전: 시행 뒤 리셋, 마지막 뒤 생략 → 새로
        # 시작·재개한 묶음의 첫 시행이 앞 묶음이 끝난 자리에서 출발 — 투고본 "하한 안 출발" 3 건).
        # --no-reset 이어도 점검은 한다(재리셋 없이 1 회).
        result, attempts = reset_and_check(container, item, do_reset=not args.no_reset)
        if not check_tier0(os.environ.get('EXPECT_GF_ACTION')):
            return 3
        if not result.get('ok'):
            path = write_skip_meta(args.output_root, args.backbone, item, result, attempts)
            n_skipped += 1
            sys.stderr.write(
                f"[run_grid] WARN: {item['trial_id']} 출발 전제 위반 — 실행하지 않고 미완료로 기록 "
                f"({path}). 재개 때 다시 시도된다.\n")
            continue
        log_shell_age(args.output_root, args.backbone, item['trial_id'],
                      read_shell_up_epoch(shell_state), time.time(), refreshed)
        rc = run_one(container, item, args.output_root, args.backbone,
                     args.episode_timeout_s)
        if rc != 0:
            sys.stderr.write(
                f"[run_grid] WARN: {item['trial_id']} exit {rc} — "
                f"resume/scan 이 incomplete 로 포착.\n"
            )
    if n_skipped:
        print(f'[run_grid] 출발 전제 위반으로 건너뛴 시행 {n_skipped} 개 (trial_meta incomplete)', flush=True)

    print('\n[run_grid] 무결성 게이트 (--scan-bags) ...', flush=True)
    gate = scan_gate(container, args.output_root, args.backbone)
    print(f'[run_grid] 완료 — 게이트 exit {gate}', flush=True)
    return gate


if __name__ == '__main__':
    sys.exit(main())
