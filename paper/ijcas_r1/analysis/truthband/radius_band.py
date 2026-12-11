"""참값 띠 안에서 선언 반경 r(c) 가 줄었는가 — 모의 재심사 25 회차 심사자 2 M3-3 (ADR-0051 D69).

시계열 만들기(맥북 컨테이너, run 마다):
  truth_error.py --runs <run> --out results/runs_local/m3series/<run>.csv --series results/runs_local/m3series/<run>
  대상 run = supp12_k_{gemma-4-e4b,llama-3.2-11b-vision,gpt-4o}(측정 버퍼 β 0.35, 실제 신뢰도) ·
             supp4/supp9_user_object(명목 버퍼, 실제 신뢰도) · supp7/supp7_conf_ablation(명목 버퍼, 섞은 신뢰도).
  나머지 참값 셀의 B2 · B4 는 신뢰도 1 고정이라 반경이 변하지 않는다.
띠: g = d_truth − (1+β) r_min − δ ≤ 0.15 m (truth_hyp.H0). δ = r_enf − (1+β) r_decl.
출력: run · 기준선 · β 별 띠 시행 수, 띠 안에서 r_decl > r_min 이었던 시행 수, 띠 안 최대 감소(구간 최댓값 대비).
"""
import csv, glob, os, sys, collections
SD = sys.argv[1] if len(sys.argv) > 1 else 'results/runs_local/m3series'
res = collections.defaultdict(list)
for f in sorted(glob.glob(f'{SD}/*/*.csv')):
    run, name = f.split('/')[-2], os.path.basename(f)
    bl = next((b for b in ('b1a', 'b1b', 'b2', 'b3', 'b4', 'b0') if f'__{b}__' in name), '?')
    rows = list(csv.DictReader(open(f)))
    if not rows:
        continue
    rmin, beta = float(rows[0]['r_min']), float(rows[0]['beta'])
    n_band = above = 0; drop = 0.0; mx = None
    for r in rows:
        if r['d_truth'] == '':
            mx = None; continue
        rd = float(r['r_decl']); delta = float(r['r_enf']) - (1 + beta) * rd
        if float(r['d_truth']) - (1 + beta) * rmin - delta <= 0.15:
            n_band += 1; above += rd > rmin + 1e-3
            mx = rd if mx is None else max(mx, rd); drop = max(drop, mx - rd)
        else:
            mx = None
    if n_band:
        res[(run, bl, round(beta, 3))].append((above > 0, drop))
print('| run | 기준선 | β | 띠 시행 | 띠 안 r_decl > r_min | 띠 안 감소 > 1 mm | 최대 감소 [m] |')
print('|---|---|---|---|---|---|---|')
for (run, bl, beta), v in sorted(res.items()):
    print(f'| {run} | {bl} | {beta} | {len(v)} | {sum(a for a, _ in v)} | {sum(d > 1e-3 for _, d in v)} | {max(d for _, d in v):.3f} |')
