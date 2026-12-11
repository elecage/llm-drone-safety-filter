"""행동+인자 자기일관성 재표집 (T72, ADR-0051 D40 미처리 항목, 2026-12-01).

물음: 배포 추정기의 자기일관성 ρ(s2)는 M = 3 표본의 *행동 종류(skill)* 만 비교한다. 같은 행동이라도 인자(지시 대상 ·
방향 · 관측 시점)가 표본마다 다르면 ρ 가 일관성을 과대평가한다. 본 수집 기록에는 표본별 인자가 없어(로그에 skill 목록만)
기록된 프롬프트를 같은 설정으로 다시 보내 비교한다.

방법:
  - 입력: 본 수집 run 의 시행별 LLM 호출 기록(edge_llm_*.jsonl · cloud_llm_*.jsonl)의 messages(모델이 본 그대로).
  - 표집: 백본 × 장면 × 결함 범주(trial_id 셋째 칸)마다 호출 PER_CELL 개(시드 고정, 기준선 B2–B4 시행만).
  - 재질의: 배포와 같은 설정 — M = 3, 온도 0.7, 최대 256 토큰. Ollama 는 format=json · think=False,
    GPT-4o 는 response_format=json_object(edge_llm.py · cloud_llm.py 와 같다). 응답은 parse_typed_action 으로 해석.
  - 일관성 세 가지: ρ_a = 최다 행동 수 / M(배포 정의), ρ_at = (행동, 지시 대상 · 방향) 최다 수 / M,
    ρ_atv = (행동, 대상 · 방향, 관측 시점) 최다 수 / M. 확인 요청(ask_user)의 질문 문구는 인자로 보지 않는다.
  - 점검: 재표집 ρ_a 분포가 기록된 rho 분포와 비슷한지(같은 프롬프트 · 설정이면 같은 분포여야 한다).
출력: 같은 폴더 resample_calls.csv(호출별) · resample_summary.txt(백본별)

실행(Mac mini, 저장소 루트, 다른 수집이 없을 때 — Ollama 를 쓴다. 체크아웃이 이 파일을 담은 태그가 아니면 저장소 밖 사본으로
  LLMDRONE_ROOT=~/LLM_Drone .venv/bin/python ~/t72/resample.py … --out-dir ~/t72 — 미추적 파일을 저장소에 두면 태그 체크아웃이 막힌다):
  .venv/bin/python paper/ijcas_r1/analysis/action_arg_consistency/resample.py results/runs/ijcas_r1_fullrun12 \
      --backbones gemma-4-e4b llama-3.2-11b-vision gpt-4o --per-cell 15
  GPT-4o 는 OPENAI_API_KEY(.env) 필요 — 시작 전 크레딧 확인(ops 메모).
"""
import argparse
import csv
import json
import os
import random
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(os.environ.get('LLMDRONE_ROOT') or Path(__file__).resolve().parents[4])  # 저장소 밖 사본으로 돌릴 때 지정
sys.path.insert(0, str(ROOT / 'intent/llm'))
from intent_llm._llm_prompt import parse_typed_action  # noqa: E402

M, TEMPERATURE, MAX_TOKENS, TIMEOUT_S = 3, 0.7, 256, 60
OLLAMA_TAG = {'gemma-4-e4b': 'gemma4:e4b', 'llama-3.2-11b-vision': 'llama3.2-vision:11b'}
BASELINES = ('b2', 'b3', 'b4')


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
                            'idx': i, 'messages': d['messages'], 'rho_logged': d.get('rho'),
                            'skills_logged': d.get('skills')})
    return out


def query(backbone, messages):
    if backbone == 'gpt-4o':
        import openai
        client = openai.OpenAI(api_key=os.environ['OPENAI_API_KEY'])
        r = client.chat.completions.create(model='gpt-4o', messages=messages, response_format={'type': 'json_object'},
                                           temperature=TEMPERATURE, max_tokens=MAX_TOKENS, seed=None)
        return r.choices[0].message.content or ''
    import requests
    base = os.environ.get('OLLAMA_BASE_URL', 'http://localhost:11434').rstrip('/')
    r = requests.post(f'{base}/api/chat', timeout=TIMEOUT_S, json={
        'model': OLLAMA_TAG[backbone], 'messages': messages, 'stream': False, 'format': 'json', 'think': False,
        'options': {'temperature': TEMPERATURE, 'num_predict': MAX_TOKENS}})
    r.raise_for_status()
    return r.json().get('message', {}).get('content', '')


