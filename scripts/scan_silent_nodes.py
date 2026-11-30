"""시행 내내 침묵한 시행별 노드 찾기 — 영속 셸의 DDS 포트 손상 감지 (ADR-0051 "점검 1b · 태그 6").

배경: 태그 6 1b 에서 노드는 정상 기동·종료하는데 출력이 시행 내내 하나도 없는 시행이 나왔다. 필터 침묵 80 ·
추정기 침묵 95 / 482 시행이고 둘이 한 시행에 겹친 적이 없다. 해당 시행의 노드가 특정 포트(7433)를 쥐고 있었으며
영속 셸을 새로 띄우면 초기화되는 컨테이너 상태다. 시행 무결성 판정은 baseline 이 요구하는 토픽만 보므로
B0·B1 의 추정기 침묵은 complete 로 남고, 미완료 재실행만으로는 이 상태를 벗어나지 못한다.

판정 (bag metadata.yaml 의 토픽별 메시지 수 — 시행 합성이 이 노드들을 항상 띄우고 출력 토픽을 항상 기록하므로
`launch_composition.compose_trial_node_specs`, 목록에 없는 토픽도 0 으로 센다. 발행자를 찾지 못하면 목록에서 빠질 수 있다):
- 필터: `/cmd/trajectory_setpoint_safe` 0. B4 에서 게이트가 한 번도 수용하지 않아 σ 가 없으면 정상이라 제외.
- 추정기: `/intent/estimator/report` · `/intent/grounding_confidence` 둘 다 0.
- 결함 주입기: 시행 이름의 결함 채널이 정하는 변형 출력 0. `fault_not_applicable` 시행은 제외. 검출 변형은 카메라
  입력이 없어도 0 이 되므로 `mark_camera_absent.py` 와 함께 읽는다.

침묵이 하나라도 있으면 종료 코드 1. 대상이 나오면 미완료 재실행이 아니라 영속 셸 재기동을 먼저 검토한다.

실행 (sim 호스트 — 표준 라이브러리 + PyYAML, ROS 불필요. 보기 전용, 기록 중인 시행은 건너뜀):
  ssh sim-host 'cd ~/LLM_Drone && .venv/bin/python - results/runs/<RUN_ID>' < scripts/scan_silent_nodes.py
"""
from __future__ import annotations

import argparse
import collections
import glob
import os
import sys
from typing import Dict, List, Sequence

import yaml

SETPOINT = '/cmd/trajectory_setpoint_safe'
DISPATCH = '/intent/llm_sigma_raw'
ESTIMATOR_TOPICS = ('/intent/estimator/report', '/intent/grounding_confidence')
# eval_faults.fault_scenario.FAULT_CHANNEL_FAULTED_TOPIC 중 주입기만 발행하는 토픽 — 태그 고정 checkout 밖에서
# stdin 으로 돌리므로 import 하지 않는다. 환각 채널은 wrapper 측 σ 부재와 구분되지 않아 넣지 않는다.
INJECTOR_TOPICS = {
    'adversarial': '/intent/user_prompt_faulted',
    'cognitive_lapse': '/intent/lapse_event',
    'attribute_mismatch': '/intent/ovd/detections_faulted',
}
SUPERSEDED_DIRNAME = '_superseded'
FAULT_NOT_APPLICABLE = 'fault_not_applicable'


def topic_counts(metadata_path: str) -> Dict[str, int]:
    """rosbag2 metadata.yaml → {토픽: 메시지 수}."""
    with open(metadata_path, encoding='utf-8') as f:
        raw = yaml.safe_load(f)
    info = raw.get('rosbag2_bagfile_information', {}) if isinstance(raw, dict) else {}
    return {t['topic_metadata']['name']: t['message_count'] for t in info.get('topics_with_message_count') or []}


def silent_nodes(counts: Dict[str, int], baseline: str, fault_channel: str = 'none',
                 bag_status: str = 'complete') -> List[str]:
    """토픽별 메시지 수 → 시행 내내 침묵한 노드 목록. 목록에 없는 토픽은 0 으로 센다."""
    out = []
    if counts.get(SETPOINT, 0) == 0 and not (baseline == 'b4' and counts.get(DISPATCH, 0) == 0):
        out.append('filter')
    if all(counts.get(t, 0) == 0 for t in ESTIMATOR_TOPICS):
        out.append('estimator')
    injector_topic = INJECTOR_TOPICS.get(fault_channel)
    if injector_topic and bag_status != FAULT_NOT_APPLICABLE and counts.get(injector_topic, 0) == 0:
        out.append('injector')
    return out


def scan(run_dir: str) -> tuple:
    """run 전체 → (침묵 시행 [(mtime, 상대 경로, 노드 목록)] mtime 순, 살핀 시행 수)."""
    hits, n_scanned = [], 0
    for meta in glob.glob(os.path.join(run_dir, '*', '*', 'trial_meta.yaml')):
        trial_dir = os.path.dirname(meta)
        if os.path.basename(os.path.dirname(trial_dir)) == SUPERSEDED_DIRNAME:
            continue
        md = os.path.join(trial_dir, 'metadata.yaml')
        if not os.path.exists(md):
            continue  # 기록 중이거나 bag 없음
        with open(meta, encoding='utf-8') as f:
            raw = yaml.safe_load(f)
        status = raw.get('bag_status', 'unknown') if isinstance(raw, dict) else 'unknown'
        parts = os.path.basename(trial_dir).split('__')
        baseline = parts[1] if len(parts) > 1 else ''
        fault_channel = parts[2] if len(parts) > 2 else 'none'
        n_scanned += 1
        nodes = silent_nodes(topic_counts(md), baseline, fault_channel, status)
        if nodes:
            hits.append((os.path.getmtime(md), os.path.relpath(trial_dir, run_dir), nodes))
    return sorted(hits), n_scanned


def main(argv: Sequence[str] = None) -> int:
    ap = argparse.ArgumentParser(description='시행 내내 침묵한 시행별 노드 찾기(보기 전용)')
    ap.add_argument('run_dir', help='results/runs/<RUN_ID>')
    args = ap.parse_args(argv)
    hits, n_scanned = scan(args.run_dir)
    by_node = collections.Counter(n for _, _, nodes in hits for n in nodes)
    print(f'시행 {n_scanned} · 침묵 시행 {len(hits)} · 노드별 {dict(sorted(by_node.items()))}')
    for _, rel, nodes in hits:
        print('  ', rel, ','.join(nodes))
    print('영속 셸 재기동 검토 (ADR-0051 "점검 1b · 태그 6")' if hits else '대상 없음')
    return 1 if hits else 0


if __name__ == '__main__':
    sys.exit(main())
