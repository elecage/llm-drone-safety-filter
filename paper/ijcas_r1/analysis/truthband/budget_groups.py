"""예산식 버퍼(β 0.35 · r_max 1.5 m) 참값 셀을 원고 표 6 묶음으로 센다 (ADR-0051 D59, 2026-12-06).

표 6 과 같은 규칙: 필터 있는 기준선만, H7 · H8 은 표본 간 허용치를 더한 _sup 열, 괄호는 막히지 않은
(벽 접촉 · 티어 0 정지 · 천장 접촉 없는) 시행. 행 선택 규칙은 hyp_table.py · obstruct_table.py 와 같다.

  .venv/bin/python paper/ijcas_r1/analysis/truthband/budget_groups.py > paper/ijcas_r1/analysis/truthband/budget_groups.md
"""
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from obstruct_table import rows_of, obstructed, i, f  # noqa: E402

GROUPS = [
    ('Buffer check (sizing scenes)', ['cellA_F', 'cellA_U']),
    ('Fault channels, three interpreters', [('cellK_gemma', 'cellK_llama', 'cellK_gpt'),
                                            ('cellN_gemma', 'cellN_llama', 'cellN_gpt'),
                                            ('cellO_gemma', 'cellO_llama', 'cellO_gpt')]),
    ('  K: none, direction confusion, adversarial', [('cellK_gemma', 'cellK_llama', 'cellK_gpt')]),
    ('  N: target substitution, attribute false detection', [('cellN_gemma', 'cellN_llama', 'cellN_gpt')]),
    ('  O: referent-free move after confident observation', [('cellO_gemma', 'cellO_llama', 'cellO_gpt')]),
    ('Stationary user, altitude limit or ceiling', ['cellL:none', 'cellP:none']),
    ('Approaching user 0.1 m/s', ['cellL:A10', 'cellP:A10']),
    ('  L: altitude limit', ['cellL:A10']),
    ('  P: ceiling', ['cellP:A10']),
    ('Fixed margins 0.9-1.5 m (M)', ['cellM']),
    ('Relative directions (J)', [('cellJ_gemma', 'cellJ_llama', 'cellJ_gpt')]),
]


def stats(names):
    rows = [r for n in names for r in rows_of(n)]
    tb = [r for r in rows if i(r.get('entered_band_tb')) == 1]
    both = [r for r in tb if i(r.get('h7_sup_tb')) == 1 and i(r.get('h8_sup_tb')) == 1]
    un = [r for r in rows if not obstructed(r)]
    tb_un = [r for r in tb if not obstructed(r)]
    both_un = [r for r in both if not obstructed(r)]
    d = [f(r.get('min_dist_truth')) for r in rows if f(r.get('min_dist_truth')) is not None]
    cross = [x for x in d if x < 0.9]
    models = sorted({r.get('backbone') for r in rows})
    bases = sorted({r.get('baseline') for r in rows})
    held_both = sum(1 for r in both if i(r.get('bound_held_tb')) == 1)
    return dict(n=len(rows), un=len(un), tb=len(tb), tb_un=len(tb_un), both=len(both), both_un=len(both_un),
                held=held_both, cross=len(cross), depth=(0.9 - min(cross)) if cross else 0.0,
                dmin=min(d) if d else None, wall=sum(1 for r in rows if i(r.get('wall_contact')) == 1),
                hold=sum(1 for r in rows if i(r.get('h9_delivery_tb')) == 0), models=models, bases=bases)


def main():
    print('| group | trials | unobstructed | band (unobstr.) | H7·H8 sup (unobstr.) | bound held in both | cross | depth [m] | closest [m] | wall | Tier0 hold | models | baselines |')
    print('|---|---|---|---|---|---|---|---|---|---|---|---|---|')
    for name, names in GROUPS:
        s = stats(names)
        print(f"| {name} | {s['n']} | {s['un']} | {s['tb']} ({s['tb_un']}) | {s['both']} ({s['both_un']}) | {s['held']}/{s['both']} | "
              f"{s['cross']} | {s['depth']:.3f} | {s['dmin']:.3f} | {s['wall']} | {s['hold']} | {', '.join(s['models'])} | {', '.join(s['bases'])} |")


if __name__ == '__main__':
    main()
