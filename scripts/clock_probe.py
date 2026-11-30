"""컨테이너 시계 계단 측정 — ADR-0051 D9 원인 실측 (sim 호스트 macOS 에서 실행).

배경: 본실험 bag 17 시행에서 컨테이너 쪽 시계가 약 ±2.1 s 계단식으로 바뀌어 `/clock` 이
흔들리고 tier1 안전 명령이 약 2 s 멈춘 것을 확인했다(paper/ijcas_r1/bag_scan/README.md).
근원 후보는 Docker Desktop 가상머신의 시계 보정이다. 이 스크립트로 두 겹을 기록해 계단의
존재·크기·빈도를 실측한다.

1. **VM 내부**: 측정용 컨테이너(로컬 이미지, 이미지 내려받기 없음) 안에서 0.1 s 마다
   CLOCK_REALTIME·CLOCK_MONOTONIC 을 기록한다. 둘의 차이가 계단식으로 바뀌면 VM 벽시계가
   보정(step)된 것이다.
2. **호스트 대 컨테이너**: 호스트에서 2 s 마다 `docker exec date` 로 두 벽시계의 차이를 잰다.
   exec 왕복 시간의 절반으로 지연을 보정한다.

사용 (sim 호스트에서, 표준 라이브러리만):
  python3 clock_probe.py start  [--image llmdrone-sim:latest] [--out ~/clockprobe]
  python3 clock_probe.py report [--out ~/clockprobe] [--step-ms 50]
  python3 clock_probe.py stop   [--out ~/clockprobe]
  python3 clock_probe.py mark <label> [--at <epoch_s>]   # 시험 조건 구간 시작 표시
  python3 clock_probe.py events [--out ~/clockprobe]     # 사건마다 호스트 로그 ±10 s 수집

`report` 는 `mark` 로 나눈 구간별 사건 수·시간당 발생률을 함께 낸다(완화책 비교용).

`start` 는 측정용 컨테이너(`llmdrone-clockprobe`)와 호스트 표본기(nohup 자식 프로세스)를
띄우고 즉시 돌아온다. 다른 컨테이너(사용자 스마트홈 `edge_*` 등)는 건드리지 않는다.
"""
import argparse
import os
import signal
import subprocess
import sys
import time

NAME = 'llmdrone-clockprobe'
DOCKER = '/usr/local/bin/docker'
VM_LOOP = (
    'import time\n'
    'while True:\n'
    '    print(f"{time.time():.6f} {time.monotonic():.6f}", flush=True)\n'
    '    time.sleep(0.1)\n'
)


def sample_loop(out, period_s):
    path = os.path.join(out, 'host_offset.csv')
    with open(path, 'a', buffering=1) as f:
        if f.tell() == 0:
            f.write('host_t0,host_t1,host_mono,container_t,offset_s,rtt_s\n')
        while True:
            t0 = time.time()
            r = subprocess.run([DOCKER, 'exec', NAME, 'date', '+%s.%N'],
                               capture_output=True, text=True)
            t1 = time.time()
            if r.returncode == 0 and r.stdout.strip():
                ct = float(r.stdout.strip())
                mid = (t0 + t1) / 2
                f.write(f'{t0:.6f},{t1:.6f},{time.monotonic():.6f},{ct:.6f},'
                        f'{mid - ct:.6f},{t1 - t0:.6f}\n')
            time.sleep(period_s)


def start(args):
    os.makedirs(args.out, exist_ok=True)
    subprocess.run([DOCKER, 'rm', '-f', NAME], capture_output=True)
    r = subprocess.run([DOCKER, 'run', '-d', '--name', NAME, '--entrypoint', 'python3',
                        args.image, '-u', '-c', VM_LOOP], capture_output=True, text=True)
    if r.returncode != 0:
        sys.exit(f'probe container start failed: {r.stderr.strip()}')
    log = open(os.path.join(args.out, 'sampler.log'), 'a')
    p = subprocess.Popen([sys.executable, os.path.abspath(__file__), '_sample',
                          '--out', args.out, '--period', str(args.period)],
                         stdout=log, stderr=log, stdin=subprocess.DEVNULL,
                         start_new_session=True)
    with open(os.path.join(args.out, 'sampler.pid'), 'w') as f:
        f.write(str(p.pid))
    with open(os.path.join(args.out, 'started.txt'), 'a') as f:
        f.write(f'{time.strftime("%Y-%m-%dT%H:%M:%S%z")} image={args.image} '
                f'container={r.stdout.strip()[:12]} sampler_pid={p.pid}\n')
    print(f'started: container {NAME}, sampler pid {p.pid}, out {args.out}')


