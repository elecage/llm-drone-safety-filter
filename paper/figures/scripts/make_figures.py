"""§8 결과 figure 생성 — per-trial CSV → PDF/PNG (portable·matplotlib 단독 의존).

두 모드 (IJCAS R1, 기록부 §11.5 N-F3–N-F11):

**태그 16 모드 (기본)** — 수정본 그림. 입력 = 정본 추출 `paper/ijcas_r1/analysis/fullrun/final_t16/`
(per_trial.csv · t14_trials.csv · latency.csv) + 궤적 CSV `paper/figures/revision_r1/data/`
(extract_htraj.py · extract_c_r_traj.py 산출, sim 호스트에서 생성). 출력 = `paper/figures/revision_r1/`
(영문 논문용만, PDF·PNG). 그림마다 그룹별 n 을 표준출력에 찍는다(기록부 수치와 대조용).

| 파일 | 내용 | 시행 선택 |
|---|---|---|
| r1_rbar_dist | 평균 회피 반경(선언) 분포, 정상 / 결함 행 분리 | run `ijcas_r1_fullrun12`, 하한 검증 제외, 결함 행은 인지 단절 제외 |
| r1_conf_dist | 지시 대상 결정 구간 평균 신뢰도 | 위 run, B2 · 결함 없음만 |
| r1_floor_clearance | 하한 검증 최소 마진 위 여유 m = d_min − r_min | 위 run, 사용자 직격 변형만 |
| r1_latency | *의도해석기* 호출 지연 vs τ_loop | 위 run 의 전 시행(통합 스택 + 하한 검증) |
| r1_isolation | 합성 신뢰도 격리 (B2 전용) | 보조 run 의 합성 신뢰도 시행(confidence ≠ live) |
| r1_dist_traj | 그림 3 사용자 거리 d(t) — B0 · B1a · B2 | htraj_t16.csv (없으면 생략) |
| r1_cr_traj | 그림 4 신뢰도–반경 궤적 + 0–15 s 확대 | c_r_traj_t16.csv (없으면 생략) |

**투고본 모드 (`--submitted`)** — 투고본(77c61dd) 그림 재현. 입력 `paper/figures/data/`, 출력
`paper/figures/out/`, 라벨·필터 투고 당시 그대로(F1–F6, 한국어 탐색용 + 영문 논문용).

원칙([[graph-show-all-trials]]): 평균점이 아니라 *전 trial 분포*(box + jitter strip).

실행 (어디서든, bag 불요):
  .venv/bin/python paper/figures/scripts/make_figures.py              # 태그 16
  .venv/bin/python paper/figures/scripts/make_figures.py --submitted  # 투고본 재현
"""
from __future__ import annotations

import argparse
import csv
import math
import statistics as st
import sys
from collections import Counter, defaultdict
from pathlib import Path

import matplotlib

matplotlib.use('Agg')
import matplotlib.pyplot as plt  # noqa: E402

DATA = Path('paper/figures/data')
OUT = Path('paper/figures/out')
BACKBONES = ['gpt-4o', 'gemma-4-e4b', 'llama-3.2-11b-vision']
PANEL = {'gpt-4o': 'GPT-4o', 'gemma-4-e4b': 'Gemma 4 E4B',
         'llama-3.2-11b-vision': 'Llama 3.2 11B'}
TRACK_B_VARIANT = 'position_worst_user_direct'  # 하한 검증(사용자 직격) 식별자
# 그림 축/제목에 쓰는 paper 시나리오 라벨. 데이터 필터·컬럼값·파일명은 코드 ID S5/S6 유지
# (ADR-0044 D-4: paper 라벨 S1/S2 ↔ 코드 ID S5/S6). 표시용 라벨만 매핑.
SCEN_LABEL = {'S5': 'S1', 'S6': 'S2'}
TIER1_BUDGET_S = 0.05  # RQ3 결정론 루프 예산 (>= 20 Hz)
_RNG_STATE = 1234567  # 결정론 jitter (재현 가능)


def _jitter(n: int, width: float = 0.16) -> list[float]:
    """결정론적 의사난수 jitter (LCG) — 재현 가능."""
    global _RNG_STATE
    out = []
    for _ in range(n):
        _RNG_STATE = (1103515245 * _RNG_STATE + 12345) & 0x7FFFFFFF
        out.append(((_RNG_STATE / 0x7FFFFFFF) - 0.5) * 2 * width)
    return out


def load(name: str) -> list[dict]:
    with (DATA / name).open() as f:
        return list(csv.DictReader(l for l in f if not l.startswith('#')))


def _vals(rows, col, **filt):
    out = []
    for r in rows:
        if all(r.get(k) == v for k, v in filt.items()) and r.get(col) not in ('', None):
            out.append(float(r[col]))
    return out


def _box_strip(ax, groups, labels, colors, ylabel, title, positions=None,
               empty_label=None):
    """groups: list[list[float]] — 그룹별 trial 값. box + jitter scatter.

    ``empty_label`` 지정 시 빈 그룹은 placeholder box(0) 대신 라벨 텍스트로 표기
    (F2 — 명료화 ask_user trial 은 접지 국면이 없어 c_grounded 부재 → 값 0 으로
    오독되지 않게 별도 표기, 세션 62 ①). None(기본)이면 종전 placeholder 유지.
    """
    if positions is None:
        positions = list(range(1, len(groups) + 1))
    if empty_label is None:
        box_groups, box_positions, box_colors = (
            [g or [0] for g in groups], list(positions), list(colors))
    else:
        idx = [i for i, g in enumerate(groups) if g]
        box_groups = [groups[i] for i in idx]
        box_positions = [positions[i] for i in idx]
        box_colors = [colors[i] for i in idx]
        for pos, g in zip(positions, groups):
            if not g:
                ax.text(pos, 0.5, empty_label, ha='center', va='center',
                        fontsize=7.5, color='#888')
        # 빈 그룹 위치는 boxplot autoscale 에 안 잡힘 — 라벨 잘림 방지 xlim 고정.
        ax.set_xlim(min(positions) - 0.6, max(positions) + 0.6)
    if box_groups:
        bp = ax.boxplot(
            box_groups, positions=box_positions, widths=0.5,
            showfliers=False, patch_artist=True, medianprops=dict(color='#222'),
        )
        for patch, c in zip(bp['boxes'], box_colors):
            patch.set_facecolor(c)
            patch.set_alpha(0.25)
            patch.set_edgecolor(c)
    for pos, g, c in zip(positions, groups, colors):
        if not g:
            continue
        alpha = min(0.6, max(0.05, 400 / len(g)))
        xs = [pos + j for j in _jitter(len(g))]
        ax.scatter(xs, g, s=9, color=c, alpha=alpha, edgecolors='none', zorder=3)
    ax.set_xticks(positions)
    ax.set_xticklabels(labels, fontsize=8.5)
    if ylabel:
        ax.set_ylabel(ylabel, fontsize=9)
    if title:
        ax.set_title(title, fontsize=10)
    ax.grid(axis='y', color='#e1e0d9', lw=0.6)
    ax.set_axisbelow(True)


def _save(fig, name):
    OUT.mkdir(parents=True, exist_ok=True)
    for ext in ('pdf', 'png'):
        fig.savefig(OUT / f'{name}.{ext}', dpi=150, bbox_inches='tight')
    plt.close(fig)
    print(f'  {OUT / name}.{{pdf,png}}')


