"""그림 5 — 시뮬레이션 장면: (a) 거실 평면도, (b) Gazebo 거실, (c) 머그컵 장면의 개방 어휘 검출.

연구자 2026-12-01: "평면도가 (a)가 되어야 하는 것 아닌지? (a), (b) 글자와 (c) 글자가 달라서 이질감".
세 판의 표지를 matplotlib 판 제목 하나로 맞춘다(다른 R1 그림과 같은 "(a) 제목" 꼴). 사진 두 판은
scene_ovd_2panel.png 에서 잘라 쓰고, 그 안에 박힌 (a) · (b) 표지 줄(위 48 px)은 잘라 낸다. 평면도는
make_floorplan_fig.draw 를 그대로 쓴다.

실행: .venv/bin/python paper/figures/scripts/make_scene_fig.py → paper/figures/revision_r1/r1_scene.{pdf,png}
"""
import sys
from pathlib import Path

import matplotlib

matplotlib.use('Agg')
import matplotlib.pyplot as plt  # noqa: E402
from PIL import Image  # noqa: E402

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / 'paper/figures/scripts'))
import make_floorplan_fig as fp  # noqa: E402

OUT = ROOT / 'paper/figures/revision_r1'
SRC = ROOT / 'paper/latex/figures/scene_ovd_2panel.png'
TOP, SPLIT_L, SPLIT_R = 48, 1280, 1312   # 표지 줄 높이, 가운데 흰 띠의 양 끝(px)
INK = '#222222'


def main():
    im = Image.open(SRC).convert('RGB')
    w, h = im.size
    scene = im.crop((0, TOP, SPLIT_L, h))
    det = im.crop((SPLIT_R, TOP, w, h))
    fig = plt.figure(figsize=(7.1, 1.95))
    gs = fig.add_gridspec(1, 3, width_ratios=[6.1 / 4.1, scene.width / scene.height, det.width / det.height],
                          wspace=0.04, left=0, right=1, top=0.88, bottom=0)
    ax_a, ax_b, ax_c = (fig.add_subplot(gs[i]) for i in range(3))
    fp.draw(ax_a, k=1.15)
    for ax, img in ((ax_b, scene), (ax_c, det)):
        ax.imshow(img)
        ax.axis('off')
    for ax, t in ((ax_a, '(a) Floor plan of the living room'), (ax_b, '(b) Gazebo view of the living room'),
                  (ax_c, '(c) Detection in the mug scene')):   # 연구자 2026-12-01 "Floor plan 만으로는 일반화" — 이 장면의 평면도임을 제목에
        ax.set_title(t, fontsize=8, color=INK, loc='left', pad=3)
    OUT.mkdir(parents=True, exist_ok=True)
    for ext in ('pdf', 'png'):
        fig.savefig(OUT / f'r1_scene.{ext}', dpi=300, bbox_inches='tight', pad_inches=0.01)
    print('wrote', OUT / 'r1_scene.pdf')


if __name__ == '__main__':
    main()