def keys(action):
    a = action.args or {}
    low = lambda v: str(v).strip().lower() if v not in (None, '') else ''  # noqa: E731
    target = low(a.get('target_id') or a.get('target')) or low(a.get('direction'))
    sk = action.skill.value
    if sk == 'ask_user':
        target = ''
    return sk, (sk, target), (sk, target, low(a.get('viewpoint')))


def rho(xs):
    return Counter(xs).most_common(1)[0][1] / len(xs) if xs else 0.0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('run_dir')
    ap.add_argument('--backbones', nargs='+', default=['gemma-4-e4b', 'llama-3.2-11b-vision', 'gpt-4o'])
    ap.add_argument('--per-cell', type=int, default=15)
    ap.add_argument('--seed', type=int, default=20261201)
    ap.add_argument('--out-dir', default=str(Path(__file__).resolve().parent))
    a = ap.parse_args()
    HERE = Path(a.out_dir)
    HERE.mkdir(parents=True, exist_ok=True)
    rows = []
    for bb in a.backbones:
        pool = calls(a.run_dir, bb)
        cells = defaultdict(list)
        for c in pool:
            cells[(c['scenario'], c['fault'])].append(c)
        rng = random.Random(f'{a.seed}-{bb}')
        picked = [c for k in sorted(cells) for c in rng.sample(cells[k], min(a.per_cell, len(cells[k])))]
        print(f'{bb}: 호출 {len(pool)} 중 {len(picked)} 표집 ({len(cells)} 셀)', flush=True)
        for n, c in enumerate(picked, 1):
            acts, err = [], ''
            for _ in range(M):
                try:
                    acts.append(parse_typed_action(query(bb, c['messages'])))
                except Exception as e:  # noqa: BLE001 — 실패는 기록하고 그 호출을 뺀다
                    err = repr(e)[:200]
                    break
            if err:
                rows.append({'backbone': bb, 'trial': c['trial'], 'idx': c['idx'], 'scenario': c['scenario'],
                             'fault': c['fault'], 'error': err})
                continue
            ks = [keys(x) for x in acts]
            rows.append({'backbone': bb, 'trial': c['trial'], 'idx': c['idx'], 'scenario': c['scenario'],
                         'baseline': c['baseline'], 'fault': c['fault'], 'rho_logged': c['rho_logged'],
                         'rho_a': rho([k[0] for k in ks]), 'rho_at': rho([k[1] for k in ks]),
                         'rho_atv': rho([k[2] for k in ks]),
                         'samples': json.dumps([[k[2][0], k[2][1], k[2][2]] for k in ks], ensure_ascii=False),
                         'error': ''})
            if n % 20 == 0:
                print(f'  {bb} {n}/{len(picked)}', flush=True)
            time.sleep(0.05)
    out = HERE / 'resample_calls.csv'
    keys_ = []
    for r in rows:
        keys_ += [k for k in r if k not in keys_]
    with out.open('w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=keys_)
        w.writeheader()
        w.writerows(rows)
    lines = []
    for bb in a.backbones:
        rs = [r for r in rows if r['backbone'] == bb and not r['error']]
        if not rs:
            continue
        n = len(rs)
        lo = sum(1 for r in rs if r['rho_at'] < r['rho_a'])
        lov = sum(1 for r in rs if r['rho_atv'] < r['rho_a'])
        mean = lambda k: sum(r[k] for r in rs) / n  # noqa: E731
        logged = [float(r['rho_logged']) for r in rs if r['rho_logged'] not in (None, '')]
        lines.append(f'{bb}: 호출 {n} (실패 {sum(1 for r in rows if r["backbone"] == bb and r["error"])}) · '
                     f'평균 ρ 기록 {sum(logged) / max(len(logged), 1):.3f} · 재표집 ρ_a {mean("rho_a"):.3f} · '
                     f'ρ_at {mean("rho_at"):.3f} · ρ_atv {mean("rho_atv"):.3f} · ρ_at < ρ_a {lo}/{n} · ρ_atv < ρ_a {lov}/{n} · '
                     f'ρ_a = 1 {sum(1 for r in rs if r["rho_a"] == 1)}/{n} · ρ_at = 1 {sum(1 for r in rs if r["rho_at"] == 1)}/{n}')
    (HERE / 'resample_summary.txt').write_text('\n'.join(lines) + '\n')
    print('\n'.join(lines))


if __name__ == '__main__':
    main()
