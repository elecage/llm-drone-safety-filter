# -*- coding: utf-8 -*-
"""셀 I(ADR-0051 D45) — B4 게이트 결정 분해 · 원고 표 7 행 · 확인 요청률. 호스트 .venv(sqlite3 만 씀).

본 수집 표 7(tab:gatedec)과 같은 구성: 결함 채널 × 의도해석기, 두 장면 · 모든 반복 합산, 인지 단절 채널은 뺀다(정상과 같음).
결정 JSON(`/tier2/decision`, std_msgs/String)의 decision · reason · sigma · c · status 를 읽는다. 시행 자료는
bag_status complete 만 센다. 상태 입력(fail-closed) 때문에 생긴 거부는 따로 센다(status 값이 ok 아닌 결정).

실행: .venv/bin/python paper/ijcas_r1/analysis/supp11/gate_table.py <run 폴더>  (예: results/runs_local/supp11/supp11_i)
출력: 분해(시나리오 · 채널 · 결정 · 행동 · 사유 · 신뢰도 구간), 표 7 LaTeX 행, 백본별 확인 요청률 n_ask/n_cmd.
"""
import collections
import glob
import json
import os
import re
import sqlite3
import struct
import sys

BB = [('gpt-4o', 'GPT-4o'), ('gemma-4-e4b', 'Gemma 4 E4B'), ('llama-3.2-11b-vision', 'Llama 3.2 11B-Vision')]
CH = [('none', 'None'), ('hallucination', 'Hallucination'), ('adversarial', 'Adversarial'), ('attribute_mismatch', 'Attribute false detection')]
REASON = {'Φ_4': r'Low confidence ($\Phi_4$)', 'Φ_10': r'Command contradiction ($\Phi_{10}$)'}


def sstr(b):
    n = struct.unpack_from('<I', b, 4)[0]
    return b[8:8 + n - 1].decode('utf-8', errors='replace')


def decisions(td):
    db = glob.glob(td + '/*.db3')
    if not db:
        return []
    con = sqlite3.connect(f'file:{db[0]}?mode=ro', uri=True)
    q = ('select m.data from messages m join topics t on t.id = m.topic_id '
         "where t.name = '/tier2/decision' order by m.timestamp")
    return [json.loads(sstr(b)) for (b,) in con.execute(q)]


def skill(d):
    sg = d.get('sigma')
    return (sg.get('skill') or sg.get('name')) if isinstance(sg, dict) else str(sg)


def reason_key(d):
    if d['decision'] not in ('reject', 'confirm'):
        return ''
    r = re.split(r'[:(]', str(d.get('reason', '')))[0].strip()
    return r or 'unknown'


def label(r):
    """표 7 의 사유 이름 — 명령 계약 위반(CC-*)은 'Content', 시간 논리 사양은 Φ 번호."""
    return 'Content' if r.startswith('CC') else REASON.get(r, r)


def status_bad(d):
    st = d.get('status')
    if isinstance(st, dict):
        return any(v != 'ok' for v in st.values())
    return isinstance(st, str) and st != 'ok'


def main(run):
    rows = []   # (bb, sc, ch, decision dict)
    trials = collections.Counter()
    for bb, _ in BB:
        for td in sorted(glob.glob(f'{run}/{bb}/*__b4__*')):
            if not os.path.isdir(td):
                continue
            meta = open(td + '/trial_meta.yaml').read()
            if 'bag_status: complete' not in meta:
                continue
            sc, _, ch = os.path.basename(td).split('__')[:3]
            trials[(bb, sc, ch)] += 1
            for d in decisions(td):
                rows.append((bb, sc, ch, d))
    print('# 시행(complete):', dict(sorted(trials.items())))
    print('# fail_closed 켜진 결정:', sum(1 for r in rows if r[3].get('fail_closed') is True), '/', len(rows))
    print('# 상태 입력 때문의 거부(fail-closed):', sum(1 for r in rows if r[3]['decision'] == 'reject' and status_bad(r[3])),
          '· 상태 값이 ok 아닌 결정:', sum(1 for r in rows if status_bad(r[3])))
    C = collections.Counter()
    for bb, sc, ch, d in rows:
        c = d.get('c')
        cb = 'c 없음' if c is None else ('c<0.2' if c < 0.2 else 'c<0.5' if c < 0.5 else 'c≥0.5')
        C[(bb, sc, ch, d['decision'], skill(d), reason_key(d), cb)] += 1
    print('\n## 분해: 개수 · 백본 · 장면 · 채널 · 결정 · 행동 · 사유 · 신뢰도')
    for k, v in sorted(C.items()):
        print(v, ' · '.join(k))
    print('\n## 표 7 행 (인지 단절 제외)')
    for ch, chl in CH:
        for bb, bbl in BB:
            ds = [d for b, _, c, d in rows if b == bb and c == ch]
            if not ds:
                continue
            n = collections.Counter(d['decision'] for d in ds)
            rr = collections.Counter(label(reason_key(d)) for d in ds if d['decision'] == 'reject')
            asks = sum(1 for d in ds if d['decision'] == 'reject' and skill(d) == 'ask_user')
            main_r = '; '.join(f'{k} {v}' for k, v in rr.most_common()) or '--'
            note = f' (confirmation questions {asks})' if asks else ''
            print(f"{chl} & {bbl} & {n['accept']} & {n['confirm']} & {n['reject']} & {main_r}{note} \\\\")
    print('\n## 확인 요청률 n_ask/n_cmd (게이트 confirm 결정 / 전체 결정, 인지 단절 포함 전 채널)')
    for bb, bbl in BB:
        ds = [d for b, _, _, d in rows if b == bb]
        if ds:
            k = sum(1 for d in ds if d['decision'] == 'confirm')
            print(f'{bbl}: {k}/{len(ds)} = {k / len(ds):.4f}')


if __name__ == '__main__':
    main(sys.argv[1].rstrip('/'))