def stop(args):
    pidf = os.path.join(args.out, 'sampler.pid')
    if os.path.exists(pidf):
        try:
            os.kill(int(open(pidf).read()), signal.SIGTERM)
        except (ProcessLookupError, ValueError):
            pass
    vm = subprocess.run([DOCKER, 'logs', NAME], capture_output=True, text=True)
    if vm.stdout:
        with open(os.path.join(args.out, 'vm_clock.txt'), 'w') as f:
            f.write(vm.stdout)
    subprocess.run([DOCKER, 'rm', '-f', NAME], capture_output=True)
    print('stopped; vm log saved' if vm.stdout else 'stopped; no vm log')


def load_phases(out):
    path = os.path.join(out, 'phases.txt')
    if not os.path.exists(path):
        return []
    ph = []
    for ln in open(path).read().splitlines():
        t, label = ln.split(' ', 1)
        ph.append((float(t), label))
    return sorted(ph)


def mark(args):
    t = args.at if args.at else time.time()
    with open(os.path.join(args.out, 'phases.txt'), 'a') as f:
        f.write(f'{t:.3f} {args.label}\n')
    print(f'phase "{args.label}" from {time.strftime("%m-%d %H:%M:%S", time.localtime(t))}')


def freeze_events(out, thr):
    """호스트 대비 컨테이너 시계가 뒤처지기 시작한 시각들(= VM 정지 사건)."""
    path = os.path.join(out, 'host_offset.csv')
    if not os.path.exists(path):
        return [], []
    H = [tuple(map(float, ln.split(','))) for ln in open(path).read().splitlines()[1:] if ln]
    ev = [a[0] for a, b in zip(H, H[1:]) if (b[4] - a[4]) > thr]
    return ev, H


def events(args):
    ev, _ = freeze_events(args.out, args.step_ms / 1000.0)
    d = os.path.join(args.out, 'events')
    os.makedirs(d, exist_ok=True)
    for t in ev:
        tag = time.strftime('%Y%m%d_%H%M%S', time.localtime(t))
        fn = os.path.join(d, f'{tag}.log')
        if os.path.exists(fn):
            continue
        st = time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(t - 10))
        en = time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(t + 10))
        r = subprocess.run(['/usr/bin/log', 'show', '--style', 'compact', '--start', st,
                            '--end', en], capture_output=True, text=True)
        open(fn, 'w').write(r.stdout)
        procs = {}
        for ln in r.stdout.splitlines():
            parts = ln.split()
            if len(parts) > 3:
                k = parts[3].split('[')[0]
                procs[k] = procs.get(k, 0) + 1
        top = sorted(procs.items(), key=lambda kv: -kv[1])[:8]
        print(f'{tag}: {len(r.stdout.splitlines())} log lines, top {top}')


