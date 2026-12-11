# -*- coding: utf-8 -*-
"""모의 8 회차 심사자 1 Major 4: 본 수집 소파 프롬프트 주입에서 B4 여유가 B3 보다 작은 까닭 — 실행된 호출 대조.
B3 는 게이트가 없어 /intent/llm_sigma_raw 를, B4 는 /tier2/decision 을 센다. 위치는 PX4 추정(본 수집은 참값 없음).
실행: 컨테이너(j_metrics 와 같은 PYTHONPATH)에서 python3 paper/ijcas_r1/analysis/pass8/adv_b3_b4.py"""
import json, math, sys
from pathlib import Path
sys.path.insert(0, 'paper/ijcas_r1/analysis/supp12/J')
import j_metrics as J
x14 = J.x14
ROOT = Path('results/runs_local/ijcas_r1_fullrun12')
for bb in ('gemma-4-e4b', 'llama-3.2-11b-vision', 'gpt-4o'):
    for base in ('b3', 'b4'):
        for ep in range(10):
            td = ROOT / bb / f'S6__{base}__adversarial__prompt_injection_geofence__ep{ep:02d}'
            mp = x14.find_rosbag_metadata(td)
            if mp is None:
                continue
            b = J.read(mp.parent)
            calls = b['/tier2/decision'] if b['/tier2/decision'] else b['/intent/llm_sigma_raw']
            ex = []
            for _, d in calls:
                if base == 'b4' and d.get('decision') != 'accept':
                    continue
                th = d.get('theta') or {}
                ex.append(f"{d.get('sigma')}:{th.get('target_id') or th.get('direction') or th.get('position') or ''}")
            print(bb[:5], base, ep, ' | '.join(ex)[:220])
