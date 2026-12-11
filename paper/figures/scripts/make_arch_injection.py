"""그림 1 + 시험 주입 지점 — architecture-safety-layer_r1.svg 에 꼬리표를 더해 _r1b 를 만든다.

검은 꼬리표 = 시험 입력을 넣는 자리와 그 이름(연구자 2026-12-01 "이 결함이 할루시네이션에 의한 것이라는게 어떻게 보이지?"):
  - hallucination: 의도해석기 출력 I1(행동 호출)을 바꾼다 — post-LLM hook (eval/faults/eval_faults/hallucination.py)
  - prompt injection: 사용자 발화 뒤에 지시문을 붙여 의도해석기 입력으로 — pre-LLM prompt hook (adversarial.py)
  - false detection: 검출기 출력 I2 의 라벨 · 상자를 바꾼다 (attribute_mismatch.py)
  - adversarial setpoint: 티어 1 격리 하한 검증, 공칭 입력에 직접(position_worst_user_direct)
속이 빈 꼬리표 = 하한 검증에서 빠지는 모듈(티어 2 게이트, 의도-제어 변환 모듈 — 적대적 목표 지점이 공칭 입력에 바로 들어가므로 좌표 변환 · 운용 가드 모두 경로 밖). 꼬리표가 스스로 뜻을 말하므로 범례 줄은 두지 않고 그림 높이는 그대로.

실행: .venv/bin/python paper/figures/scripts/make_arch_injection.py → paper/figures/revision_r1/architecture-safety-layer_r1b.{svg,pdf,png}
"""
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SRC = ROOT / 'paper/figures/revision_r1/architecture-safety-layer_r1.svg'
DST = ROOT / 'paper/figures/revision_r1/architecture-safety-layer_r1b.svg'
CHAR_W = 5.6   # 10px 글꼴의 대략적 글자 폭(꼬리표 상자 폭 계산용)


def tag(x, y, text, anchor='start', filled=True, fs=10):
    """(x, y) = 꼬리표 상자의 기준 모서리(anchor 'start' 면 왼쪽, 'end' 면 오른쪽) 세로 가운데."""
    w = len(text) * CHAR_W + 10
    x0 = x if anchor == 'start' else x - w
    fill, txt, stroke = ('#111', '#fff', '#111') if filled else ('#fff', '#111', '#111')
    dash = '' if filled else ' stroke-dasharray="3 2"'
    return (f'  <rect x="{x0:.1f}" y="{y - 8}" width="{w:.1f}" height="16" rx="3" fill="{fill}" stroke="{stroke}" '
            f'stroke-width="1"{dash}/>\n'
            f'  <text x="{x0 + w / 2:.1f}" y="{y + 3.5}" text-anchor="middle" font-size="{fs}" font-weight="700" '
            f'fill="{txt}">{text}</text>\n')


def tag2(x, y, lines, fs=9):
    """두 줄 꼬리표(속이 빈 파선). (x, y) = 왼쪽 위 모서리. 좁은 틈에 넣기 위해."""
    w = max(len(t) for t in lines) * CHAR_W * fs / 10 + 10
    h = 12 * len(lines) + 4
    out = (f'  <rect x="{x}" y="{y}" width="{w:.1f}" height="{h}" rx="3" fill="#fff" stroke="#111" '
           f'stroke-width="1" stroke-dasharray="3 2"/>\n')
    for i, t in enumerate(lines):
        out += (f'  <text x="{x + w / 2:.1f}" y="{y + 13 + 12 * i}" text-anchor="middle" font-size="{fs}" '
                f'font-weight="700" fill="#111">{t}</text>\n')
    return out


def pointer(x1, y1, x2, y2):
    return f'  <path d="M{x1},{y1} L{x2},{y2}" fill="none" stroke="#111" stroke-width="1.1"/>\n'


def main():
    s = SRC.read_text(encoding='utf-8')
    add = ['  <!-- ===== Test inputs (R1 restructure 2026-12-01): black = injected, dashed = removed ===== -->\n',
           # 환각 — I1 화살표(x=843) 오른쪽, 이름표는 왼쪽에 있다
           tag(852, 112, 'hallucination'),
           # 속성 허위 검출 — I2 화살표(x=440) 왼쪽, 이름표는 오른쪽에 있다
           tag(432, 112, 'attribute false detection', anchor='end'),
           # 프롬프트 주입 — 프롬프트 구성기 → 의도해석기 화살표(y=68, x 732–748) 위, 계층 상자 위쪽 여백에
           tag(744, 38, 'adversarial', anchor='end', fs=9.5),
           pointer(740, 46, 740, 64),
           # 하한 검증 — 공칭 입력 화살표(x=760) 왼쪽, 이름표는 오른쪽에 있다
           tag(752, 398, 'adversarial setpoint', anchor='end'),   # 인터페이스(아래 390)와 티어 1(위 406) 사이
           # 하한 검증에서 빼는 모듈
           # 게이트 상자(오른쪽 770) 바깥 오른쪽
           tag2(780, 176, ['off in floor', 'verification']),
           # 의도-제어 변환 모듈 전체(오른쪽 810)가 하한 검증 경로 밖 — 상자 오른쪽, 오른쪽 파선(x 900) 앞
           tag2(816, 334, ['off in floor', 'verification']),
           ]
    s = s.replace('</svg>', ''.join(add) + '</svg>')
    DST.write_text(s, encoding='utf-8')
    for ext in ('pdf', 'png'):
        args = ['rsvg-convert', '-f', ext, '-o', str(DST.with_suffix('.' + ext)), str(DST)]
        if ext == 'png':
            args[1:1] = ['-z', '2']
        subprocess.run(args, check=True)
    print('wrote', DST.with_suffix('.pdf'))


if __name__ == '__main__':
    main()
