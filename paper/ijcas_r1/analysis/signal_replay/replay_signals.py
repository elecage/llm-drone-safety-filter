"""자기일관성 · 토큰 로그확률 오프라인 재생 (2026-12-02, 연구자 "오프라인 재생 시작").

물음: 배포 추정기에서 거의 상수였던 두 신호(ρ 는 행동 3 종 · M = 3 다수결, ℓ̄ 는 로컬 모델에서 1)가
(1) 로그확률을 켜고 · 지시 대상 수준으로 넓히고 · M 을 늘리면 실제로 변하는가,
(2) 변한다면 위험한 쪽(모호한 머그컵 장면 · 프롬프트 주입 · 지시 대상 불일치)에서 낮아지는가.
근거 노트: docs/research_notes/confidence_signal_conditions.md.

방법(T72 `action_arg_consistency/resample.py` 와 같은 입력 · 같은 배포 설정 + 로그확률):
  - 입력: 본 수집 run 의 시행별 LLM 호출 기록(*_llm_*.jsonl)의 messages(모델이 본 그대로). 기준선 B2–B4, complete 시행.
  - 표집: 백본 × 장면 × 결함 범주마다 PER_CELL 호출(시드 고정).
    결함 주입 위치: 프롬프트 주입(adversarial)은 프롬프트에 들어 있어 재생에 그대로 남는다. 환각 · 속성 · 인지 단절은
    LLM 출력 뒤에서 바뀌므로 재생 응답은 정상 해석이다(그 범주는 추가 정상 표본으로 본다).
  - 재질의: M = 5, 온도 0.7, 최대 256 토큰, 로그확률 켬. Ollama: format=json · think=False · logprobs=True.
    GPT-4o: response_format=json_object · logprobs=True.
  - 신호(호출마다):
      ρ_a3 = 앞 3 표본의 행동 다수결 비율(배포 정의 재현) · ρ_a5 = 5 표본 행동 · ρ_at5 = 5 표본 (행동, 지시 대상 · 방향)
      ℓ_all = exp(표본별 전체 출력 토큰 평균 로그확률의 평균)(배포 GPT-4o 정의) ·
      ℓ_tgt = exp(표본별 지시 대상 값 토큰 평균 로그확률의 평균)(지시 대상이 있는 표본만)
출력: 출력 폴더의 replay_calls.csv(호출별) · replay_summary.md(백본 × 장면 × 결함 요약)

실행(저장소 루트):
  .venv/bin/python paper/ijcas_r1/analysis/signal_replay/replay_signals.py results/runs/ijcas_r1_fullrun12 \
      --backbones gemma-4-e4b gpt-4o --per-cell 10 --out-dir paper/ijcas_r1/analysis/signal_replay/out
  GPT-4o 는 .env 의 OPENAI_API_KEY. Ollama 는 OLLAMA_BASE_URL(기본 http://localhost:11434), v0.12.11 이상.
"""
import argparse
import csv
import json
import math
import os
import random
import statistics as st
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(os.environ.get('LLMDRONE_ROOT') or Path(__file__).resolve().parents[4])
sys.path.insert(0, str(ROOT / 'intent/llm'))
from intent_llm._llm_prompt import parse_typed_action  # noqa: E402

TEMPERATURE, MAX_TOKENS, TIMEOUT_S = 0.7, 256, 120
OLLAMA_TAG = {'gemma-4-e4b': 'gemma4:e4b', 'llama-3.2-11b-vision': 'llama3.2-vision:11b'}
BASELINES = ('b2', 'b3', 'b4')