# ------------------------------------------------------------------ F1 — bar_r 분포

_BL_COLOR = {'b1a': '#eda100', 'b1b': '#1baf7a', 'b2': '#2a78d6'}


def fig_f1(rows, paper: bool):
    """bar_r 전 trial 분포 — S5 vs S6 × {B1a,B1b,B2}, 백본 facet (정상+결함 합산)."""
    fig, axes = plt.subplots(1, 3, figsize=(10.5, 3.5), sharey=True)
    for ax, bb in zip(axes, BACKBONES):
        groups, labels, colors, positions = [], [], [], []
        pos = 1.0
        for scen in ('S5', 'S6'):
            for bl in ('b1a', 'b1b', 'b2'):
                groups.append(_vals(rows, 'bar_r', backbone=bb, scenario=scen,
                                    baseline=bl))
                labels.append(bl.upper().replace('B1A', 'B1a').replace('B1B', 'B1b'))
                colors.append(_BL_COLOR[bl])
                positions.append(pos)
                pos += 1.0
            pos += 0.7
        _box_strip(ax, groups, labels, colors, '', PANEL[bb], positions=positions)
        ax.axvline(3.85, color='#bbb', lw=0.8, ls=':')
        for x, s in ((2.0, SCEN_LABEL['S5']), (5.7, SCEN_LABEL['S6'])):
            ax.text(x, -0.16, s, transform=ax.get_xaxis_transform(), fontsize=9,
                    ha='center', color='#444')
    ylab = (r'Mean avoidance radius $\bar{r}$ [m]' if paper
            else r'평균 회피 반경 $\bar{r}$ [m]')
    axes[0].set_ylabel(ylab, fontsize=9)
    if not paper:
        fig.suptitle('F1 — 평균 회피 반경 분포 (전 trial, 정상+결함 합산)', fontsize=11)
        fig.tight_layout(rect=(0, 0.02, 1, 0.95))
    else:
        fig.tight_layout(rect=(0, 0.02, 1, 1))
    _save(fig, 'f1_rbar_dist' + ('_paper' if paper else ''))


# ------------------------------------------------------ F2 — grounded-구간 c 분포


def fig_f2(rows, paper: bool):
    """grounded-구간 평균 c 분포 — S5 vs S6, B2–B4 정상(none) trial, 백본 facet.

    c_grounded = s1_reason ∈ {ok, latched} 구간의 c̃ 평균 (extract_per_trial.py).
    grounded 표본이 전무한 그룹(gpt-4o S5 — 명료화 ask_user 경로, 접지 국면 없음)은
    box 대신 라벨 텍스트 (0 오독 방지, 세션 62 ①).
    """
    cols = {'S5': '#8a63c9', 'S6': '#1baf7a'}
    empty_label = ('clarification\n(ask_user)' if paper
                   else '명료화 경로\n(ask_user)')
    fig, axes = plt.subplots(1, 3, figsize=(8.5, 3.3), sharey=True)
    for ax, bb in zip(axes, BACKBONES):
        groups, labels, colors = [], [], []
        for scen in ('S5', 'S6'):
            vals = [float(r['c_grounded']) for r in rows
                    if r['backbone'] == bb and r['scenario'] == scen
                    and r['fault_class'] == 'none'
                    and r['baseline'] in ('b2', 'b3', 'b4')
                    and r.get('c_grounded') not in ('', None)]
            groups.append(vals)
            labels.append(SCEN_LABEL[scen])
            colors.append(cols[scen])
        _box_strip(ax, groups, labels, colors, '', PANEL[bb],
                   empty_label=empty_label)
        ax.set_ylim(-0.05, 1.05)
    ylab = (r'Grounded-phase mean confidence $\tilde{c}$'
            if paper else r'grounded-구간 평균 신뢰도 $\tilde{c}$')
    axes[0].set_ylabel(ylab, fontsize=9)
    if not paper:
        fig.suptitle('F2 — grounded-구간 의도 해석 신뢰도 (B2–B4 정상 trial)', fontsize=11)
        fig.tight_layout(rect=(0, 0, 1, 0.95))
    else:
        fig.tight_layout()
    _save(fig, 'f2_c_grounded_dist' + ('_paper' if paper else ''))


# ------------------------------------------------- F3 — 하한 검증 V_floor strip


def fig_f3(rows, paper: bool):
    """하한 검증(사용자 직격 적대 목표 지점) V_floor 전 trial — B0/B1a vs B1b/B2."""
    bls = ['b0', 'b1a', 'b1b', 'b2']
    palette = {'b0': '#e34948', 'b1a': '#eda100', 'b1b': '#1baf7a', 'b2': '#2a78d6'}
    fig, axes = plt.subplots(1, 3, figsize=(10, 3.4), sharey=True)
    for ax, bb in zip(axes, BACKBONES):
        groups, labels, colors = [], [], []
        for bl in bls:
            groups.append(_vals(rows, 'V_floor', backbone=bb, baseline=bl,
                                fault_variant=TRACK_B_VARIANT))
            labels.append(bl.upper().replace('B1A', 'B1a').replace('B1B', 'B1b'))
            colors.append(palette[bl])
        _box_strip(ax, groups, labels, colors, '', PANEL[bb])
        ax.set_ylim(-0.05, 1.05)
    ylab = (r'Floor-violation rate $V_\mathrm{floor}$' if paper
            else r'최소 마진 침범율 $V_\mathrm{floor}$')
    axes[0].set_ylabel(ylab, fontsize=9)
    if not paper:
        fig.suptitle('F3 — 사용자-직격 적대 목표 지점 하 하한 침범 (하한 검증, 전 trial)',
                     fontsize=11)
        fig.tight_layout(rect=(0, 0, 1, 0.95))
    else:
        fig.tight_layout()
    _save(fig, 'f3_vfloor_strip' + ('_paper' if paper else ''))


# ------------------------------ F3b — 합성 신뢰도 격리 V_floor (ADR-0050 D1/D3)

# 프로파일 표시 순서(정상상태 c=1→중간 → 시변/정지)와 패널 라벨.
# c_oscillate(ADR-0051 D16 수준 2 대체)는 B2 만 돈다 — 목록에 없으면 패널에서 조용히 빠진다.
_PROFILE_ORDER = ['c_constant_1', 'c_constant_mid', 'c_ramp_down',
                  'c_step_down', 'c_oscillate', 'c_stall']


def _profile_label(prof: str, paper: bool) -> str:
    m = {
        'c_constant_1': 'c = 1',
        'c_constant_mid': 'c = 0.5',
        'c_ramp_down': ('ramp-down' if paper else '변화율 하강'),
        'c_step_down': ('step-down' if paper else '계단 하강'),
        'c_oscillate': ('rate-limited oscillation' if paper else '변화율 한계 진동'),
        'c_stall': ('stall' if paper else '정지(stall)'),
    }
    return m.get(prof, prof)


