"""표 8 지연을 겹치는 시행 ID 없이 다시 계산 — latency.csv 의 run 블록 순서로 run 을 배정한다
(paper/figures/scripts/make_figures.py `_latency_runs` 와 같은 규칙, 추출 로그의 백본별 블록 길이로 확인).
s84_s86.py 의 표 8 은 run 열이 없어 Gemma 의 겹치는 20 시행을 뺐다. 사용: python3 latency_runblock.py"""
import csv
import math
import statistics as st
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[5] / 'paper/figures/scripts'))
import make_figures as mf  # noqa: E402


def load(p):
    return list(csv.DictReader(l for l in open(p, encoding='utf-8') if not l.startswith('# provenance')))


L, T = load('latency.csv'), load('t14_trials.csv')
runs, amb = mf._latency_runs(L, T)
print(f'겹치는 시행 ID 행 {amb}')
for bb in ('gpt-4o', 'gemma-4-e4b', 'llama-3.2-11b-vision'):
    xs = sorted(float(r['inference_latency_s']) for r, ru in zip(L, runs) if r['backbone'] == bb and ru == 'ijcas_r1_fullrun12')
    p95 = xs[min(len(xs) - 1, math.ceil(0.95 * len(xs)) - 1)]   # s84_s86.py pct 와 같은 규칙
    print(f'{bb}: 호출 {len(xs)} · 중앙 {st.median(xs):.2f} · 95% {p95:.2f} · 범위 {xs[0]:.2f}–{xs[-1]:.2f} · 중앙/50 ms {st.median(xs)/0.05:.0f} 배 · 최소/50 ms {xs[0]/0.05:.0f} 배')