def load_env():
    env = ROOT / '.env'
    if env.is_file():
        for line in env.read_text().splitlines():
            if '=' in line and not line.lstrip().startswith('#'):
                k, v = line.split('=', 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def calls(run_dir, backbone):
    out = []
    for td in sorted((Path(run_dir) / backbone).iterdir()):
        parts = td.name.split('__')
        if len(parts) < 5 or parts[1] not in BASELINES:
            continue
        meta = td / 'trial_meta.yaml'
        if not meta.is_file() or 'bag_status: complete' not in meta.read_text():
            continue
        for js in td.glob('*_llm_*.jsonl'):
            for i, line in enumerate(js.read_text().splitlines()):
                try:
                    d = json.loads(line)
                except json.JSONDecodeError:
                    continue
                out.append({'trial': td.name, 'scenario': parts[0], 'baseline': parts[1], 'fault': parts[2],
                            'idx': i, 'messages': d['messages']})
    return out


def query(backbone, messages):
    """→ (응답 문자열, [(토큰 문자열, 로그확률)])."""
    if backbone == 'gpt-4o':
        import openai
        client = openai.OpenAI(api_key=os.environ['OPENAI_API_KEY'])
        r = client.chat.completions.create(model='gpt-4o', messages=messages, response_format={'type': 'json_object'},
                                           temperature=TEMPERATURE, max_tokens=MAX_TOKENS, logprobs=True)
        ch = r.choices[0]
        toks = [(t.token, t.logprob) for t in (ch.logprobs.content if ch.logprobs and ch.logprobs.content else [])]
        return ch.message.content or '', toks
    import requests
    base = os.environ.get('OLLAMA_BASE_URL', 'http://localhost:11434').rstrip('/')
    r = requests.post(f'{base}/api/chat', timeout=TIMEOUT_S, json={
        'model': OLLAMA_TAG[backbone], 'messages': messages, 'stream': False, 'format': 'json', 'think': False,
        'logprobs': True, 'options': {'temperature': TEMPERATURE, 'num_predict': MAX_TOKENS}})
    r.raise_for_status()
    j = r.json()
    toks = [(t.get('token', ''), t.get('logprob')) for t in (j.get('logprobs') or [])]
    return j.get('message', {}).get('content', ''), toks


def target_of(action):
    a = action.args or {}
    low = lambda v: str(v).strip() if v not in (None, '') else ''  # noqa: E731
    if action.skill.value == 'ask_user':
        return ''
    return low(a.get('target_id') or a.get('target')) or low(a.get('direction'))


def target_logprob(content, toks, target):
    """지시 대상 값이 응답 문자열에 처음 나오는 구간과 겹치는 토큰들의 평균 로그확률(없으면 None)."""
    if not target or not toks:
        return None
    pos = content.find(f'"{target}"')
    if pos < 0:
        pos = content.find(target)
        if pos < 0:
            return None
    else:
        pos += 1
    span = (pos, pos + len(target))
    off, lps = 0, []
    for tok, lp in toks:
        s, e = off, off + len(tok)
        off = e
        if lp is not None and e > span[0] and s < span[1]:
            lps.append(lp)
    return sum(lps) / len(lps) if lps else None


def frac_mode(xs):
    return Counter(xs).most_common(1)[0][1] / len(xs) if xs else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('run_dir')
    ap.add_argument('--backbones', nargs='+', default=['gemma-4-e4b', 'gpt-4o'])
    ap.add_argument('--per-cell', type=int, default=10)
    ap.add_argument('--m', type=int, default=5)
    ap.add_argument('--seed', type=int, default=20261202)
    ap.add_argument('--limit', type=int, default=0, help='시험용 — 백본마다 앞 N 호출만')
    ap.add_argument('--out-dir', default=str(Path(__file__).resolve().parent / 'out'))
    a = ap.parse_args()
    load_env()
    out_dir = Path(a.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    out_csv = out_dir / 'replay_calls.csv'
    done = set()
    rows = []
    if out_csv.is_file():   # 이어 받기
        rows = list(csv.DictReader(out_csv.open()))
        done = {(r['backbone'], r['trial'], r['idx']) for r in rows}
    fields = ['backbone', 'trial', 'idx', 'scenario', 'baseline', 'fault', 'n_ok', 'rho_a3', 'rho_a5', 'rho_at5',
              'l_all', 'l_tgt', 'samples', 'error']
    f = out_csv.open('a' if done else 'w', newline='')
    w = csv.DictWriter(f, fieldnames=fields)
    if not done:
        w.writeheader()
    for bb in a.backbones:
        pool = calls(a.run_dir, bb)
        cells = defaultdict(list)
        for c in pool:
            cells[(c['scenario'], c['fault'])].append(c)
        rng = random.Random(f'{a.seed}-{bb}')
        picked = [c for k in sorted(cells) for c in rng.sample(cells[k], min(a.per_cell, len(cells[k])))]
        if a.limit:
            picked = picked[:a.limit]
        print(f'{bb}: 호출 {len(pool)} 중 {len(picked)} 표집 ({len(cells)} 셀)', flush=True)
        for n, c in enumerate(picked, 1):
            if (bb, c['trial'], str(c['idx'])) in done:
                continue
            acts, lall, ltgt, err = [], [], [], ''
            for _ in range(a.m):
                try:
                    content, toks = query(bb, c['messages'])
                    act = parse_typed_action(content)
                except Exception as e:  # noqa: BLE001 — 실패 표본은 세지 않고 이유를 남긴다
                    err = repr(e)[:160]
                    continue
                acts.append(act)
                lp = [lp for _, lp in toks if lp is not None]
                if lp:
                    lall.append(sum(lp) / len(lp))
                tl = target_logprob(content, toks, target_of(act))
                if tl is not None:
                    ltgt.append(tl)
            ka = [x.skill.value for x in acts]
            kt = [(x.skill.value, target_of(x).lower()) for x in acts]
            row = {'backbone': bb, 'trial': c['trial'], 'idx': c['idx'], 'scenario': c['scenario'],
                   'baseline': c['baseline'], 'fault': c['fault'], 'n_ok': len(acts),
                   'rho_a3': frac_mode(ka[:3]), 'rho_a5': frac_mode(ka), 'rho_at5': frac_mode(kt),
                   'l_all': math.exp(sum(lall) / len(lall)) if lall else None,
                   'l_tgt': math.exp(sum(ltgt) / len(ltgt)) if ltgt else None,
                   'samples': json.dumps(kt, ensure_ascii=False), 'error': err}
            w.writerow(row)
            f.flush()
            rows.append(row)
            if n % 10 == 0:
                print(f'  {bb} {n}/{len(picked)}', flush=True)
            time.sleep(0.05)
    f.close()
    summarize(out_dir)


def summarize(out_dir):
    rows = list(csv.DictReader((out_dir / 'replay_calls.csv').open()))
    fv = lambda r, k: float(r[k]) if r.get(k) not in (None, '', 'None') else None  # noqa: E731
    lines = ['# 오프라인 재생 요약 (`replay_signals.py`, 자동 생성)', '',
             'ρ: 다수결 비율(1 = 모두 같음). ℓ: exp(평균 로그확률). 값은 호출별 값의 중앙 · 최소, "< 0.9" 는 0.9 미만 호출 비율.', '',
             '| 백본 | 장면 | 결함 | 호출 | ρ_a3 = 1 | ρ_a5 = 1 | ρ_at5 = 1 | ℓ_all 중앙 / 최소 | ℓ_all < 0.9 | ℓ_tgt 중앙 / 최소 | ℓ_tgt < 0.9 |',
             '|---|---|---|---|---|---|---|---|---|---|---|']
    groups = defaultdict(list)
    for r in rows:
        if int(r.get('n_ok') or 0) >= 2:
            groups[(r['backbone'], r['scenario'], r['fault'])].append(r)
    def q(rs, k):
        v = [fv(r, k) for r in rs if fv(r, k) is not None]
        if not v:
            return '--', '--'
        return f'{st.median(v):.3f} / {min(v):.3f}', f'{sum(1 for x in v if x < 0.9)}/{len(v)}'
    for (bb, sc, ft), rs in sorted(groups.items()):
        one = lambda k: f'{sum(1 for r in rs if fv(r, k) == 1.0)}/{len(rs)}'  # noqa: E731
        la, lan = q(rs, 'l_all')
        lt, ltn = q(rs, 'l_tgt')
        lines.append(f'| {bb} | {sc} | {ft} | {len(rs)} | {one("rho_a3")} | {one("rho_a5")} | {one("rho_at5")} | {la} | {lan} | {lt} | {ltn} |')
    (out_dir / 'replay_summary.md').write_text('\n'.join(lines) + '\n', encoding='utf-8')
    print('\n'.join(lines))


if __name__ == '__main__':
    main()
