"""안전 명령 간격 분위수 · 마감 초과 (별도 모의 의견서 M13, 2026-12-01).

본 수집 bag(통합 스택 + 하한 검증)의 /cmd/trajectory_setpoint_safe(TwistStamped) 를 sqlite 로 읽어 두 시계로 간격을 잰다.
  - 기록 시계: bag 수신 시각(타임스탬프 열)
  - 발행 시각: 머리표 stamp — 필터가 명목 입력에서 복사한 시각(원고 τ_loop 정의)
간격을 모두 모아 P50 · P95 · P99 · 최대, 그리고 마감 75 ms(설계 주기 50 ms 의 1.5 배) · 100 ms 초과 수를 낸다.
시행마다 최대 간격과 중앙값도 모은다(중앙값: 2026-12-05 §16.47 ESM · 본문 대조, 본문 "모든 시행에서 중앙값 50.0 ms" 근거). 시행 무결성 점검에서 교체된 시도(_superseded)는 사본에 없다.

실행: .venv/bin/python paper/ijcas_r1/analysis/loop_timing/loop_intervals.py results/runs_local/ijcas_r1_fullrun12
"""
import glob
import sqlite3
import struct
import sys

import numpy as np


def main(run_dir):
    rec, pub, rec_max, pub_max, rec_med, pub_med, n_trials = [], [], [], [], [], [], 0
    for db in sorted(glob.glob(f'{run_dir}/*/*/*.db3')):
        if 'bag_status: complete' not in open(db.rsplit('/', 1)[0] + '/trial_meta.yaml').read():
            continue
        con = sqlite3.connect(f'file:{db}?mode=ro', uri=True)
        t = con.execute("select id from topics where name='/cmd/trajectory_setpoint_safe'").fetchone()
        if not t:
            con.close()
            continue
        rows = con.execute('select timestamp, data from messages where topic_id=? order by timestamp', t).fetchall()
        con.close()
        if len(rows) < 3:
            continue
        r = np.diff(np.array([ts for ts, _ in rows], float)) * 1e-9
        st = np.array([struct.unpack_from('<iI', b, 4) for _, b in rows], float)
        p = np.diff(st[:, 0] + st[:, 1] * 1e-9)
        rec.append(r); pub.append(p); rec_max.append(r.max()); pub_max.append(p.max())
        rec_med.append(np.median(r)); pub_med.append(np.median(p)); n_trials += 1
    for name, xs, mx, md in (('기록 시계', rec, rec_max, rec_med), ('발행 시각(τ_loop)', pub, pub_max, pub_med)):
        a = np.concatenate(xs)
        print(f'{name}: 시행 {n_trials} · 간격 {a.size} · P50 {np.median(a)*1e3:.1f} · P95 {np.percentile(a,95)*1e3:.1f} · '
              f'P99 {np.percentile(a,99)*1e3:.1f} · 최대 {a.max()*1e3:.1f} ms · >75 ms {int((a>0.075).sum())} '
              f'({(a>0.075).mean()*100:.3f}%) · >100 ms {int((a>0.1).sum())} ({(a>0.1).mean()*100:.3f}%) · '
              f'시행 최대 중앙 {np.median(mx)*1e3:.1f} ms · 시행 최대 P95 {np.percentile(mx,95)*1e3:.1f} ms · '
              f'시행 최대가 100 ms 넘은 시행 {int((np.array(mx)>0.1).sum())} · '
              f'시행별 중앙값 {np.min(md)*1e3:.2f}–{np.max(md)*1e3:.2f} ms')


if __name__ == '__main__':
    main(sys.argv[1])
