"""RQ3 그림 — 의도해석기의 사고 방식(행동)과 추론 지연이 달라도 우리 기여의 결과는 바뀌지 않는다. 그레이스케일.

연구자 2026-12-01: "정확하게 말하면 모델의 사고 방식과 지연 시간이 우리 결과에 영향을 주는가".
가로(입력) = 의도해석기 세 개(범주라 점을 선으로 잇지 않는다). 위 줄 = 의도해석기마다 다른 것(입력),
아래 줄 = 같게 나온 우리 결과(출력).
  (a) 사고 방식: 의도해석기 호출 중 확인 질문의 비율 — 머그컵 장면(모호) · 소파 장면(단일) (t14_trials n_ask / n_calls)
  (b) 지연: 호출당 추론 지연, 점 = 중앙값, 수염 = 5–95 백분위 (latency.csv)
  (c) C1: 최소 마진 위반 비율 V_floor(통합 스택 시행 평균) — B0 와 필터가 있는 B1a–B4
  (d) C1: 가장 가까이 간 시행의 최소 마진 위 여유(통합 스택, 모든 조건) — B1a · B2 · B1b
  (e) C2: B2 의 평균 회피 반경(소파 장면 · 결함 없음, 작업 성공 30/30 씩)
데이터: 태그 16 본 수집(final_t16 의 per_trial · t14_trials · latency, ijcas_r1_fullrun12, 하한 검증 제외).

실행: .venv/bin/python paper/figures/scripts/make_rq3_fig.py → paper/figures/revision_r1/r1_rq3.{pdf,png} (7.4) · r1_latency_main.{pdf,png} (7.6)
2026-12-04 연구자 "두 장으로 나누기": (b) 지연 판을 7.6 그림으로 분리, 이 그림의 판 이름은 (a)–(d) 로 다시 붙임.
"""
import csv
import re
import statistics as st
import sys
from pathlib import Path

import matplotlib

matplotlib.use('Agg')
import matplotlib.pyplot as plt  # noqa: E402

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / 'paper/figures/scripts'))
OUT = ROOT / 'paper/figures/revision_r1'
A = ROOT / 'paper/ijcas_r1/analysis'
T16 = A / 'fullrun/final_t16'
FULL_RUN = 'ijcas_r1_fullrun12'
PERIOD = 0.05
R_MIN = 0.9
INK, MID, LIGHT = '#222222', '#4a4a4a', '#9a9a9a'
BB = [('gpt-4o', 'GPT-4o'), ('gemma-4-e4b', 'Gemma 4\nE4B'), ('llama-3.2-11b-vision', 'Llama 3.2\n11B-Vision')]


def load(path):
    with path.open(encoding='utf-8') as f:
        return list(csv.DictReader(l for l in f if not l.startswith('#')))


def pct(v, p):
    v = sorted(v)
    return v[min(len(v) - 1, int(round(p * (len(v) - 1))))]


def llm_latency():
    """본 수집 호출만 — make_figures._latency_runs 와 같은 배정 규칙(latency.csv 에 run 열이 없다)."""
    import make_figures as mf
    lat, t14 = load(T16 / 'latency.csv'), load(T16 / 't14_trials.csv')
    runs, _ = mf._latency_runs(lat, t14)
    out = {}
    for bb, _ in BB:
        out[bb] = [float(r['inference_latency_s']) for r, run in zip(lat, runs) if run == FULL_RUN and r['backbone'] == bb]
    return out


def bench(path, pattern):
    """요약 줄에서 (median, p95) [s]."""
    txt = path.read_text(encoding='utf-8')
    best = None
    for line in txt.splitlines():
        if re.search(pattern, line):
            med = float(re.search(r'median\s+([\d.]+)', line).group(1)) * 1e-6
            p95 = float(re.search(r'p95\s+([\d.]+)', line).group(1)) * 1e-6
            if best is None or med > best[0]:
                best = (med, p95)
        if best and pattern == 'active\\+sat':
            break
    return best


