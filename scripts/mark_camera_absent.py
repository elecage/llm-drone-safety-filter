"""카메라 입력이 시행 내내 없던 시행을 미완료로 표시 — 재개가 다시 돌린다 (ADR-0051 "점검 1 · 태그 6").

배경: 컨테이너의 카메라 중계(`gz_cam_relay`, 호스트 gz → `/camera/image_raw`)가 일부 시행에서 처음부터 끝까지
연결하지 못한다(연결 시간 초과 반복). 그 시행은 검출기 메시지가 오지 않아 신뢰도 추정기의 $s_1$ 이 내내
`stale`(검출 메시지 1 s 미수신)이고 $c$ 는 0 에 머문다 — B2·B3·B4 가 B1b 처럼 동작해 작업 성공률·평균 회피
반경·게이트 결정이 장치 결함으로 바뀐다. 태그 6 1a 840 시행 중 60, 태그 5 15, 태그 4 5. 수신은 0 s 부터
되거나 끝까지 안 되거나 둘 중 하나였다(첫 수신이 3 s 를 넘은 시행 0).

판정 (결과가 아닌 입력 쪽 사실 — 모든 baseline·결함에 같게):
- `/intent/estimator/report` 의 `s1_reason` 이 시행 내내 `stale` 이면 카메라 입력 전무.
- 보고 메시지가 하나도 없으면 판정하지 않는다(따로 센다).

표시: trial_meta.yaml 의 `bag_status` 를 `incomplete`, `incomplete_reason` 을 `camera_input_absent` 로 바꾼다
(둘 다 `eval_metrics.trial_meta` 허용 키). 진단(보고 수·검출 수신 보고 수)은 trial_meta 가 아닌 같은 디렉터리의
`camera_check.json` 에 남긴다 — 허용 키 밖의 키를 넣으면 추출기·제외 시행 표가 그 시행을 읽지 못한다(Codex 리뷰 #578). 같은 RUN_ID 로 다시 실행하면 재개가 이 시행을 재실행하고,
재실행 전에 이전 시도를 `<run>/_superseded/` 로 보관한다(`trial_meta.archive_previous_attempt`). 사유가 기록된
미완료는 `--rejudge-bags` 가 되돌리지 않는다. 대상은 complete 시행뿐이고, 기록 중인 시행(metadata.yaml 없음)은
건너뛴다.

실행 (sim 호스트 venv — 표준 라이브러리 + PyYAML, ROS 불필요. 기본은 보기만, `--apply` 로 표시):
  ssh sim-host 'cd ~/LLM_Drone && .venv/bin/python - results/runs/<RUN_ID> [--apply]' < scripts/mark_camera_absent.py
"""
from __future__ import annotations

import argparse
import collections
import glob
import json
import os
import sqlite3
import struct
import sys
from typing import Optional, Sequence, Tuple

REPORT_TOPIC = '/intent/estimator/report'
STALE = 'stale'
REASON = 'camera_input_absent'
CHECK_FILE = 'camera_check.json'
SUPERSEDED_DIRNAME = '_superseded'


def string_cdr(data: bytes) -> str:
    """std_msgs/String CDR 직렬화 → 문자열 (4 B 캡슐화 + uint32 길이(널 포함) + 바이트)."""
    (n,) = struct.unpack_from('<I', data, 4)
    return data[8:8 + n].rstrip(b'\0').decode('utf-8')


def camera_absent(reasons: Sequence[str]) -> Optional[bool]:
    """시행의 s1_reason 열 → 카메라 입력 전무 여부. 보고가 없으면 None(판정 불가)."""
    if not reasons:
        return None
    return all(r == STALE for r in reasons)


def read_reasons(trial_dir: str) -> list:
    reasons = []
    for db in sorted(glob.glob(os.path.join(trial_dir, '*.db3'))):
        con = sqlite3.connect('file:' + db + '?mode=ro', uri=True)
        try:
            row = con.execute('select id from topics where name = ?', (REPORT_TOPIC,)).fetchone()
            if row is None:
                continue
            for (data,) in con.execute('select data from messages where topic_id = ? order by timestamp', row):
                reasons.append(json.loads(string_cdr(data)).get('s1_reason', ''))
        finally:
            con.close()
    return reasons


def marked_meta(raw: dict) -> dict:
    """complete trial_meta → 카메라 입력 전무 미완료 표시 (다른 키 보존, 허용 키만 추가)."""
    out = dict(raw)
    out['bag_status'] = 'incomplete'
    out['incomplete_reason'] = REASON
    return out


def scan(run_dir: str, apply: bool) -> Tuple[list, int, int]:
    import yaml
    hits, n_scanned, n_noreport = [], 0, 0
    for meta in sorted(glob.glob(os.path.join(run_dir, '*', '*', 'trial_meta.yaml'))):
        trial_dir = os.path.dirname(meta)
        if os.path.basename(os.path.dirname(trial_dir)) == SUPERSEDED_DIRNAME:
            continue
        if not os.path.exists(os.path.join(trial_dir, 'metadata.yaml')):
            continue  # 기록 중이거나 bag 없음
        with open(meta, encoding='utf-8') as f:
            raw = yaml.safe_load(f)
        if not isinstance(raw, dict) or raw.get('bag_status', 'complete') != 'complete':
            continue
        n_scanned += 1
        reasons = read_reasons(trial_dir)
        verdict = camera_absent(reasons)
        if verdict is None:
            n_noreport += 1
            continue
        if not verdict:
            continue
        hits.append(trial_dir)
        if apply:
            with open(os.path.join(trial_dir, CHECK_FILE), 'w', encoding='utf-8') as f:
                json.dump({'reason': REASON, 'n_reports': len(reasons), 'n_live': 0}, f)
            with open(meta, 'w', encoding='utf-8') as f:
                yaml.safe_dump(marked_meta(raw), f, default_flow_style=False, sort_keys=True)
    return hits, n_scanned, n_noreport


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description='카메라 입력 전무 시행 → 미완료 표시(재개 재실행 대상)')
    ap.add_argument('run_dir', help='results/runs/<RUN_ID>')
    ap.add_argument('--apply', action='store_true', help='trial_meta.yaml 갱신(없으면 보기만)')
    args = ap.parse_args(argv)
    hits, n_scanned, n_noreport = scan(args.run_dir, args.apply)
    by_bb = collections.Counter(os.path.basename(os.path.dirname(h)) for h in hits)
    by_bl = collections.Counter(os.path.basename(h).split('__')[1] for h in hits)
    print(f'complete 시행 {n_scanned} · 카메라 입력 전무 {len(hits)} · 보고 없음(판정 불가) {n_noreport}')
    print('  백본', dict(sorted(by_bb.items())), '· baseline', dict(sorted(by_bl.items())))
    for h in hits:
        print('  ', os.path.relpath(h, args.run_dir))
    print('표시함 — 같은 RUN_ID 로 다시 실행하면 재개가 재실행' if args.apply and hits else
          '보기만 — --apply 로 표시' if hits else '대상 없음')
    return 0


if __name__ == '__main__':
    sys.exit(main())