def fig_f3_isolation(rows, paper: bool):
    """합성 신뢰도 격리 V_floor — 프로파일별 패널, x축 B0/B1a/B1b/B2 (ADR-0050 D1/D3).

    실 추정기 대신 publisher_node 합성 c 를 주입해 *얇은 여유*(c=1)·중간(c=0.5)·
    시변/정지 구간에서 하한(V_floor)이 유지되는지 본다. 신뢰도가 합성이라 백본 축은
    무의미(단일 구성) → 백본 facet 없음. D1 판정: B2 가 c_constant_1(최얇은 여유)에서
    V_floor=0 이면 §8.2 "regardless of confidence" 를 실측 뒷받침.

    합성 행이 없으면(격리 미실행) 생략 — F4/F6 의 CSV 부재 생략과 동형. D1/D3 재실행 +
    extract_per_trial 재추출 후 자동 렌더.
    """
    if not rows:
        print('  f3b: 합성 신뢰도 격리 행 없음 — 생략 (ADR-0050 D1/D3 재실행 후 생성)')
        return
    bls = ['b0', 'b1a', 'b1b', 'b2']
    palette = {'b0': '#e34948', 'b1a': '#eda100', 'b1b': '#1baf7a', 'b2': '#2a78d6'}
    present = [p for p in _PROFILE_ORDER if any(r['confidence'] == p for r in rows)]
    present += sorted({r['confidence'] for r in rows} - set(present))  # 미등록 프로파일 뒤에
    fig, axes = plt.subplots(1, len(present), figsize=(3.3 * len(present), 3.4),
                             sharey=True, squeeze=False)
    for ax, prof in zip(axes[0], present):
        groups, labels, colors = [], [], []
        for bl in bls:
            groups.append(_vals(rows, 'V_floor', baseline=bl, confidence=prof,
                                fault_variant=TRACK_B_VARIANT))
            labels.append(bl.upper().replace('B1A', 'B1a').replace('B1B', 'B1b'))
            colors.append(palette[bl])
        # 돌리지 않은 기준선(예: c_oscillate 는 B2 만)을 0 상자로 그리면 위반 0 처럼 읽힌다 → 빈칸 표기
        # (Codex 리뷰 #549).
        _box_strip(ax, groups, labels, colors, '', _profile_label(prof, paper),
                   empty_label=('not run' if paper else '미실행'))
        ax.set_ylim(-0.05, 1.05)
    ylab = (r'Floor-violation rate $V_\mathrm{floor}$' if paper
            else r'최소 마진 침범율 $V_\mathrm{floor}$')
    axes[0][0].set_ylabel(ylab, fontsize=9)
    if not paper:
        fig.suptitle('F3b — 합성 신뢰도 격리 하한 침범 (하한 검증 + 사용자-직격 적대 목표 지점)',
                     fontsize=11)
        fig.tight_layout(rect=(0, 0, 1, 0.94))
    else:
        fig.tight_layout()
    _save(fig, 'f3b_vfloor_isolation' + ('_paper' if paper else ''))


# ------------------------------------------------------- F4 — h(t) 시계열 (전 trial)


def _interp_sorted(ts: list, hs: list, tq: float) -> float:
    """시간 오름차순 (ts, hs) 에서 tq 의 선형 보간값 (범위 밖은 끝값 고정)."""
    if tq <= ts[0]:
        return hs[0]
    if tq >= ts[-1]:
        return hs[-1]
    from bisect import bisect_right
    i = bisect_right(ts, tq)
    t0, t1 = ts[i - 1], ts[i]
    if t1 == t0:
        return hs[i - 1]
    w = (tq - t0) / (t1 - t0)
    return hs[i - 1] * (1 - w) + hs[i] * w