def main():
    lat = llm_latency()
    per = [r for r in load(T16 / 'per_trial.csv') if r['run'] == FULL_RUN and r['min_dist_true']]
    integ = [r for r in per if r['fault_variant'] != 'position_worst_user_direct']
    t14 = [r for r in load(T16 / 't14_trials.csv')
           if r['run'] == FULL_RUN and r['fault_variant'] != 'position_worst_user_direct']
    names = ['GPT-4o', 'Gemma', 'Llama']   # 전체 이름은 캡션
    X = list(range(len(BB)))

    def sel(bb, bl, **kw):
        return [r for r in integ if r['backbone'] == bb and r['baseline'] == bl
                and all(r[k] == v for k, v in kw.items())]

    # 2026-12-04 연구자 "두 장으로 나누기": 지연 판(b)을 7.6 그림(r1_latency_main)으로 옮기고, 이 그림은 7.4 의 주장
    # "세 의도해석기는 다른 길로 갔지만 최소 마진 결과와 변조 반경은 같았다" 만 그린다 — 한 줄 네 판.
    fig = plt.figure(figsize=(7.1, 3.0))
    gs = fig.add_gridspec(2, 2, hspace=0.62, wspace=0.42)
    ax_a, ax_c, ax_d, ax_e = (fig.add_subplot(gs[i // 2, i % 2]) for i in range(4))
    ax_b = None
    # 줄 제목은 두지 않는다(연구자 2026-12-01 "타이틀을 왜 넣었어, 쓸데없이") — 위 = 입력, 아래 = 결과는 캡션으로.

    # (a) 사고 방식 — 확인 질문 비율
    for k, (sc, lab, face) in enumerate((('S5', 'mug scene (ambiguous)', INK), ('S6', 'sofa scene (single)', 'white'))):
        for i, (bb, _) in enumerate(BB):
            s = [r for r in t14 if r['backbone'] == bb and r['scenario'] == sc]
            calls = sum(int(float(r['n_calls'] or 0)) for r in s)
            asks = sum(int(float(r['n_ask'] or 0)) for r in s)
            x = i + (k - 0.5) * 0.3
            ax_a.bar(x, asks / calls, width=0.28, color=face, edgecolor=INK, lw=0.6, label=lab if i == 0 else None)
            ax_a.text(x, asks / calls + 0.03, (f'{100 * asks / calls:.0f}%' if asks / calls >= 0.1 else f'{100 * asks / calls:.1f}%'), fontsize=5.8, color=INK, ha='center',
                      va='bottom')
            print(f'(a) {bb:22s} {sc} ask {asks}/{calls}')
    ax_a.set_ylim(0, 1.3)
    ax_a.set_yticks([0, 0.5, 1])
    ax_a.set_yticklabels(['0', '50%', '100%'])
    ax_a.set_ylabel('confirmation questions\nper call', fontsize=7)
    ax_a.set_title('(a) Response style', fontsize=7.8, color=INK, loc='left')
    ax_a.legend(fontsize=6, frameon=False, loc='upper right', handlelength=1.0, borderaxespad=0.1)
    def dots(ax, ys, mk, face, lab):
        ax.plot(X, ys, mk, ms=4.5, mfc=face, mec=INK, mew=0.9, ls='none', zorder=3)
        ax.text(X[-1] + 0.22, ys[-1], lab, fontsize=6, color=INK, ha='left', va='center')
        print(f'    {lab:16s}', ' '.join(f'{y:.4f}' for y in ys))

    # (c) 위반 비율
    print('(c)')
    vf = lambda bb, bls: (lambda v: sum(v) / len(v))([float(r['V_floor']) for bl in bls for r in sel(bb, bl)])
    dots(ax_c, [vf(bb, ['b0']) for bb, _ in BB], 'o', 'white', 'B0')
    dots(ax_c, [vf(bb, ['b1a', 'b1b', 'b2', 'b3', 'b4']) for bb, _ in BB], 's', INK, 'B1a–B4')
    ax_c.set_ylim(-0.012, 0.2)
    ax_c.set_yticks([0, 0.1, 0.2])
    ax_c.set_ylabel(r'violation rate $V_\mathrm{floor}$', fontsize=7)
    ax_c.set_title('(b) Minimum-margin violation', fontsize=7.8, color=INK, loc='left')
    # (d) 가장 가까이 간 시행의 여유
    print('(d)')
    mc = lambda rows: min(float(r['min_dist_true']) - R_MIN for r in rows)
    for bl, mk, face, lab in (('b1b', 'D', 'white', 'B1b'), ('b2', 's', INK, 'B2'), ('b1a', 'o', '#9a9a9a', 'B1a')):
        dots(ax_d, [mc(sel(bb, bl)) for bb, _ in BB], mk, face, lab)
    ax_d.axhline(0, color=INK, lw=0.8)
    ax_d.text(X[-1] + 0.9, -0.04, r'$r_\mathrm{min}$', fontsize=6, color=INK, ha='right', va='top')
    ax_d.set_ylim(-0.2, 1.35)
    ax_d.set_yticks([0, 0.4, 0.8, 1.2])
    ax_d.set_ylabel('smallest clearance\nabove ' + r'$r_\mathrm{min}$ [m]', fontsize=7)
    ax_d.set_title('(c) Closest approach', fontsize=7.8, color=INK, loc='left')
    # (e) 변조 반경
    print('(e)')
    rb = [st.mean(float(r['bar_r']) for r in sel(bb, 'b2', scenario='S6', fault_class='none')) for bb, _ in BB]
    dots(ax_e, rb, 's', INK, 'B2')
    ax_e.axhline(1.8, color=MID, lw=0.8, ls=(0, (1.2, 1.6)))
    ax_e.text(X[0] - 0.3, 1.83, r'B1b radius $r_\mathrm{max}$', fontsize=5.8, color=MID, ha='left', va='bottom')
    ax_e.text(X[1], rb[1] - 0.09, 'task success 30/30 each', fontsize=5.8, color=INK, ha='center', va='top')
    ax_e.set_ylim(0.8, 2.0)
    ax_e.set_yticks([1.0, 1.4, 1.8])
    ax_e.set_ylabel('mean avoidance\nradius ' + r'$\bar r$ [m]', fontsize=7)
    ax_e.set_title('(d) Modulated radius, sofa', fontsize=7.8, color=INK, loc='left')
    for ax in (ax_a, ax_c, ax_d, ax_e):
        ax.set_xticks(X)
        ax.set_xticklabels(names, fontsize=6)
        ax.set_xlim(-0.5, len(X) - 0.5 + (0.6 if ax in (ax_c, ax_d, ax_e) else 0))
        ax.tick_params(labelsize=6.3)
        for sp in ('top', 'right'):
            ax.spines[sp].set_visible(False)
    OUT.mkdir(parents=True, exist_ok=True)
    for ext in ('pdf', 'png'):
        fig.savefig(OUT / f'r1_rq3.{ext}', dpi=200, bbox_inches='tight', pad_inches=0.02)
    print('wrote', OUT / 'r1_rq3.pdf')
    latency_fig(lat)


def latency_fig(lat):
    """7.6 그림 — 주장: 추론 지연은 안전 루프 주기 50 ms 의 56–90 배지만, 안전 명령 간격은 어느 모델에서나 50 ms 에 머문다.
    가로 = 의도해석기(범주, 선으로 잇지 않는다), 세로 = 시간(로그). 검은 점 = 호출당 추론 지연, 흰 점 = 시행마다 가장 긴
    안전 명령 간격 τ_loop. 점 = 중앙값, 수염 = 5–95 백분위. 점선 = 티어 1 설계 주기 50 ms. 자료: 본 수집 전 시행(통합 스택 + 하한 검증),
    ESM 그림 S3(r1_latency)과 같은 선택(make_figures.r1_latency)."""
    per = [r for r in load(T16 / 'per_trial.csv') if r['run'] == FULL_RUN]
    fig, ax = plt.subplots(figsize=(3.4, 2.15))
    for i, (bb, _) in enumerate(BB):
        tau = [float(r['tau_loop']) for r in per if r['backbone'] == bb and r['tau_loop'] not in ('', None)]
        for v, dx, face, lab in ((lat[bb], -0.12, INK, 'interpreter call'), (tau, 0.12, 'white', r'largest safe-command interval $\tau_\mathrm{loop}$')):
            med, lo, hi = st.median(v), pct(v, 0.05), pct(v, 0.95)
            ax.plot([i + dx, i + dx], [lo, hi], color=INK, lw=0.9)
            ax.plot(i + dx, med, 'o', ms=4.5, mfc=face, mec=INK, mew=0.9, label=lab if i == 0 else None)
            print(f'(7.6) {bb:22s} {lab[:16]:16s} n {len(v)} median {med:.4f} p5 {lo:.4f} p95 {hi:.4f} max {max(v):.3f}')
        ax.text(i - 0.2, st.median(lat[bb]), f'{st.median(lat[bb]) / PERIOD:.0f}' + r'$\times$', fontsize=6, color=INK, ha='right', va='center')
    ax.axhline(PERIOD, color=MID, lw=0.8, ls=(0, (3, 2)))
    ax.text(2.45, PERIOD * 1.25, 'Tier 1 period 50 ms', fontsize=6, color=MID, ha='right', va='bottom')
    ax.set_yscale('log')
    ax.set_ylim(0.02, 20)
    ax.set_yticks([0.05, 0.5, 5])
    ax.set_yticklabels(['0.05', '0.5', '5'])
    ax.set_ylabel('time [s]', fontsize=7)
    ax.set_xticks(range(len(BB)))
    ax.set_xticklabels(['GPT-4o', 'Gemma', 'Llama'], fontsize=6.5)
    ax.set_xlim(-0.6, len(BB) - 0.4)
    ax.tick_params(labelsize=6.3)
    ax.legend(fontsize=6, frameon=False, loc='upper left', handlelength=1.0, borderaxespad=0.1)
    for sp in ('top', 'right'):
        ax.spines[sp].set_visible(False)
    for ext in ('pdf', 'png'):
        fig.savefig(OUT / f'r1_latency_main.{ext}', dpi=200, bbox_inches='tight', pad_inches=0.02)
    print('wrote', OUT / 'r1_latency_main.pdf')


if __name__ == '__main__':
    main()