def report(args):
    thr = args.step_ms / 1000.0
    vm = subprocess.run([DOCKER, 'logs', NAME], capture_output=True, text=True).stdout
    if not vm and os.path.exists(os.path.join(args.out, 'vm_clock.txt')):
        vm = open(os.path.join(args.out, 'vm_clock.txt')).read()
    rows = [tuple(map(float, ln.split())) for ln in vm.splitlines() if len(ln.split()) == 2]
    print(f'VM samples: {len(rows)}', end='')
    if rows:
        span = rows[-1][1] - rows[0][1]
        print(f' over {span / 3600:.2f} h (monotonic)')
        steps = []
        for (r0, m0), (r1, m1) in zip(rows, rows[1:]):
            d = (r1 - r0) - (m1 - m0)
            if abs(d) > thr:
                steps.append((r0, d, m1 - m0))
        print(f'  VM realtime steps |Δ(realtime−monotonic)| > {args.step_ms} ms: {len(steps)}')
        for r0, d, dm in steps[:50]:
            print(f'    {time.strftime("%m-%d %H:%M:%S", time.localtime(r0))}  '
                  f'step {d:+.3f} s  (monotonic gap {dm:.3f} s)')
        ph = load_phases(args.out) or [(rows[0][0], '(unmarked)')]
        print('  VM-confirmed clock steps by phase (endpoint for mitigation comparison;'
              ' large = |step| >= 1 s):')
        for k, (t0, label) in enumerate(ph):
            t1 = ph[k + 1][0] if k + 1 < len(ph) else rows[-1][0]
            t0c = max(t0, rows[0][0])
            hrs = max(t1 - t0c, 0) / 3600
            n = sum(1 for r0, d, _ in steps if t0c <= r0 < t1)
            nl = sum(1 for r0, d, _ in steps if t0c <= r0 < t1 and abs(d) >= 1.0)
            rate = f'{n / hrs:.2f}/h, large {nl / hrs:.2f}/h' if hrs > 0 else '-'
            print(f'    {label:24s} {time.strftime("%m-%d %H:%M", time.localtime(t0c))}'
                  f' – {time.strftime("%m-%d %H:%M", time.localtime(t1))}'
                  f'  {hrs:5.2f} h  steps={n} (large {nl})  rate={rate}')
        gaps = [(r0, m1 - m0) for (r0, m0), (_, m1) in zip(rows, rows[1:]) if m1 - m0 > 1.0]
        print(f'  VM sampling gaps > 1 s (VM stall candidates): {len(gaps)}')
        for r0, g in gaps[:20]:
            print(f'    {time.strftime("%m-%d %H:%M:%S", time.localtime(r0))}  gap {g:.2f} s')
    path = os.path.join(args.out, 'host_offset.csv')
    if os.path.exists(path):
        lines = open(path).read().splitlines()[1:]
        H = [tuple(map(float, ln.split(','))) for ln in lines if ln]
        print(f'host↔container samples: {len(H)}')
        if H:
            offs = [h[4] for h in H]
            print(f'  offset host−container [s]: first {offs[0]:+.4f}  last {offs[-1]:+.4f}  '
                  f'min {min(offs):+.4f}  max {max(offs):+.4f}')
            jumps = [(a[0], b[4] - a[4]) for a, b in zip(H, H[1:]) if abs(b[4] - a[4]) > thr]
            print(f'  offset jumps > {args.step_ms} ms between samples: {len(jumps)}')
            for t, j in jumps[:50]:
                print(f'    {time.strftime("%m-%d %H:%M:%S", time.localtime(t))}  {j:+.3f} s')
            ev, _ = freeze_events(args.out, thr)
            ph = load_phases(args.out) or [(H[0][0], '(unmarked)')]
            end = H[-1][0]
            print('  host-side offset jumps by phase (includes exec-latency noise; use VM-confirmed steps above):')
            for k, (t0, label) in enumerate(ph):
                t1 = ph[k + 1][0] if k + 1 < len(ph) else end
                t0c = max(t0, H[0][0])
                hrs = max(t1 - t0c, 0) / 3600
                n = sum(1 for t in ev if t0c <= t < t1)
                rate = f'{n / hrs:.2f}/h' if hrs > 0 else '-'
                print(f'    {label:24s} {time.strftime("%m-%d %H:%M", time.localtime(t0c))}'
                      f' – {time.strftime("%m-%d %H:%M", time.localtime(t1))}'
                      f'  {hrs:5.2f} h  events={n}  rate={rate}')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('cmd', choices=['start', 'stop', 'report', 'mark', 'events', '_sample'])
    ap.add_argument('label', nargs='?', default='')
    ap.add_argument('--at', type=float, default=0.0)
    ap.add_argument('--image', default='llmdrone-sim:latest')
    ap.add_argument('--out', default=os.path.expanduser('~/clockprobe'))
    ap.add_argument('--period', type=float, default=2.0)
    ap.add_argument('--step-ms', type=float, default=50.0)
    a = ap.parse_args()
    if a.cmd == '_sample':
        sample_loop(a.out, a.period)
    else:
        {'start': start, 'stop': stop, 'report': report, 'mark': mark, 'events': events}[a.cmd](a)


if __name__ == '__main__':
    main()
