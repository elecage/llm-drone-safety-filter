# -*- coding: utf-8 -*-
"""본 수집 B3(게이트 없음) 행동 호출을 수정 게이트(ADR-0051 D32 · 셀 I 게이트 코드)로 반사실 재생 — 7.5 절 게이트 이득 문장.

본 수집 원고 값(s84_s86.txt "B3 반사실 재생")은 태그 16 게이트로 계산했다. 표 7 이 셀 I(수정 게이트)로 바뀌어,
같은 B3 호출을 수정 게이트로 다시 재생해 숫자를 맞춘다. 재생 규칙은 extract_t14.replay_b3 그대로
(위치 입력 사용 = 풀런 run, 상태 입력은 재생 기본값 = 정상).

실행(컨테이너 안, extract_t14 와 같은 PYTHONPATH):
  python3 paper/ijcas_r1/analysis/supp11/b3_replay_revised.py results/runs/ijcas_r1_fullrun12
"""
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[4] / 'paper/figures/scripts'))
import extract_t14 as X  # noqa: E402

run = Path(sys.argv[1])
tot = defaultdict(lambda: [0, 0, 0, 0])
for bbdir in sorted(p for p in run.iterdir() if p.is_dir() and not p.name.startswith('_')):
    for td in sorted(bbdir.glob('*__b3__*')):
        meta = (td / 'trial_meta.yaml').read_text() if (td / 'trial_meta.yaml').exists() else ''
        if 'bag_status: complete' not in meta:
            continue
        scen, _, fc = td.name.split('__')[:3]
        mp = X.find_rosbag_metadata(td)
        ex = X.read_extra(mp.parent)
        if not ex['sigma']:
            continue
        cf = X.replay_b3(scen, ex['sigma'], ex['conf'], [(t, p) for t, p, _ in ex['pos']], feed_position=True)
        v = tot[(bbdir.name, fc)]
        v[0] += len(cf)
        for d, _, _ in cf:
            v[{'accept': 1, 'confirm': 2, 'reject': 3}[d]] += 1
for (bb, fc), v in sorted(tot.items()):
    print(f'{bb} · {fc}: n{v[0]} 수용{v[1]} 확인{v[2]} 거부{v[3]}')
