"""참값 없는 태그 16 시행의 최근접 기하 — 수직 오차가 거리로 옮겨지는 정도 (ADR-0051 D35 결과, 2026-11-30, Codex #640 P1 뒤).

추정 최근접 순간의 드론(PX4 추정, local ENU)과 사용자 위치에서 수평 거리 · 고도 차를 내고, 드론의 실제 높이가 추정보다
e 만큼 낮을 때(supp2 에서 본 범위 e = −0.12 · −0.16 · −0.22 m, 수평 오차는 무시)의 최근접 거리를 함께 낸다. 보정하면 최근접
표본이 바뀔 수 있으므로 e 마다 기록된 모든 위치 표본에서 다시 최솟값을 찾고, 그 표본의 수평 거리 · 고도 차도 낸다(Codex
리뷰 #640 P2 — 처음 판은 보정 전 최근접 표본 하나에만 e 를 더했다). 이는 기하로 본 가능성이지 참값 측정이 아니다.

사용(컨테이너 안, truth() 와 같은 PYTHONPATH):
    python3 paper/ijcas_r1/analysis/supp2/refalt_geometry.py <run 폴더> <backbone/trial_id> [...]
"""
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import truth_error as TE  # noqa: E402

x14 = TE.x14
E_DOWN = (-0.12, -0.16, -0.22)


def main() -> None:
    base = Path(sys.argv[1])
    print('# 시행 | 추정 최근접 | 수평 | 고도 차(드론 − 사용자) | e = ' + ' · '.join(f'{e:+.2f}' for e in E_DOWN) + ' 일 때 최근접(그 표본의 수평 · 고도 차)')
    for key in sys.argv[2:]:
        td = base / key
        mp = x14.find_rosbag_metadata(td)
        meta = x14.load_trial_metadata(td / 'trial_meta.yaml')
        px4, _, _, _ = TE.read_truth(mp.parent)
        inputs = x14.read_bag(mp.parent, episode_duration_s=meta.wall_clock_s)
        _, user_pos, _, _ = x14._resolve_trial_params(meta, td.name)
        user_at = x14.user_position_lookup(user_pos, inputs.user_position_msgs)
        t, _, _, p = min(px4, key=lambda s: math.dist(s[3], user_at(s[0])))
        u = user_at(t)
        d = math.dist(p, u)
        h = math.hypot(p[0] - u[0], p[1] - u[1])
        dz = p[2] - u[2]
        cols = []
        for e in E_DOWN:
            best = None
            for ts, _, _, q in px4:
                uu = user_at(ts)
                hh = math.hypot(q[0] - uu[0], q[1] - uu[1])
                zz = q[2] + e - uu[2]
                dd = math.hypot(hh, zz)
                if best is None or dd < best[0]:
                    best = (dd, hh, zz)
            cols.append(f'{best[0]:.3f} (수평 {best[1]:.2f} · 고도 차 {best[2]:.2f})')
        print(f'{key} | {d:.3f} | {h:.3f} | {dz:.3f} | ' + ' · '.join(cols))


if __name__ == '__main__':
    main()
