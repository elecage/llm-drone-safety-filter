# -*- coding: utf-8 -*-
"""V_floor 양수 시행의 최근접 주변 벡터 — 드론 위치·사용자 위치·안전 명령 속도 벡터·드론 속도 벡터 (태그 16 Q3).

사용(컨테이너): python3 floor_outlier_vec.py <trial_dir> <t_from_s> <t_to_s> [간격 s]
시각은 위치 첫 표본 기준. 사용자 방향 성분 = 안전 명령을 사용자→드론 단위벡터에 사영(양수 = 멀어지는 방향).
"""
import bisect
import math
import sys
from pathlib import Path

sys.path.insert(0, 'paper/figures/scripts')
import extract_t14 as X  # noqa: E402
from eval_metrics.bag_signals import user_position_lookup  # noqa: E402
from eval_metrics.trial_meta import load_trial_metadata  # noqa: E402

td, a, b = Path(sys.argv[1]), float(sys.argv[2]), float(sys.argv[3])
step = float(sys.argv[4]) if len(sys.argv) > 4 else 0.5
meta_path = X.find_rosbag_metadata(td)
meta = load_trial_metadata(td / 'trial_meta.yaml')
inputs = X.read_bag(meta_path.parent, episode_duration_s=meta.wall_clock_s)
extra = X.read_extra(meta_path.parent)
mode, user_pos, r_min, r_max = X._resolve_trial_params(meta, td.name)
user_at = user_position_lookup(user_pos, inputs.user_position_msgs)
sp_t = [t for t, _ in extra['sp']]
t0 = extra['pos'][0][0]
f = lambda v: '(' + ','.join(f'{x:+.2f}' for x in v) + ')'
print(f'== {td.name}  사용자 위치 표본 {len(inputs.user_position_msgs or [])}')
print('  t[s]   드론 p              사용자 u            d      v_sp               v_sp 멀어짐  드론 v             v 멀어짐')
nxt = a
for t, p, v in extra['pos']:
    if t - t0 < nxt or t - t0 > b:
        continue
    nxt += step
    u = user_at(t)
    d = math.dist(p, u)
    n = [(pi - ui) / d for pi, ui in zip(p, u)]
    i = bisect.bisect_right(sp_t, t) - 1
    vs = extra['sp'][i][1]
    print(f'  {t - t0:6.2f} {f(p)} {f(u)} {d:.3f} {f(vs)} {sum(x * y for x, y in zip(vs, n)):+.3f}      {f(v)} {sum(x * y for x, y in zip(v, n)):+.3f}')
