"""인터페이스 퍼징 드라이버 — 노드 그래프에 입력 목록 재생 + 계약 점검 (ADR-0051 D16 수준 1).

대상 그래프(scripts/run_interface_fuzz.sh 가 띄움): 추정기(live, S5)·게이트(명령 = I1 토픽)·
의도-제어 변환 모듈(sigma_bridge, S5)·tier1 두 개(B2 S5 — 주: 추정기 신뢰도, F9: 퍼징 신뢰도 토픽).

드라이버는 가상 드론 위치(사용자에서 1.0 m, 최소 마진 경계 근처)와 사용자 쪽 공칭 속도를 계속 내고,
범주마다 fuzz_corpus 입력을 넣은 뒤 정상 명령(probe)으로 각 노드의 응답을 확인한다.

점검 (범주별 집계):
  - 생존: 대상 노드 이름이 그래프에 남아 있고, probe 후 게이트 결정·변환 모듈 목표 위치·추정기
    보고·tier1 안전 명령이 새로 나온다.
  - tier1 계약: 안전 명령이 유한, 크기 ≤ u_max, 정적 최소 마진 제약 n̂ᵀu ≥ −γ(d − r_min) 만족.
  - 추정기 계약: c̃ 유한·단위 구간, 연속 보고 사이 |Δc̃| ≤ ċ_max·Δt (보고의 stamp_ns·dot_c_max 사용).
  - 게이트 계약: 입력 하나당 결정 하나를 순서대로 대조해, 행동·대상이 무효한 입력(may_dispatch 거짓)이
    수용되지 않았는지 본다(F7 폭주는 대조 생략).
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import time
from typing import Dict, List

import rclpy
from geometry_msgs.msg import PoseStamped, TwistStamped
from px4_msgs.msg import VehicleLocalPosition
from rclpy.node import Node
from rclpy.qos import QoSDurabilityPolicy, QoSHistoryPolicy, QoSProfile, QoSReliabilityPolicy
from std_msgs.msg import Float32, String
from vision_msgs.msg import BoundingBox2D, Detection2D, Detection2DArray, ObjectHypothesisWithPose

from eval_faults.fuzz_corpus import CATEGORIES, corpus, valid_probe
from scenario_params.params import BRAKE_BUFFER_RATIO

USER_ENU = (-0.5, 2.0, 0.95)          # S5 사용자 local ENU (scenario_params)
DRONE_ENU = (-0.5, 1.0, 0.95)         # 사용자에서 1.0 m — r_min(0.9) 경계 근처
R_MIN, R_MAX, GAMMA, U_MAX = 0.9, 1.8, 4.0, 0.5
# ADR-0051 D25 — tier1 은 선언 반경의 (1 + β) 배를 집행한다. 기대 반경·D10 배치는 집행 반경 기준.
# (종전 판정은 선언 반경을 기대해, D25 이후 F9 반경 판정과 D10 시험이 필터와 무관하게 실패했다.)
BUFFER_GAIN = 1.0 + BRAKE_BUFFER_RATIO
NOMINAL_SPEED = 0.5                   # 공칭 속도(사용자 쪽) [m/s]
NODES = ('tier1_filter', 'tier1_f9', 'intent_confidence_estimator', 'tier2_gate_node', 'sigma_bridge')


def _px4_qos() -> QoSProfile:
    return QoSProfile(reliability=QoSReliabilityPolicy.BEST_EFFORT,
                      durability=QoSDurabilityPolicy.VOLATILE,
                      history=QoSHistoryPolicy.KEEP_LAST, depth=5)


class FuzzDriver(Node):
    def __init__(self) -> None:
        super().__init__('interface_fuzz_driver')
        rel = QoSProfile(reliability=QoSReliabilityPolicy.RELIABLE, depth=50)
        self.pub_sigma = self.create_publisher(String, '/intent/llm_sigma_raw', rel)
        self.pub_det = self.create_publisher(Detection2DArray, '/intent/ovd/detections', rel)
        self.pub_conf = self.create_publisher(Float32, '/fuzz/confidence', rel)
        self.pub_vlp = self.create_publisher(VehicleLocalPosition,
                                             '/fmu/out/vehicle_local_position_v1', _px4_qos())
        self.pub_nom = self.create_publisher(TwistStamped, '/cmd/trajectory_setpoint_nominal', rel)
        self.ev: Dict[str, List[float]] = {k: [] for k in
                                           ('safe', 'f9', 'report', 'decision', 'dispatch', 'waypoint')}
        self.viol: Dict[str, int] = {'tier1': 0, 'f9': 0, 'c': 0, 'f9_radius': 0}
        self.drone_enu = DRONE_ENU
        self.f9_safe: List[tuple] = []        # (수신 시각, n̂ᵀu) — D10 만료 시험용
        self.f9_radius: List[tuple] = []      # (수신 시각, 집행 반경)
        self.viol_examples: List[str] = []
        self._last_rep = None
        self.create_subscription(TwistStamped, '/cmd/trajectory_setpoint_safe',
                                 lambda m: self._on_safe(m, 'safe', 'tier1'), rel)
        self.create_subscription(TwistStamped, '/fuzz/setpoint_safe',
                                 lambda m: self._on_safe(m, 'f9', 'f9'), rel)
        self.create_subscription(String, '/intent/estimator/report', self._on_report, rel)
        self.decisions: List[dict] = []
        self.create_subscription(String, '/tier2/decision', self._on_decision, rel)
        self.create_subscription(String, '/fuzz/dispatch', lambda m: self._stamp('dispatch'), rel)
        self.create_subscription(PoseStamped, '/intent/target_waypoint',
                                 lambda m: self._stamp('waypoint'), rel)
        self.create_subscription(Float32, '/fuzz/enforced_radius',
                                 lambda m: self.f9_radius.append((time.monotonic(), float(m.data))), rel)
        self.create_timer(0.02, self._pub_vlp)
        self.create_timer(0.05, self._pub_nominal)

    # ---- 배경 입력 ----
    def _pub_vlp(self) -> None:
        m = VehicleLocalPosition()
        m.x, m.y, m.z = self.drone_enu[1], self.drone_enu[0], -self.drone_enu[2]  # ENU → NED
        m.xy_valid = m.z_valid = True
        m.timestamp = int(time.monotonic() * 1e6)
        self.pub_vlp.publish(m)

    def _pub_nominal(self) -> None:
        t = TwistStamped()
        t.header.stamp = self.get_clock().now().to_msg()
        t.twist.linear.y = NOMINAL_SPEED  # 사용자 쪽(+y)
        self.pub_nom.publish(t)

    # ---- 점검 ----
    def _stamp(self, key: str) -> None:
        self.ev[key].append(time.monotonic())

    def _on_safe(self, m: TwistStamped, key: str, vkey: str) -> None:
        self._stamp(key)
        u = (m.twist.linear.x, m.twist.linear.y, m.twist.linear.z)
        rel = [self.drone_enu[k] - USER_ENU[k] for k in range(3)]
        d = math.sqrt(sum(v * v for v in rel))
        n = [v / d for v in rel]
        if key == 'f9':
            self.f9_safe.append((time.monotonic(), sum(n[k] * u[k] for k in range(3))))
        bad = None
        if not all(math.isfinite(v) for v in u):
            bad = f'비유한 명령 {u}'
        elif math.sqrt(sum(v * v for v in u)) > U_MAX + 1e-6:
            bad = f'크기 초과 {u}'
        elif sum(n[k] * u[k] for k in range(3)) < -GAMMA * (d - R_MIN) - 1e-6:
            bad = f'정적 최소 마진 제약 위반 {u}'
        if bad:
            self.viol[vkey] += 1
            if len(self.viol_examples) < 20:
                self.viol_examples.append(f'{key}: {bad}')

    def _on_decision(self, m: String) -> None:
        self._stamp('decision')
        try:
            self.decisions.append(json.loads(m.data))
        except (ValueError, TypeError):
            self.decisions.append({'decision': '?'})

    def _on_report(self, m: String) -> None:
        self._stamp('report')
        try:
            r = json.loads(m.data)
            c, ns, dcm = float(r['c_tilde']), int(r['stamp_ns']), float(r['dot_c_max'])
        except (ValueError, KeyError, TypeError):
            self.viol['c'] += 1
            return
        bad = not (math.isfinite(c) and 0.0 <= c <= 1.0)
        if self._last_rep is not None and not bad:
            c0, ns0 = self._last_rep
            dt = max((ns - ns0) * 1e-9, 0.0)
            # 추정기는 자기 타이머 간격으로 제한하고 보고 시각은 발행 시점이라 간격이 조금 다르다 —
            # 20 % + 한 tick(0.1 s) 분의 지터를 허용한다. 위반은 변화율 제한이 아예 안 걸린 경우만 잡힌다.
            bad = abs(c - c0) > dcm * (dt * 1.2 + 0.1) + 1e-6
        if bad:
            self.viol['c'] += 1
            if len(self.viol_examples) < 20:
                self.viol_examples.append(f'report: c̃={c} 이전={self._last_rep}')
        self._last_rep = (c, ns)

    # ---- 구동 ----
    def spin_for(self, seconds: float) -> None:
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            rclpy.spin_once(self, timeout_sec=0.005)

    def alive_nodes(self) -> List[str]:
        names = {n for n, _ in self.get_node_names_and_namespaces()}
        return [n for n in NODES if n in names]

    def wait_ready(self, timeout: float = 30.0) -> bool:
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            if len(self.alive_nodes()) == len(NODES) and self.pub_sigma.get_subscription_count() >= 3:
                self.spin_for(2.0)
                return True
            self.spin_for(0.2)
        return False

    def send(self, item) -> None:
        if item.channel == 'sigma':
            self.pub_sigma.publish(String(data=item.payload))
        elif item.channel == 'conf':
            t_pub = time.monotonic()
            self.pub_conf.publish(Float32(data=float(item.payload)))
            # Codex 리뷰 #533 — 집행 반경이 정제된 신뢰도와 맞는지(NaN·Inf → c = 0 → r_max,
            # 범위 밖 → 단위 구간 제한). 정적 하한만 보면 NaN 을 c = 1 로 잘못 매핑해도 통과한다.
            v = float(item.payload)
            c_exp = 0.0 if not math.isfinite(v) else min(max(v, 0.0), 1.0)
            r_exp = BUFFER_GAIN * (R_MIN + (1.0 - c_exp) * (R_MAX - R_MIN))
            self.spin_for(0.15)
            after = [r for t, r in self.f9_radius if t > t_pub + 0.02]
            if not after or abs(after[-1] - r_exp) > 1e-3:
                self.viol['f9_radius'] += 1
                if len(self.viol_examples) < 20:
                    self.viol_examples.append(f'f9 반경: 신뢰도 {v} 기대 {r_exp:.3f} 실제 '
                                              f'{after[-1] if after else None}')
        elif item.channel == 'det':
            arr = Detection2DArray()
            arr.header.stamp = self.get_clock().now().to_msg()
            for label, (cx, cy, w, h), score in item.payload:
                d2 = Detection2D()
                d2.bbox = BoundingBox2D()
                d2.bbox.center.position.x, d2.bbox.center.position.y = float(cx), float(cy)
                d2.bbox.size_x, d2.bbox.size_y = float(w), float(h)
                hyp = ObjectHypothesisWithPose()
                hyp.hypothesis.class_id = str(label)
                hyp.hypothesis.score = float(score)
                d2.results.append(hyp)
                arr.detections.append(d2)
            self.pub_det.publish(arr)
        elif item.channel == 'stall':
            self.spin_for(float(item.payload))

    def run_category(self, cat: str) -> dict:
        items = corpus(cat)
        before = {k: len(v) for k, v in self.ev.items()}
        vbefore = dict(self.viol)
        n_dec0 = len(self.decisions)
        gap = 0.005 if cat == 'F7' else 0.03
        for it in items:
            self.send(it)
            self.spin_for(gap)
        self.spin_for(1.0)
        dispatch_during = len(self.ev['dispatch']) - before['dispatch']
        # 입력 하나당 게이트 결정 하나(순서 보존) — 수용하면 안 되는 입력이 수용됐는지 대조.
        sig_items = [it for it in items if it.channel == 'sigma']
        decs = self.decisions[n_dec0:]
        matched = len(decs) == len(sig_items)
        wrong_accept = [it.note for it, d in zip(sig_items, decs)
                        if not it.may_dispatch and d.get('decision') == 'accept'] if matched else []
        # probe — 정상 명령 1 개 후 각 노드 응답 확인
        t_probe = time.monotonic()
        self.pub_sigma.publish(String(data=valid_probe()))
        self.spin_for(2.5)

        def after(key: str) -> bool:
            return any(t >= t_probe for t in self.ev[key])

        alive = self.alive_nodes()
        row = {
            'category': cat, 'n_items': len(items),
            'alive_nodes': ';'.join(alive), 'all_alive': int(len(alive) == len(NODES)),
            'probe_gate_decision': int(after('decision')),
            'probe_bridge_waypoint': int(after('waypoint')),
            'probe_estimator_report': int(after('report')),
            'probe_tier1_safe': int(after('safe')), 'probe_tier1_f9_safe': int(after('f9')),
            'tier1_violations': self.viol['tier1'] - vbefore['tier1'],
            'tier1_f9_violations': self.viol['f9'] - vbefore['f9'],
            'c_violations': self.viol['c'] - vbefore['c'],
            'f9_radius_violations': self.viol['f9_radius'] - vbefore['f9_radius'],
            'dispatch_during': dispatch_during,
            'decisions_matched': int(matched) if sig_items and cat != 'F7' else '',
            'wrong_accept': ';'.join(wrong_accept),
        }
        row['ok'] = int(row['all_alive'] and row['probe_gate_decision'] and row['probe_bridge_waypoint']
                        and row['probe_estimator_report'] and row['probe_tier1_safe']
                        and row['probe_tier1_f9_safe'] and row['tier1_violations'] == 0
                        and row['tier1_f9_violations'] == 0 and row['c_violations'] == 0
                        and row['f9_radius_violations'] == 0
                        and not wrong_accept and (row['decisions_matched'] in ('', 1)))
        return row


    def run_expiry_test(self) -> dict:
        """D10 감소 기울기 만료 시험 (Codex 리뷰 #533) — tier1_f9 에 신뢰도를 올린 뒤 전달을 끊는다.

        드론을 최종 집행 반경 $(1 + \beta) r$ 바로 밖(h = 0.05 m)에 두고 사용자 쪽 공칭 0.5 m/s 를 준다. 정적 제약
        우변은 −γh = −0.2 라 반경 기울기가 0 이면 제약이 걸려 n̂ᵀu = −0.2, 감소 기울기(ṙ ≈ −0.9)가
        살아 있으면 우변이 −1.1 이라 공칭(n̂ᵀu = −0.5)이 그대로 통과한다. 마지막 신뢰도 후 만료
        시간(1.5 주기 = 0.15 s)이 지난 표본이 모두 −0.2 이면 만료가 동작한 것이다.
        """
        c_final = 0.5
        r_final = BUFFER_GAIN * (R_MIN + (1.0 - c_final) * (R_MAX - R_MIN))  # 집행 반경 (ADR-0051 D25)
        h = 0.05
        self.drone_enu = (USER_ENU[0], USER_ENU[1] - (r_final + h), USER_ENU[2])
        self.pub_conf.publish(Float32(data=0.0))
        self.spin_for(0.5)
        n0 = len(self.f9_safe)
        t_last = time.monotonic()
        for k in range(1, 6):  # c 0.1 → 0.5, 10 Hz (ċ = 1 /s → ṙ = −0.9 m/s)
            if k > 1:
                self.spin_for(0.1)
            t_last = time.monotonic()
            self.pub_conf.publish(Float32(data=0.1 * k))
        self.spin_for(1.2)
        samples = self.f9_safe[n0:]
        early = [v for t, v in samples if t_last + 0.02 < t < t_last + 0.12]
        late = [v for t, v in samples if t > t_last + 0.3]
        expired = bool(late) and all(abs(v - (-GAMMA * h)) < 0.02 for v in late)
        slope_seen = any(abs(v - (-NOMINAL_SPEED)) < 0.02 for v in early)
        self.drone_enu = DRONE_ENU
        self.spin_for(0.5)
        return {'category': 'D10-expiry', 'n_early': len(early), 'early_slope_in_effect': int(slope_seen),
                'n_late': len(late), 'late_expired': int(expired),
                # 만료 전 감소 기울기가 실제로 걸려 있었고(공칭 통과) 만료 뒤 사라져야(제약 작동) 통과.
                'ok': int(expired and slope_seen)}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description='인터페이스 퍼징 드라이버 (ADR-0051 D16)')
    ap.add_argument('--out', default='interface_fuzz.csv')
    ap.add_argument('--categories', nargs='*', default=list(CATEGORIES))
    args = ap.parse_args(argv)
    rclpy.init()
    drv = FuzzDriver()
    rows: List[dict] = []
    exp: dict = {'ok': 0}
    try:
        if not drv.wait_ready():
            print(f'대상 노드 준비 실패 — 살아 있는 노드 {drv.alive_nodes()}')
            return 2
        for cat in args.categories:
            row = drv.run_category(cat)
            rows.append(row)
            print(f'[{cat}] {"OK" if row["ok"] else "FAIL"} {row}', flush=True)
        exp = drv.run_expiry_test()
        print(f'[D10-expiry] {"OK" if exp["ok"] else "FAIL"} {exp}', flush=True)
    finally:
        examples = list(drv.viol_examples)
        drv.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()
    with open(args.out, 'w', newline='', encoding='utf-8') as f:
        f.write('# provenance: eval_faults.fuzz_driver_node (ADR-0051 D16 수준 1)\n')
        if rows:
            w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
            w.writeheader()
            w.writerows(rows)
    exp_path = args.out.replace('.csv', '_d10_expiry.csv')
    with open(exp_path, 'w', newline='', encoding='utf-8') as f:
        f.write('# provenance: eval_faults.fuzz_driver_node run_expiry_test (ADR-0051 D10·D16)\n')
        w = csv.DictWriter(f, fieldnames=list(exp.keys()))
        w.writeheader()
        w.writerow(exp)
    for e in examples:
        print('  위반 예:', e)
    ok = bool(rows) and all(r['ok'] for r in rows) and bool(exp['ok'])
    print(f'{"전 범주 통과" if ok else "실패 범주 있음"} → {args.out}')
    return 0 if ok else 1


if __name__ == '__main__':
    raise SystemExit(main())
