"""신뢰도 세 신호의 비중 (2026-12-02, 연구자 "엔트로피, 자기일관성, 로그확률이 결과에 미치는 영향의 비중은?").

c_g = s1 · s2 · s3(s1 = 1 − H, s2 = ρ, s3 = ℓ̄)이므로 −ln c_g = −ln s1 − ln s2 − ln s3 로 나뉜다.
본 수집(태그 16) B2–B4 시행의 추정기 보고(/intent/estimator/report)에서 지시 대상이 보이는 틱(s1 부재 아님)만 써서
  (가) 신뢰도 부족분 몫: Σ(−ln s_k) / Σ(−ln c_g) — 신뢰도를 1 에서 끌어내린 양 가운데 각 신호의 몫
  (나) 분산 몫: Cov(ln s_k, ln c_g) / Var(ln c_g) — 신뢰도가 틱마다 달라진 정도 가운데 각 신호의 몫(합 1)
  (다) 가장 낮은 신호(묶는 신호) 비율: c_g < 0.95 인 틱에서 셋 중 최솟값이 어느 신호인가
를 백본 · 장면별로 낸다. 0 인 신호는 ln 이 없으므로 1e-6 으로 바닥을 둔다(그 틱은 따로 센다).
실행: .venv/bin/python paper/ijcas_r1/analysis/confidence_components/shares.py results/runs/ijcas_r1_fullrun12
출력: 같은 폴더 shares.md
"""
import json
import math
import sqlite3
import struct
import sys
from collections import defaultdict
from pathlib import Path

TOPIC = '/intent/estimator/report'
BASELINES = ('b2', 'b3', 'b4')
FLOOR = 1e-6


def reports(db):
    con = sqlite3.connect(f'file:{db}?mode=ro', uri=True)
    try:
        tid = con.execute('select id from topics where name=?', (TOPIC,)).fetchone()
        rows = con.execute('select data from messages where topic_id=? order by timestamp', tid).fetchall() if tid else []
    finally:
        con.close()
    for (blob,) in rows:
        try:
            n = struct.unpack_from('<I', blob, 4)[0]
            yield json.loads(blob[8:8 + n - 1].decode('utf-8'))
        except Exception:
            continue


def main(run_dir):
    acc = defaultdict(lambda: {'n': 0, 'zero': [0, 0, 0], 'def': [0.0, 0.0, 0.0], 'xs': [], 'bind': [0, 0, 0], 'nb': 0})
    for d in sorted(Path(run_dir).glob('*/*/')):
        parts = d.name.split('__')
        if len(parts) < 5 or parts[1] not in BASELINES:
            continue
        meta = d / 'trial_meta.yaml'
        if not meta.is_file() or 'bag_status: complete' not in meta.read_text():
            continue
        dbs = sorted(d.glob('*.db3'))
        if not dbs:
            continue
        key = (d.parent.name, parts[0])
        a = acc[key]
        for r in reports(dbs[0]):
            if r.get('s1_absent') or r.get('s1_reason') in ('external', 'external_prehold'):
                continue
            s = [r.get('s1'), r.get('s2'), r.get('s3')]
            if any(v is None for v in s):
                continue
            s = [min(1.0, max(0.0, float(v))) for v in s]
            a['n'] += 1
            for k in range(3):
                if s[k] <= 0:
                    a['zero'][k] += 1
            ln = [math.log(max(v, FLOOR)) for v in s]
            for k in range(3):
                a['def'][k] += -ln[k]
            a['xs'].append(ln)
            c = s[0] * s[1] * s[2]
            if c < 0.95:
                a['nb'] += 1
                a['bind'][min(range(3), key=lambda k: s[k])] += 1
    lines = ['# 신뢰도 세 신호의 비중 (`shares.py`, 본 수집 태그 16 B2–B4, 지시 대상이 보이는 틱)', '',
             's1 = 1 − H(지시 후보 엔트로피), s2 = ρ(자기일관성), s3 = ℓ̄(로그확률, 로컬 모델은 구조상 1).', '',
             '| 백본 | 장면 | 틱 | 부족분 몫 s1 / s2 / s3 | 분산 몫 s1 / s2 / s3 | c < 0.95 틱 | 그중 가장 낮은 신호 s1 / s2 / s3 | 0 인 틱 s1 / s2 / s3 |',
             '|---|---|---|---|---|---|---|---|']
    tot = defaultdict(lambda: {'def': [0.0] * 3})
    for (bb, sc), a in sorted(acc.items()):
        if not a['n']:
            continue
        D = sum(a['def']) or 1e-12
        n = len(a['xs'])
        mean = [sum(x[k] for x in a['xs']) / n for k in range(3)]
        lc = [sum(x) for x in a['xs']]
        mc = sum(lc) / n
        var = sum((v - mc) ** 2 for v in lc) / n or 1e-12
        cov = [sum((x[k] - mean[k]) * (lc[i] - mc) for i, x in enumerate(a['xs'])) / n for k in range(3)]
        nb = a['nb'] or 1
        pct = lambda v: f'{100 * v:.0f}%'  # noqa: E731
        lines.append(f"| {bb} | {sc} | {a['n']} | {' / '.join(pct(a['def'][k] / D) for k in range(3))} | "
                     f"{' / '.join(pct(cov[k] / var) for k in range(3))} | {a['nb']} | "
                     f"{' / '.join(pct(a['bind'][k] / nb) for k in range(3))} | {' / '.join(str(z) for z in a['zero'])} |")
    out = Path(__file__).resolve().parent / 'shares.md'
    out.write_text('\n'.join(lines) + '\n', encoding='utf-8')
    print('\n'.join(lines))


if __name__ == '__main__':
    main(sys.argv[1])