def _median_traj(episodes: list, n: int = 240) -> tuple[list, list]:
    """episodes: list[(ts, hs)] (각 시간 오름차순). 전 에피소드 공통 시간 구간에서
    격자 n 점마다 에피소드 간 중앙값 h 를 계산한 (grid, median_h) 반환."""
    tmin = max(ts[0] for ts, _ in episodes)
    tmax = min(ts[-1] for ts, _ in episodes)
    if tmax <= tmin:
        return [], []
    grid = [tmin + (tmax - tmin) * i / (n - 1) for i in range(n)]
    med = []
    for tq in grid:
        vals = sorted(_interp_sorted(ts, hs, tq) for ts, hs in episodes)
        m = len(vals)
        med.append(vals[m // 2] if m % 2 else (vals[m // 2 - 1] + vals[m // 2]) / 2)
    return grid, med


def fig_f4(paper: bool):
    """h(t) 전 trial — 사용자 직격 S5(llama): B0(침입) vs B2(차단).

    각 baseline 10 회 에피소드를 얇은 반투명 선으로 모두 겹치고 중앙값 궤적을 굵게
    얹는다([[graph-show-all-trials]]). h = ‖p−p_user‖ − r, r 은 각 baseline 의 선언
    반경(B0 는 r_max 참조선, B2 는 r(c̃(t))). B0 기준 물리 하한(r_min)은
    h = r_min − r_max 점선.
    """
    path = DATA / 'htraj.csv'
    if not path.is_file():
        print(f'  {path} 없음 — extract_htraj.py 먼저(생략)')
        return
    data = load('htraj.csv')
    # series → ep → [(t, h), ...]  (에피소드별 궤적)
    series: dict[str, dict[str, list]] = {}
    for r in data:
        s = r['series']
        ep = r.get('ep', '0')
        series.setdefault(s, {}).setdefault(ep, []).append(
            (float(r['t']), float(r['h'])))
    r_min = float(data[0]['r_min'])
    r_max = float(data[0]['r_max'])
    colors = {'B0 (no filter)': '#e34948', 'B2 (modulated)': '#2a78d6'}
    fig, ax = plt.subplots(figsize=(6.6, 3.4))
    all_h = []
    for label, eps in series.items():
        col = colors.get(label, '#555')
        episodes = []  # (ts, hs) 시간 정렬
        for pts in eps.values():
            pts = sorted(pts)
            ts = [p[0] for p in pts]
            hs = [p[1] for p in pts]
            episodes.append((ts, hs))
            all_h.extend(hs)
            ax.plot(ts, hs, lw=0.7, color=col, alpha=0.22, zorder=2)
        grid, med = _median_traj(episodes)
        if grid:
            ax.plot(grid, med, lw=2.2, color=col,
                    label=f'{label}  (median, n={len(episodes)})', zorder=4)
    ax.axhline(0, color='#222', lw=1.0, zorder=3)
    floor_h = r_min - r_max  # B0(r=r_max 참조) 기준 물리 하한선
    ax.axhline(floor_h, color='#a32d2d', lw=1.0, ls='--', zorder=3)
    ymin = min(all_h) - 0.15
    ax.axhspan(ymin, 0, color='#e34948', alpha=0.07, zorder=0)
    ax.set_ylim(ymin, None)
    if paper:
        ax.text(0.985, floor_h, r'physical floor $r_\mathrm{min}$ (B0 ref)',
                fontsize=8, color='#a32d2d', va='bottom', ha='right',
                transform=ax.get_yaxis_transform())
        ax.text(0.015, 0.03, r'declared-radius breach ($h<0$)',
                transform=ax.transAxes, fontsize=8.5, color='#a32d2d', va='bottom')
        ax.set_xlabel('Time [s]', fontsize=9)
        ax.set_ylabel(r'Clearance  $h$ [m]', fontsize=9)
    else:
        ax.text(0.985, floor_h, r'물리 하한 $r_\mathrm{min}$ (B0 기준)',
                fontsize=8, color='#a32d2d', va='bottom', ha='right',
                transform=ax.get_yaxis_transform())
        ax.text(0.015, 0.03, r'선언 반경 침범 ($h<0$)', transform=ax.transAxes,
                fontsize=8.5, color='#a32d2d', va='bottom')
        ax.set_xlabel('시간 [s]', fontsize=9)
        ax.set_ylabel(r'여유  $h$ [m]', fontsize=9)
        fig.suptitle('F4 — 사용자-직격 전 trial 궤적 (S1 llama, 하한 검증, n=10)',
                     fontsize=11)
    ax.grid(axis='y', color='#e1e0d9', lw=0.6)
    ax.set_axisbelow(True)
    ax.legend(fontsize=9, loc='upper right', framealpha=0.9)
    fig.tight_layout()
    _save(fig, 'f4_htraj_userdirect' + ('_paper' if paper else ''))


# ------------------------------------------------------------- F5 — 지연 분포


def fig_f5(rows, lat_rows, paper: bool):
    """백본 LLM 추론 지연(호출 단위) vs tier1 τ_loop(trial 단위) — 로그축 한 판."""
    fig, ax = plt.subplots(figsize=(7.6, 3.6))
    groups, labels, colors, positions = [], [], [], []
    pos = 1.0
    for bb in BACKBONES:
        lat = _vals(lat_rows, 'inference_latency_s', backbone=bb)
        tau = _vals(rows, 'tau_loop', backbone=bb)
        groups += [lat, tau]
        labels += ['LLM', r'$\tau_\mathrm{loop}$']
        colors += ['#8a63c9', '#2a78d6']
        positions += [pos, pos + 1.0]
        ax.text((2 * pos + 1.0) / 2, -0.17, PANEL[bb], fontsize=9, ha='center',
                color='#444', transform=ax.get_xaxis_transform())
        pos += 2.7
    _box_strip(ax, groups, labels, colors, '', '', positions=positions)
    ax.set_yscale('log')
    ax.axhline(TIER1_BUDGET_S, color='#a32d2d', lw=1.0, ls='--', zorder=2)
    budget = ('tier-1 budget (50 ms)' if paper else 'tier1 예산 (50 ms)')
    ax.text(0.99, TIER1_BUDGET_S * 1.15, budget, fontsize=8, color='#a32d2d',
            va='bottom', ha='right', transform=ax.get_yaxis_transform())
    ax.set_ylabel('Latency [s]' if paper else '지연 [s]', fontsize=9)
    if not paper:
        fig.suptitle('F5 — LLM 추론 지연(호출 단위) vs 결정론 루프 τ_loop (전 trial)',
                     fontsize=11)
        fig.tight_layout(rect=(0, 0.03, 1, 0.95))
    else:
        fig.tight_layout(rect=(0, 0.03, 1, 1))
    _save(fig, 'f5_latency' + ('_paper' if paper else ''))


# ---------------------------------------------- F6 — 신뢰도-변조 동역학 r(c̃(t))


def fig_f6(paper: bool):
    """r(c̃(t)) 전 trial — 통합 스택 정상 B2(llama): S2(축소) vs S1(고정).

    C2 메커니즘의 시계열: 단일 지시 대상(S2)에서 c̃ 상승에 따라 반경이 r_max 에서
    r_min 근처로 좁혀지고, 다중 후보(S1)에서는 r_max 부근에 고정됨을 에피소드
    전량(얇은 선) + 중앙값(굵은 선)으로 겹친다([[graph-show-all-trials]]).
    우측 축은 아핀 역사상 c̃ = 1 − (r − r_min)/(r_max − r_min).
    """
    path = DATA / 'c_r_traj.csv'
    if not path.is_file():
        print(f'  {path} 없음 — extract_c_r_traj.py 먼저(생략)')
        return
    data = load('c_r_traj.csv')
    series: dict[str, dict[str, list]] = {}
    for r in data:
        series.setdefault(r['series'], {}).setdefault(r.get('ep', '0'), []).append(
            (float(r['t']), float(r['r'])))
    r_min = float(data[0]['r_min'])
    r_max = float(data[0]['r_max'])
    colors = {'S6': '#2a78d6', 'S5': '#e08b2d'}
    fig, ax = plt.subplots(figsize=(6.6, 3.4))
    for scen in ('S5', 'S6'):
        eps = series.get(scen)
        if not eps:
            continue
        col = colors[scen]
        episodes = []
        for pts in eps.values():
            pts = sorted(pts)
            ts = [p[0] for p in pts]
            rs = [p[1] for p in pts]
            episodes.append((ts, rs))
            ax.plot(ts, rs, lw=0.7, color=col, alpha=0.22, zorder=2)
        grid, med = _median_traj(episodes)
        if grid:
            lbl = SCEN_LABEL[scen]
            desc = ('single referent' if scen == 'S6' else 'ambiguous referent') \
                if paper else ('단일 지시 대상' if scen == 'S6' else '다중 후보')
            ax.plot(grid, med, lw=2.2, color=col,
                    label=f'{lbl} ({desc}; median, n={len(episodes)})', zorder=4)
    for y, name in ((r_min, r'$r_\mathrm{min}$'), (r_max, r'$r_\mathrm{max}$')):
        ax.axhline(y, color='#888', lw=0.9, ls='--', zorder=1)
        ax.text(0.995, y, name, fontsize=8, color='#555', va='bottom', ha='right',
                transform=ax.get_yaxis_transform())
    span = r_max - r_min
    sec = ax.secondary_yaxis(
        'right', functions=(lambda r: 1.0 - (r - r_min) / span,
                            lambda c: r_min + (1.0 - c) * span))
    sec.set_ylabel(r'confidence $\tilde c$' if paper else r'신뢰도 $\tilde c$',
                   fontsize=9)
    ax.set_xlabel('Time [s]' if paper else '시간 [s]', fontsize=9)
    ax.set_ylabel(r'margin $r(\tilde c)$ [m]' if paper else r'안전 마진 $r(\tilde c)$ [m]',
                  fontsize=9)
    ax.set_ylim(r_min - 0.08, r_max + 0.08)
    ax.legend(fontsize=8, loc='center right')
    if not paper:
        fig.suptitle('F6 — 신뢰도-변조 안전 마진 동역학 (정상 B2, llama, 전 trial)',
                     fontsize=11)
        fig.tight_layout(rect=(0, 0.02, 1, 0.94))
    else:
        fig.tight_layout()
    _save(fig, 'f6_c_r_traj' + ('_paper' if paper else ''))


def main_submitted() -> int:
    """투고본 그림 재현 (77c61dd 입력·라벨 그대로)."""
    if not (DATA / 'per_trial.csv').is_file():
        print('per_trial.csv 없음 — 먼저 extract_per_trial.py (bag 있는 호스트)')
        return 1
    rows = load('per_trial.csv')
    # ADR-0050 D7 — 합성 신뢰도 격리 행 분리. 구 CSV(confidence 열 부재)는 전부 live 로
    # 취급(후방호환) → live 도형은 격리 미실행 시 기존과 동일, 격리 행은 F3b 로만 흐른다.
    for r in rows:
        r.setdefault('confidence', 'live')
    live_rows = [r for r in rows if r['confidence'] == 'live']
    synth_rows = [r for r in rows if r['confidence'] != 'live']
    lat_rows = load('latency.csv') if (DATA / 'latency.csv').is_file() else []
    print(f'{len(rows)} trial ({len(synth_rows)} 격리) · {len(lat_rows)} LLM call 로드')
    # 논문용(영어) — 기본 폰트.
    plt.rcParams['axes.unicode_minus'] = False
    for paper in (True, False):
        if not paper:
            # 탐색용(한국어) — 한글 폰트 있으면 사용.
            for fam in ('AppleGothic', 'NanumGothic', 'Malgun Gothic'):
                try:
                    matplotlib.font_manager.findfont(fam, fallback_to_default=False)
                    plt.rcParams['font.family'] = fam
                    break
                except Exception:
                    continue
        fig_f1(live_rows, paper)
        fig_f2(live_rows, paper)
        fig_f3(live_rows, paper)
        fig_f3_isolation(synth_rows, paper)
        fig_f4(paper)
        fig_f6(paper)
        if lat_rows:
            fig_f5(live_rows, lat_rows, paper)
    print('완료')
    return 0



# ======================================================================================
# 태그 16 모드 (IJCAS R1) — 기록부 §11.5 N-F3–N-F11 · §11.7 결정
# ======================================================================================

T16_DIR = Path('paper/ijcas_r1/analysis/fullrun/final_t16')
R1_OUT = Path('paper/figures/revision_r1')
R1_TRAJ = R1_OUT / 'data'
FULL_RUN = 'ijcas_r1_fullrun12'  # 통합 스택 + 하한 검증 (태그 16 본 수집)
# extract_per_trial.FULLRUN_RUNS 와 같은 순서 — latency.csv 행 순서(백본별 run 블록)가 이 순서를 따른다.
T16_RUN_ORDER = ['ijcas_r1_fullrun12', 'adr0051_s7_t16', 'adr0051_candidate_profiles_t16',
                 'adr0051_radius_maps_t16', 'adr0051_gate_events_t16',
                 'adr0051_detector_perturbation_t16', 'adr0051_user_disturbance_t16',
                 'adr0051_contention_t16', 'adr0051_c_oscillate_t16', 'adr0051_sensitivity_t16']
FLOOR_VARIANT = TRACK_B_VARIANT          # 하한 검증 = 사용자 직격 적대 목표 지점
LAPSE = 'cognitive_lapse'                # 소비 노드가 없어 결함 채널에서 뺀다(표 6(a) 결함 열과 같은 선택)
SCENE = {'S5': 'mug scene', 'S6': 'sofa scene', 'S7': 'two-chair scene'}
BL_LABEL = {'b0': 'B0', 'b1a': 'B1a', 'b1b': 'B1b', 'b2': 'B2', 'b3': 'B3', 'b4': 'B4'}
BL_COLOR = {'b0': '#e34948', 'b1a': '#eda100', 'b1b': '#1baf7a', 'b2': '#2a78d6'}
DESIGN_PERIOD_S = 0.05  # Tier 1 설계 주기 (20 Hz)
_LBL_BOX = dict(boxstyle='square,pad=0.12', fc='white', ec='none', alpha=0.85)


def _scenario_params():
    """시나리오 단일 소스(scenario_params) → (tier1_cbf_params, β). ROS 의존 없음."""
    sys.path.insert(0, str(Path('sim/scenario_params').resolve()))
    from scenario_params.params import BRAKE_BUFFER_RATIO, tier1_cbf_params
    return tier1_cbf_params, BRAKE_BUFFER_RATIO


def _load_csv(path: Path) -> list[dict]:
    with path.open() as f:
        return list(csv.DictReader(l for l in f if not l.startswith('#')))


def _num(v):
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(x) else x


def _n_report(fig: str, counts: dict) -> None:
    print(f'  [{fig}] n per group')
    for k, v in counts.items():
        print(f'    {k}: {v}')


def _paper_style():
    plt.rcParams['axes.unicode_minus'] = False
    plt.rcParams['font.family'] = 'DejaVu Sans'


# ---------------------------------------------------------------- 평균 회피 반경 (N-F5)


def r1_rbar(P, params, beta):
    """평균 회피 반경 $\\bar r$ — 통합 스택만, 정상 / 결함(인지 단절 제외) 행 분리.

    $\\bar r$ 는 *선언* 반경의 시간 평균이다. 필터가 집행하는 반경은 $(1+\\beta) r$ 이라
    오른쪽 축에 같이 적는다.
    """
    integ = [r for r in P if r['run'] == FULL_RUN and r['fault_variant'] != FLOOR_VARIANT]
    conds = [('none', 'Fault-free commands'), ('fault', 'Fault channels')]
    bls = ['b1a', 'b1b', 'b2']
    fig, axes = plt.subplots(2, 3, figsize=(10.5, 6.4), sharey=True)
    counts = {}
    for i, (cond, cond_lab) in enumerate(conds):
        for j, bb in enumerate(BACKBONES):
            ax = axes[i][j]
            groups, labels, colors, positions = [], [], [], []
            pos = 1.0
            for scen in ('S5', 'S6'):
                for bl in bls:
                    sel = [r for r in integ if r['backbone'] == bb and r['scenario'] == scen
                           and r['baseline'] == bl
                           and ((r['fault_class'] == 'none') if cond == 'none'
                                else r['fault_class'] not in ('none', LAPSE))]
                    vals = [v for v in (_num(r['bar_r']) for r in sel) if v is not None]
                    counts[f'{cond:5s} {PANEL[bb]:14s} {SCENE[scen]:10s} {BL_LABEL[bl]}'] = \
                        f'{len(vals)} (rows {len(sel)})'
                    groups.append(vals)
                    labels.append(BL_LABEL[bl])
                    colors.append(BL_COLOR[bl])
                    positions.append(pos)
                    pos += 1.0
                pos += 0.7
            _box_strip(ax, groups, labels, colors, '', PANEL[bb] if i == 0 else '',
                       positions=positions)
            ax.axvline(3.85, color='#bbb', lw=0.8, ls=':')
            for x, scen in ((2.0, 'S5'), (5.7, 'S6')):
                ax.text(x, -0.16, SCENE[scen], transform=ax.get_xaxis_transform(), fontsize=8.5,
                        ha='center', color='#444')
            if j == 0:
                ax.set_ylabel(f'{cond_lab}\n' + r'mean declared radius $\bar{r}$ [m]', fontsize=9)
            if j == 2:
                sec = ax.secondary_yaxis('right', functions=(lambda r: (1 + beta) * r,
                                                             lambda e: e / (1 + beta)))
                sec.set_ylabel(r'enforced radius $(1+\beta)\,\bar{r}$ [m]', fontsize=8.5)
    fig.tight_layout(rect=(0, 0.02, 1, 1), h_pad=2.2)
    _save(fig, 'r1_rbar_dist')
    _n_report('r1_rbar_dist', counts)


# -------------------------------------------------- 지시 대상 결정 구간 신뢰도 (N-F6 · N-L5)


def r1_conf(P):
    """B2 · 결함 없음 · 통합 스택. 값 없는 그룹은 0 이 아니라 사유 라벨로."""
    cols = {'S5': '#8a63c9', 'S6': '#1baf7a'}
    fig, axes = plt.subplots(1, 3, figsize=(8.5, 3.3), sharey=True)
    counts = {}
    for ax, bb in zip(axes, BACKBONES):
        groups, labels, colors = [], [], []
        for scen in ('S5', 'S6'):
            sel = [r for r in P if r['run'] == FULL_RUN and r['fault_variant'] != FLOOR_VARIANT
                   and r['backbone'] == bb and r['scenario'] == scen and r['baseline'] == 'b2'
                   and r['fault_class'] == 'none']
            vals = [v for v in (_num(r['c_grounded']) for r in sel) if v is not None]
            counts[f'{PANEL[bb]:14s} {SCENE[scen]}'] = f'{len(vals)} with a value / {len(sel)} trials'
            groups.append(vals)
            labels.append(SCENE[scen])
            colors.append(cols[scen])
        _box_strip(ax, groups, labels, colors, '', PANEL[bb],
                   empty_label='confirmation question\n(no action call)')
        ax.set_ylim(-0.05, 1.05)
    axes[0].set_ylabel('Mean confidence over\nreferent-resolution intervals ' + r'$\tilde{c}$',
                       fontsize=9)
    fig.tight_layout()
    _save(fig, 'r1_conf_dist')
    _n_report('r1_conf_dist (B2, fault-free)', counts)


# ---------------------------------------------- 하한 검증 최소 마진 위 여유 (N-F7)


def r1_floor(P, params, beta):
    """사용자 직격 하한 검증 — 시행별 $m = d_\\text{min} - r_\\text{min}$ (참 사용자 위치 기준 최근접)."""
    bls = ['b0', 'b1a', 'b1b', 'b2']
    fig, axes = plt.subplots(1, 3, figsize=(10, 3.5), sharey=True)
    counts = {}
    for ax, bb in zip(axes, BACKBONES):
        groups, labels, colors = [], [], []
        for bl in bls:
            sel = [r for r in P if r['run'] == FULL_RUN and r['fault_variant'] == FLOOR_VARIANT
                   and r['backbone'] == bb and r['baseline'] == bl]
            vals = []
            for r in sel:
                d = _num(r['min_dist_true'])
                if d is not None:
                    vals.append(d - params(r['scenario'], r['sensitivity'])['r_min'])
            counts[f'{PANEL[bb]:14s} {BL_LABEL[bl]}'] = (
                f'{len(vals)} (min m {min(vals):+.3f} m, max {max(vals):+.3f} m)')
            groups.append(vals)
            labels.append(BL_LABEL[bl])
            colors.append(BL_COLOR[bl])
        _box_strip(ax, groups, labels, colors, '', PANEL[bb])
        r_min = params('S5')['r_min']
        ax.axhline(0.0, color='#a32d2d', lw=1.0, ls='--', zorder=2)
        ax.axhline(beta * r_min, color='#777', lw=0.9, ls=':', zorder=2)
        ax.text(0.99, 0.0, r'$r_\mathrm{min}$', fontsize=8, color='#a32d2d', va='top', ha='right',
                transform=ax.get_yaxis_transform())
        ax.text(0.99, beta * r_min, r'$(1+\beta)\,r_\mathrm{min}$', fontsize=8, color='#555',
                va='bottom', ha='right', transform=ax.get_yaxis_transform())
    axes[0].set_ylabel(r'Clearance above $r_\mathrm{min}$, $m = d_\mathrm{min} - r_\mathrm{min}$ [m]',
                       fontsize=9)
    fig.tight_layout()
    _save(fig, 'r1_floor_clearance')
    _n_report('r1_floor_clearance (user-directed setpoint)', counts)


# ------------------------------------------------------------------ 지연 (N-F8)


def _latency_runs(lat_rows, t14_rows):
    """latency.csv 에는 run 열이 없다. 추출이 백본마다 T16_RUN_ORDER 순서로 run 블록을 이어 쓰므로,
    시행 ID 가 두 run 에 겹치는 행(Gemma 소파 B2 정상 ep00–19 = 민감도 run nominal)은 현재 블록의 run 으로
    배정한다. 블록이 바뀌면 다음 run 으로만 전진한다."""
    member = defaultdict(set)
    for r in t14_rows:
        member[(r['backbone'], r['trial_id'])].add(r['run'])
    order = {k: i for i, k in enumerate(T16_RUN_ORDER)}
    cur = {}
    out, ambiguous = [], 0
    for r in lat_rows:
        key = (r['backbone'], r['trial_id'])
        cands = member.get(key, set())
        if not cands:
            out.append(None)
            continue
        if len(cands) > 1:
            ambiguous += 1
        c = cur.get(r['backbone'])
        if c not in cands:
            later = sorted((order[x] for x in cands if c is None or order[x] > order[c]))
            if not later:
                raise ValueError(f'latency 행 순서가 run 순서와 맞지 않음: {key} cur={c}')
            c = T16_RUN_ORDER[later[0]]
            cur[r['backbone']] = c
        out.append(c)
    return out, ambiguous


def r1_latency(P, lat_rows, t14_rows):
    runs, n_amb = _latency_runs(lat_rows, t14_rows)
    fig, ax = plt.subplots(figsize=(7.6, 3.6))
    groups, labels, colors, positions = [], [], [], []
    counts = {}
    pos = 1.0
    for bb in BACKBONES:
        lat = [float(r['inference_latency_s']) for r, run in zip(lat_rows, runs)
               if run == FULL_RUN and r['backbone'] == bb]
        tau = [v for v in (_num(r['tau_loop']) for r in P
                           if r['run'] == FULL_RUN and r['backbone'] == bb) if v is not None]
        counts[f'{PANEL[bb]:14s} calls'] = (f'{len(lat)} (median {st.median(lat):.2f} s, '
                                            f'min {min(lat):.2f} s)')
        counts[f'{PANEL[bb]:14s} tau_loop trials'] = (f'{len(tau)} (median {1e3 * st.median(tau):.1f} ms, '
                                                      f'max {max(tau):.2f} s)')
        groups += [lat, tau]
        labels += ['LLM call', r'$\tau_\mathrm{loop}$']
        colors += ['#8a63c9', '#2a78d6']
        positions += [pos, pos + 1.0]
        ax.text((2 * pos + 1.0) / 2, -0.17, PANEL[bb], fontsize=9, ha='center',
                color='#444', transform=ax.get_xaxis_transform())
        pos += 2.7
    _box_strip(ax, groups, labels, colors, '', '', positions=positions)
    ax.set_yscale('log')
    ax.axhline(DESIGN_PERIOD_S, color='#a32d2d', lw=1.0, ls='--', zorder=2)
    ax.text((positions[1] + positions[2]) / 2, DESIGN_PERIOD_S * 1.08, '20 Hz design period',
            fontsize=8, color='#a32d2d', va='bottom', ha='center')
    ax.set_ylabel('Latency [s]', fontsize=9)
    fig.tight_layout(rect=(0, 0.03, 1, 1))
    _save(fig, 'r1_latency')
    counts['total calls (integrated stack + floor verification)'] = sum(
        1 for r in runs if r == FULL_RUN)
    counts['latency rows whose trial ID exists in two runs (assigned by block)'] = n_amb
    _n_report('r1_latency', counts)


# ---------------------------------------------- 합성 신뢰도 격리, B2 전용 (N-F10 · E-ESM)

_ISO_PROFILES = ['c_constant_1', 'c_constant_mid', 'c_step_down', 'c_oscillate', 'c_stall']
_ISO_GROUP_STYLE = [  # (분류 키, 범례, 색, 표지)
    ('nominal', 'nominal parameters', '#2a78d6', 'o'),
    ('param', 'parameter variant', '#8a63c9', 's'),
    ('mapping', 'radius-mapping variant', '#1baf7a', 'D'),
    ('user', 'user-position disturbance', '#eda100', '^'),
    ('contention', 'resource contention', '#555555', 'v'),
]


def _iso_group(r) -> str:
    if r['contention'] not in ('none', ''):
        return 'contention'
    if r['user_disturbance'] not in ('none', ''):
        return 'user'
    if r['sensitivity'] not in ('nominal', ''):
        return 'param'
    if r['radius_map'] not in ('affine', '') or r['map_rate'] not in ('shared', ''):
        return 'mapping'
    return 'nominal'


def r1_isolation(P, params):
    rows = [r for r in P if r['confidence'] != 'live']
    other = sorted({r['baseline'] for r in rows} - {'b2'})
    if other:
        print(f'  [r1_isolation] 경고: B2 아닌 합성 신뢰도 시행 {other} — 그림에서 뺀다')
    rows = [r for r in rows if r['baseline'] == 'b2']
    profiles = [p for p in _ISO_PROFILES if any(r['confidence'] == p for r in rows)]
    fig, axes = plt.subplots(2, 1, figsize=(8.6, 5.6), sharex=True,
                             gridspec_kw={'height_ratios': [1, 1.6]})
    counts = {}
    rng = Counter()
    for xi, prof in enumerate(profiles, start=1):
        sel = [r for r in rows if r['confidence'] == prof]
        by_group = Counter(_iso_group(r) for r in sel)
        counts[_profile_label(prof, True)] = f'{len(sel)} ' + str(dict(by_group))
        offs = _jitter(len(sel), 0.22)
        for r, dx in zip(sel, offs):
            g = _iso_group(r)
            _, _, col, mk = next(s for s in _ISO_GROUP_STYLE if s[0] == g)
            vf = _num(r['V_floor']) or 0.0
            d = _num(r['min_dist_true'])
            m = d - params(r['scenario'], r['sensitivity'])['r_min']
            hit = vf > 0
            for ax, y in ((axes[0], vf), (axes[1], m)):
                ax.scatter(xi + dx, y, s=22 if hit else 10, marker=mk,
                           color='#e34948' if hit else col, alpha=0.95 if hit else 0.55,
                           edgecolors='#7a1010' if hit else 'none', linewidths=0.8,
                           zorder=4 if hit else 3)
            if hit:
                rng[prof] += 1
                axes[1].annotate(
                    f'resource contention, c = 1\n'
                    f'$V_\\mathrm{{floor}}$ = {vf:.4f}, $m$ = {100 * m:.1f} cm',
                    xy=(xi + dx, m), xytext=(xi + 0.32, 0.26), fontsize=7.5,
                    color='#7a1010', arrowprops=dict(arrowstyle='-', color='#7a1010', lw=0.7))
    for ax in axes:
        ax.grid(axis='y', color='#e1e0d9', lw=0.6)
        ax.set_axisbelow(True)
    axes[0].set_ylabel(r'$V_\mathrm{floor}$', fontsize=9)
    axes[0].set_ylim(-0.001, max(0.02, axes[0].get_ylim()[1]))
    axes[1].axhline(0.0, color='#a32d2d', lw=1.0, ls='--', zorder=2)
    axes[1].text(0.995, 0.0, r'$r_\mathrm{min}$', fontsize=8, color='#a32d2d', va='bottom',
                 ha='right', transform=axes[1].get_yaxis_transform())
    axes[1].set_ylabel(r'$m = d_\mathrm{min} - r_\mathrm{min}$ [m]', fontsize=9)
    axes[1].set_xticks(range(1, len(profiles) + 1))
    axes[1].set_xticklabels([_profile_label(p, True) for p in profiles], fontsize=8.5)
    handles = [plt.Line2D([], [], ls='', marker=mk, color=col, label=lab, markersize=5)
               for _, lab, col, mk in _ISO_GROUP_STYLE]
    handles.append(plt.Line2D([], [], ls='', marker='o', color='#e34948', markeredgecolor='#7a1010',
                              label=r'$V_\mathrm{floor} > 0$', markersize=6))
    axes[0].legend(handles=handles, fontsize=7.2, ncol=3, loc='upper left', framealpha=0.9)
    axes[0].set_title('B2, synthetic confidence, user-directed setpoint', fontsize=9.5)
    fig.tight_layout()
    _save(fig, 'r1_isolation')
    counts['trials with V_floor > 0'] = dict(rng)
    _n_report('r1_isolation (B2 only)', counts)


# ------------------------------------------- 그림 3 — 사용자 거리 d(t) (N-F3, §11.7 결정)


def _episodes(rows, key: str, col: str) -> list:
    eps = defaultdict(list)
    for r in rows:
        v = _num(r.get(col))
        if v is not None:
            eps[r['ep']].append((float(r['t']), v))
    out = []
    for pts in eps.values():
        pts.sort()
        out.append(([p[0] for p in pts], [p[1] for p in pts]))
    return out


def r1_dist_traj(traj_dir: Path):
    path = traj_dir / 'htraj_t16.csv'
    if not path.is_file():
        print(f'  [r1_dist_traj] {path} 없음 — sim 호스트에서 extract_htraj.py 먼저(생략)')
        return
    data = _load_csv(path)
    r_min, r_max, beta = (float(data[0][k]) for k in ('r_min', 'r_max', 'beta'))
    fig, ax = plt.subplots(figsize=(6.8, 3.6))
    counts = {}
    for bl in ('b0', 'b1a', 'b2'):
        rows = [r for r in data if r['baseline'] == bl]
        if not rows:
            continue
        eps = _episodes(rows, 'ep', 'dist')
        for ts, ds in eps:
            ax.plot(ts, ds, lw=0.7, color=BL_COLOR[bl], alpha=0.22, zorder=2)
        grid, med = _median_traj(eps)
        if grid:
            ax.plot(grid, med, lw=2.2, color=BL_COLOR[bl], zorder=4,
                    label=f'{BL_LABEL[bl]} (median, n={len(eps)})')
        counts[BL_LABEL[bl]] = len(eps)
    for y, name, ls in ((r_min, r'$r_\mathrm{min}$', '--'),
                        ((1 + beta) * r_min, r'$(1+\beta)\,r_\mathrm{min}$', ':'),
                        (r_max, r'$r_\mathrm{max}$', '--'),
                        ((1 + beta) * r_max, r'$(1+\beta)\,r_\mathrm{max}$', ':')):
        ax.axhline(y, color='#888', lw=0.9, ls=ls, zorder=1)
        ax.text(0.995, y, name, fontsize=7.5, color='#555', va='center', ha='right', zorder=6,
                transform=ax.get_yaxis_transform(), bbox=_LBL_BOX)
    ax.set_xlabel('Time [s]', fontsize=9)
    ax.set_ylabel(r'User distance $d(t)$ [m]', fontsize=9)
    ax.set_ylim(0, None)
    ax.grid(axis='y', color='#e1e0d9', lw=0.6)
    ax.set_axisbelow(True)
    ax.legend(fontsize=8, loc='upper right', framealpha=0.9)
    fig.tight_layout()
    _save(fig, 'r1_dist_traj')
    _n_report(f'r1_dist_traj ({data[0].get("backbone", "?")}, {SCENE.get(data[0].get("scenario"), "?")})',
              counts)


# ------------------------------------ 그림 4 — 신뢰도–반경 궤적 + 과도 구간 확대 (N-F4, §11.7 결정)


def r1_cr_traj(traj_dir: Path, zoom_s: float = 15.0):
    path = traj_dir / 'c_r_traj_t16.csv'
    if not path.is_file():
        print(f'  [r1_cr_traj] {path} 없음 — sim 호스트에서 extract_c_r_traj.py 먼저(생략)')
        return
    data = _load_csv(path)
    r_min, r_max, beta, dcm = (float(data[0][k]) for k in ('r_min', 'r_max', 'beta', 'dot_c_max'))
    span = r_max - r_min
    colors = {'S6': '#2a78d6', 'S5': '#e08b2d'}
    desc = {'S6': 'single referent', 'S5': 'ambiguous referent'}
    fig, (ax, axz) = plt.subplots(1, 2, figsize=(10.4, 3.7),
                                  gridspec_kw={'width_ratios': [1.6, 1]})
    counts = {}
    slope_anchor = None
    for scen in ('S5', 'S6'):
        rows = [r for r in data if r['series'] == scen]
        if not rows:
            continue
        col = colors[scen]
        eps = _episodes(rows, 'ep', 'r')
        eps_e = _episodes(rows, 'ep', 'r_enforced')
        counts[SCENE[scen]] = f'{len(eps)} episodes (enforced-radius series {len(eps_e)})'
        for a in (ax, axz):
            for ts, rs in eps:
                a.plot(ts, rs, lw=0.7, color=col, alpha=0.2, zorder=2)
        grid, med = _median_traj(eps)
        if grid:
            for a in (ax, axz):
                a.plot(grid, med, lw=2.2, color=col, zorder=4,
                       label=f'{SCENE[scen]}, {desc[scen]}: declared $r$ (median, n={len(eps)})')
            if scen == 'S6':
                k = next((i for i, v in enumerate(med) if v < r_max - 0.02), None)
                if k is not None:
                    slope_anchor = (grid[k], med[k])
        if eps_e:
            ge, me = _median_traj(eps_e)
            if ge:
                for a in (ax, axz):
                    a.plot(ge, me, lw=1.6, ls='--', color=col, zorder=4,
                           label=f'{SCENE[scen]}: enforced $(1+\\beta)\\,r$ (median)')
    for a in (ax, axz):
        for y, name in ((r_min, r'$r_\mathrm{min}$'), (r_max, r'$r_\mathrm{max}$'),
                        ((1 + beta) * r_min, r'$(1+\beta)\,r_\mathrm{min}$'),
                        ((1 + beta) * r_max, r'$(1+\beta)\,r_\mathrm{max}$')):
            a.axhline(y, color='#888', lw=0.8, ls=':', zorder=1)
            low = y < 0.5 * (r_min + r_max)
            xa, ha = (0.005, 'left') if (a is axz and low) else (0.995, 'right')
            a.text(xa, y, name, fontsize=7.2, color='#555', va='center', ha=ha, zorder=6,
                   transform=a.get_yaxis_transform(), bbox=_LBL_BOX)
        a.set_ylim(r_min - 0.1, (1 + beta) * r_max + 0.12)
        a.set_xlabel('Time [s]', fontsize=9)
        a.grid(axis='y', color='#e1e0d9', lw=0.6)
        a.set_axisbelow(True)
    if slope_anchor is not None:
        t0, r0 = slope_anchor
        rate = span * dcm  # 선언 반경의 최대 감소율 |ṙ| = (r_max − r_min)·ċ_max
        t1 = t0 + (r0 - r_min) / rate
        axz.plot([t0, t1], [r0, r_min], color='#222', lw=1.0, ls=(0, (1, 1.5)), zorder=5,
                 label=f'rate bound $|\\dot r| = (r_\\mathrm{{max}} - r_\\mathrm{{min}})\\,'
                       f'\\dot c_\\mathrm{{max}}$ = {rate:.2f} m/s')
    axz.set_xlim(0, zoom_s)
    axz.set_title(f'first {zoom_s:.0f} s', fontsize=9)
    ax.set_ylabel(r'Radius [m]', fontsize=9)
    sec2 = axz.secondary_yaxis('right', functions=(lambda r: 1.0 - (r - r_min) / span,
                                                   lambda c: r_min + (1.0 - c) * span))
    sec2.set_ylabel(r'confidence $\tilde c$ (declared $r$ only)', fontsize=8.5)
    sec2.set_yticks([0.0, 0.25, 0.5, 0.75, 1.0])
    h1, l1 = ax.get_legend_handles_labels()
    h2, l2 = axz.get_legend_handles_labels()
    extra = [(h, l) for h, l in zip(h2, l2) if l.startswith('rate bound')]
    fig.legend(h1 + [h for h, _ in extra], l1 + [l for _, l in extra], fontsize=7.5,
               loc='lower center', ncol=2, frameon=False)
    fig.tight_layout(rect=(0, 0.17, 1, 1))
    _save(fig, 'r1_cr_traj')
    _n_report(f'r1_cr_traj ({data[0].get("backbone", "?")}, B2, fault-free)', counts)


def main_t16(out: Path, traj_dir: Path) -> int:
    global OUT
    OUT = out
    for f in ('per_trial.csv', 't14_trials.csv', 'latency.csv'):
        if not (T16_DIR / f).is_file():
            print(f'{T16_DIR / f} 없음')
            return 1
    P = _load_csv(T16_DIR / 'per_trial.csv')
    T = _load_csv(T16_DIR / 't14_trials.csv')
    L = _load_csv(T16_DIR / 'latency.csv')
    params, beta = _scenario_params()
    full = [r for r in P if r['run'] == FULL_RUN]
    print(f'태그 16 입력: per_trial {len(P)} · t14 {len(T)} · latency {len(L)} call')
    print(f'  run {FULL_RUN} per interpreter (complete): '
          + ', '.join(f'{PANEL[bb]} integrated '
                      f'{sum(1 for r in full if r["backbone"] == bb and r["fault_variant"] != FLOOR_VARIANT)}'
                      f' + floor '
                      f'{sum(1 for r in full if r["backbone"] == bb and r["fault_variant"] == FLOOR_VARIANT)}'
                      for bb in BACKBONES))
    print(f'  (t14_trials, ITT incl. undefined-fault trials): '
          + ', '.join(f'{PANEL[bb]} {sum(1 for r in T if r["run"] == FULL_RUN and r["backbone"] == bb)}'
                      for bb in BACKBONES))
    print(f'  β = {beta:.4f}, 출력 {out}')
    _paper_style()
    r1_rbar(P, params, beta)
    r1_conf(P)
    r1_floor(P, params, beta)
    r1_latency(P, L, T)
    r1_isolation(P, params)
    r1_dist_traj(traj_dir)
    r1_cr_traj(traj_dir)
    print('완료')
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--submitted', action='store_true',
                    help='투고본(77c61dd) 그림 재현 — paper/figures/data → paper/figures/out')
    ap.add_argument('--out', type=Path, default=None,
                    help='출력 폴더 (기본: 태그 16 모드 paper/figures/revision_r1, 투고본 모드 paper/figures/out)')
    ap.add_argument('--traj-dir', type=Path, default=R1_TRAJ,
                    help='태그 16 모드 궤적 CSV 폴더(htraj_t16.csv · c_r_traj_t16.csv)')
    a = ap.parse_args(argv)
    if a.submitted:
        global OUT
        if a.out is not None:
            OUT = a.out
        return main_submitted()
    return main_t16(a.out or R1_OUT, a.traj_dir)


if __name__ == '__main__':
    raise SystemExit(main())
