"""셀 I(ADR-0051 D45) 스모크 점검 — fail-closed 상태 입력이 실제로 들어오는지 bag 에서 센다.

시행마다: 게이트 결정 수 · 그 가운데 상태(배터리 · 링크 · 티어 1) 때문에 거부된 수, 배터리 최저 [%],
티어 1 활성 신호 최대 간격 [s], 링크 상실 True 표본 수. 상태 거부가 하나라도 있거나 배터리가 30 % 아래면 실패(종료 코드 1).

실행(저장소 루트, 호스트 .venv — sqlite3 만 씀): .venv/bin/python paper/ijcas_r1/analysis/supp11/status_check.py results/runs/smoke_supp11
"""
import glob
import json
import sqlite3
import struct
import sys

DEC_TOPICS = ('/tier2/gate/decision', '/tier2/decision')


def rows(con, topic):
    return con.execute('select m.timestamp, m.data from messages m join topics t on t.id = m.topic_id '
                       'where t.name = ? order by m.timestamp', (topic,)).fetchall()


def sstr(b):
    n = struct.unpack_from('<I', b, 4)[0]
    return b[8:8 + n - 1].decode('utf-8', errors='replace')


def main(run):
    bad = 0
    for db in sorted(glob.glob(f'{run}/*/*/*.db3')):
        name = db.split('/')[-2]
        con = sqlite3.connect(f'file:{db}?mode=ro', uri=True)
        topics = {t for (t,) in con.execute('select name from topics')}
        dec = next((t for t in DEC_TOPICS if t in topics), None)
        n_dec = n_status = 0
        for _, b in (rows(con, dec) if dec else []):
            d = json.loads(sstr(b))
            n_dec += 1
            st = d.get('status')
            if isinstance(st, dict) and any(v != 'ok' for v in st.values()):
                n_status += 1
            elif isinstance(st, str) and st != 'ok':
                n_status += 1
        bat = [struct.unpack_from('<f', b, 4)[0] for _, b in rows(con, '/tier2/sensor/battery_pct')]
        hb = [t for t, _ in rows(con, '/tier1/state/active')]
        gap = max((b - a for a, b in zip(hb, hb[1:])), default=float('nan')) / 1e9
        lost = sum(1 for _, b in rows(con, '/tier2/sensor/link_lost') if b[4] == 1)
        bmin = min(bat) if bat else float('nan')
        ok = n_status == 0 and bat and bmin >= 30.0 and hb
        bad += 0 if ok else 1
        print(f'{"OK " if ok else "BAD"} {name}: 결정 {n_dec} · 상태 거부 {n_status} · 배터리 최저 {bmin:.1f} % ({len(bat)} 표본) · '
              f'티어 1 신호 {len(hb)} 최대 간격 {gap:.2f} s · 링크 상실 표본 {lost}')
    print(f'[상태 점검] 실패 {bad}')
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1]))
