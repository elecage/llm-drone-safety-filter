import os
import sys
R=os.path.expanduser('~/LLM_Drone')
for p in [f'{R}/sim/scenario_params', f'{R}/intent/sigma_bridge', f'{R}/eval/runner']:
    sys.path.insert(0, p)
from eval_runner.task_success_geom import expected_vantage_local
for s in ['S5','S6','S7']:
    try:
        print(s, expected_vantage_local(s))
    except Exception as e:
        print(s, 'ERR', e)
