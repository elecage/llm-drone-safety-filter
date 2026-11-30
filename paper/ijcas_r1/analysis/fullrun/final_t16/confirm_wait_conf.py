# -*- coding: utf-8 -*-
"""확인 대기 중 신뢰도 거동(기록부 E-6.4-01, ADR-0051 D22) — 시행 기록 대조.

두 경우를 bag 으로 본다.
  (1) 게이트가 확인을 요청한 시행(B4): 확인 결정 시각 전후의 신뢰도 $\\tilde c$(`/intent/grounding_confidence`).
      D22 코드 판독 = 그 명령의 신호·지시 대상이 유지되어 신뢰도가 감쇠하지 않는다.
  (2) *의도해석기* 가 스스로 질문한 시행(GPT-4o 머그컵 장면 결함 없음 B2·B3): 시행 내내의 신뢰도.
      D22 코드 판독 = 지시 대상이 비어 신뢰도가 0 을 향한다.
표준 라이브러리만 쓴다(CDR: Float32 = 4 바이트 머리 + float32, String = 머리 + uint32 길이 + 문자열).

사용(sim 호스트): python3 confirm_wait_conf.py <trial_dir> [...] > confirm_wait_conf.txt
"""
import glob
import json
import sqlite3
import struct
import sys


def rows(db, topic):
    con = sqlite3.connect(f'file:{db}?mode=ro', uri=True)
    r = con.execute("select m.timestamp, m.data from messages m join topics t on t.id = m.topic_id "
                    "where t.name = ? order by m.timestamp", (topic,)).fetchall()
    con.close()
    return r


def f32(b):
    return struct.unpack_from('<f', bytes(b), 4)[0]


def sstr(b):
    b = bytes(b)
    n = struct.unpack_from('<I', b, 4)[0]
    return b[8:8 + n - 1].decode('utf-8', errors='replace')


for td in sys.argv[1:]:
    td = td.rstrip('/')
    dbs = glob.glob(td + '/*.db3')
    if not dbs:
        print(td.split('/')[-1], 'no_bag')
        continue
    db = dbs[0]
    c = [(t, f32(d)) for t, d in rows(db, '/intent/grounding_confidence')]
    dec = []
    for t, d in rows(db, '/tier2/decision'):
        try:
            j = json.loads(sstr(d))
        except ValueError:
            continue
        dec.append((t, j.get('decision'), j.get('sigma')))
    if not c:
        print(td.split('/')[-1], 'no_confidence')
        continue
    t0 = c[0][0]
    rel = lambda t: (t - t0) / 1e9
    name = td.split('/')[-1]
    print('==', name, '· 신뢰도 표본 %d · 결정 %d' % (len(c), len(dec)))
    print('   결정:', ' '.join('%s(%s)@%.1fs' % (k, s, rel(t)) for t, k, s in dec))
    conf = [t for t, k, _ in dec if k == 'confirm']
    if conf:
        tc = conf[0]
        nxt = [t for t, _, _ in dec if t > tc]
        te = nxt[0] if nxt else c[-1][0]
        win = [v for t, v in c if tc <= t <= te]
        before = [v for t, v in c if tc - 1e9 <= t < tc]
        print('   확인 요청 @%.1fs → 다음 결정 @%.1fs : 직전 1 s 평균 %.3f · 대기 중 최소 %.3f · 최대 %.3f · 끝 %.3f'
              % (rel(tc), rel(te), sum(before) / len(before) if before else float('nan'),
                 min(win) if win else float('nan'), max(win) if win else float('nan'),
                 win[-1] if win else float('nan')))
    else:
        vals = [v for _, v in c]
        print('   확인 요청 없음 : 시행 내내 최소 %.3f · 최대 %.3f · 끝 %.3f · 0.01 이상 표본 비율 %.3f'
              % (min(vals), max(vals), vals[-1], sum(v >= 0.01 for v in vals) / len(vals)))
