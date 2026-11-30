#!/usr/bin/env python3
"""scan_llm_fallback.py — LLM 호출 오류가 '사용자에게 묻기'로 조용히 대체된 시행을 bag 에서 찾는다.

배경: `edge_llm.py`·`cloud_llm.py` 는 Ollama·OpenAI 호출 오류를 예외로 올리지 않고 ASK_USER
(질문 'I encountered an error. Please try again.', c_raw 0)로 대체하며 JSONL 호출 기록도 남기지 않는다.
그대로 두면 그 시행이 정상적인 확인 요청 결과로 집계된다. 실행 로그의 경고("Ollama 오류"·"API 오류")와
별개로, 데이터 자체에서 확인한다.

판정 (시행마다, bag sqlite 직접 조회 — ROS 불필요):
  - 대체 메시지: 모든 토픽의 메시지 바이트에 위 질문 문자열이 있으면 센다(σ 페이로드의 theta 에 들어간다).
  - 기록 수 대조: bag `/intent/llm_sigma*` 메시지 수 대 `*llm*.jsonl` 줄 수. 대체가 있으면 bag 이 많아진다.
    B4(체인 호출이 JSONL 에만 남음)와 결함 주입이 σ 를 바꾸는 셀은 JSONL 이 많은 쪽이 정상이다.
대체 메시지가 하나라도 있으면 종료 코드 1. bag 을 찾지 못한 시행 수도 출력한다(검사하지 못한 시행을 조용히 넘기지 않는다).

실행 (sim 호스트, 표준 라이브러리만):
  python3 scripts/scan_llm_fallback.py results/runs/<RUN_ID> [results/runs/<RUN_ID> ...] [--backbone gpt-4o]
"""
from __future__ import annotations

import argparse
import collections
import glob
import re
import sqlite3
import sys

FALLBACK = b'I encountered an error'


def scan(run: str, backbone: str | None) -> tuple[int, collections.Counter, collections.Counter, list, list]:
    hits: collections.Counter = collections.Counter()
    mism: collections.Counter = collections.Counter()
    bad: list = []
    nobag: list = []
    n = 0
    for td in sorted(glob.glob(f'{run}/{backbone or "*"}/*/')):
        if '_superseded' in td or '/_' in td:
            continue
        # bag 은 시행 폴더 바로 아래 또는 한 단계 아래(<trial>/<trial_id>/) — bag_integrity.find_rosbag_metadata 와 같은 배치
        dbs = glob.glob(td + '*.db3') or glob.glob(td + '*/*.db3')
        if not dbs:
            nobag.append(td)
            continue
        n += 1
        nb = 0
        for db in sorted(dbs):  # 분할 bag 은 조각마다 검사해 합친다(bag_integrity 와 같음)
            con = sqlite3.connect(db)
            for (name,) in con.execute('select t.name from messages m join topics t on m.topic_id = t.id '
                                       'where instr(m.data, ?) > 0', (FALLBACK,)):
                hits[name] += 1
                bad.append(td)
            nb += con.execute("select count(m.id) from topics t left join messages m on m.topic_id = t.id "
                              "where t.name like '/intent/llm_sigma%'").fetchone()[0]
            con.close()
        nj = sum(sum(1 for _ in open(j, encoding='utf-8', errors='replace')) for j in glob.glob(td + '*llm*.jsonl'))
        if nb != nj:
            m = re.search(r'__(b\w+?)__', td)
            mism[(m.group(1) if m else '?', 'bag>jsonl' if nb > nj else 'jsonl>bag')] += 1
    return n, hits, mism, bad, nobag


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('runs', nargs='+')
    ap.add_argument('--backbone', default=None, help='백본 폴더 이름 하나로 제한 (예: gpt-4o)')
    a = ap.parse_args()
    rc = 0
    for run in a.runs:
        n, hits, mism, bad, nobag = scan(run.rstrip('/'), a.backbone)
        print(f'{run}: 시행 {n} · bag 없음 {len(nobag)} · 대체 메시지 {sum(hits.values())} {dict(hits)} · 기록 수 불일치 {dict(mism)}')
        for td in nobag[:10]:
            print(f'  bag 없음(검사 못 함): {td}')
        for td in sorted(set(bad))[:20]:
            print(f'  대체: {td}')
        if hits:
            rc = 1
    return rc


if __name__ == '__main__':
    sys.exit(main())
