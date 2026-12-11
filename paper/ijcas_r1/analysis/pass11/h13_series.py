# -*- coding: utf-8 -*-
"""H13: 시행별 시계열 요약 (참값 · PX4 위치 · PX4 속도 · 안전 명령) — 속도 피크 주변과 시작 1–3 s."""
import sys, bisect, math, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import h13_analyze as H

for nm in (sys.argv[1:] or ['K_ep01', 'K_ep02', 'J_b2_ep03_right', 'J_b4_ep02_fwd']):
    o, d = H.analyze(nm)
    bag, loc, sim, px, pen, pvel, sc = d['bag'], d['loc'], d['sim'], d['px'], d['pen'], d['pvel'], d['sc']
    print('=====', nm, o['desc'])
    steps = []
    for i in range(1, len(bag)):
        dp = math.dist(loc[i], loc[i - 1]); ds = sim[i] - sim[i - 1]
        steps.append((bag[i] - bag[0], dp / ds if ds > 0 else 0.0, dp, ds))
    for x in sorted(steps, key=lambda x: -x[1])[:4]:
        print(f'  FD peak t={x[0]:.2f}s speed={x[1]:.2f} step={x[2]:.3f} m dt_sim={x[3]*1000:.0f} ms')
    print('  T    | truth(x,y,z)      | PX4(x,y,z)        | |err| | |vPX4| | truth-spd | |cmd|')
    t0 = bag[0]
    pb = [b for b, _ in px]; cb = [b for b, _ in sc]
    for T in [0, 0.25, 0.5, 0.75, 1.0, 1.25, 1.5, 1.75, 2.0, 2.5, 3.0, 4.0, 6.0, 8.0, 10.0, 15.0, 20.0, 30.0, 40.0]:
        qt = t0 + T
        i = bisect.bisect_left(bag, qt)
        if i >= len(bag):
            break
        tp = loc[i]
        j = min(bisect.bisect_left(pb, qt), len(px) - 1)
        pe = pen[j]; pv = pvel[j]
        c = min(bisect.bisect_left(cb, qt), len(sc) - 1)
        l = sc[c][1][1]
        cv = math.sqrt(sum(v * v for v in l))
        i0 = max(0, i - 5); i1 = min(len(bag) - 1, i + 5)
        sp = math.dist(loc[i1], loc[i0]) / (bag[i1] - bag[i0])
        print(f'  {T:5.2f} | ({tp[0]:+.2f},{tp[1]:+.2f},{tp[2]:+.2f}) | ({pe[0]:+.2f},{pe[1]:+.2f},{pe[2]:+.2f}) | {math.dist(tp, pe):.2f}  | {math.hypot(*pv):.2f}   | {sp:.2f}      | {cv:.2f}')
