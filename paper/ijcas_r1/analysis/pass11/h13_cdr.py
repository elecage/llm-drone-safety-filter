# -*- coding: utf-8 -*-
"""H13 분석용 최소 CDR 디코더 (rosbag2 sqlite .db3 직접 읽기, ROS 불필요).

대상 토픽: 참값 자세(PoseStamped), 중계 시각(PointStamped), PX4 위치(VehicleLocalPosition v1 — 앞쪽 필드만),
안전 명령(TwistStamped), 시계(Clock), 신뢰도(Float32), 티어1 반경(Float32), 티어1 활성(Bool).
시간 기준: bag 기록 시각(t, 컨테이너 벽시계 ns). 메시지 머리표는 그대로 둔다.
"""
import sqlite3
import struct


class Rd:
    def __init__(self, data: bytes):
        self.b = data
        self.le = (data[1] & 1) == 1  # CDR encapsulation: 0x0001 = LE
        self.o = 4                    # payload origin after 4-byte encapsulation header

    def _al(self, n):
        rel = self.o - 4
        pad = (-rel) % n
        self.o += pad

    def _unpack(self, fmt, n):
        self._al(n)
        v = struct.unpack(('<' if self.le else '>') + fmt, self.b[self.o:self.o + n])[0]
        self.o += n
        return v

    def i32(self): return self._unpack('i', 4)
    def u32(self): return self._unpack('I', 4)
    def u64(self): return self._unpack('Q', 8)
    def f32(self): return self._unpack('f', 4)
    def f64(self): return self._unpack('d', 8)
    def u8(self): return self._unpack('B', 1)
    def boo(self): return self._unpack('B', 1) != 0
    def string(self):
        n = self.u32()
        s = self.b[self.o:self.o + n - 1].decode('utf-8', 'replace')
        self.o += n
        return s


def header(r):
    sec = r.i32()
    nsec = r.u32()
    r.string()
    return sec + nsec * 1e-9


def pose_stamped(data):
    r = Rd(data)
    st = header(r)
    p = (r.f64(), r.f64(), r.f64())
    q = (r.f64(), r.f64(), r.f64(), r.f64())
    return st, p, q


def point_stamped(data):
    r = Rd(data)
    st = header(r)
    return st, r.f64(), r.f64(), r.f64()


def twist_stamped(data):
    r = Rd(data)
    st = header(r)
    lin = (r.f64(), r.f64(), r.f64())
    ang = (r.f64(), r.f64(), r.f64())
    return st, lin, ang


def clock(data):
    r = Rd(data)
    return r.i32() + r.u32() * 1e-9


def f32msg(data):
    r = Rd(data)
    return r.f32()


def boolmsg(data):
    return Rd(data).boo()


def vlp(data):
    """VehicleLocalPosition v1 (앞쪽 필드). 반환: dict."""
    r = Rd(data)
    d = {}
    r.u32()  # MESSAGE_VERSION 아님 — 실제 구조체는 uint32 필드 없음; 아래에서 재정렬
    return d


def vlp_fields(data):
    r = Rd(data)
    d = {}
    d['timestamp'] = r.u64()
    d['timestamp_sample'] = r.u64()
    d['xy_valid'] = r.boo()
    d['z_valid'] = r.boo()
    d['v_xy_valid'] = r.boo()
    d['v_z_valid'] = r.boo()
    d['x'] = r.f32()
    d['y'] = r.f32()
    d['z'] = r.f32()
    d['delta_xy'] = (r.f32(), r.f32())
    d['xy_reset_counter'] = r.u8()
    d['delta_z'] = r.f32()
    d['z_reset_counter'] = r.u8()
    d['vx'] = r.f32()
    d['vy'] = r.f32()
    d['vz'] = r.f32()
    return d


def read_topic(db, topic_name):
    """토픽의 (bag 시각 s, 원시 bytes) 목록 (시간순)."""
    c = sqlite3.connect(db)
    tid = c.execute('select id from topics where name=?', (topic_name,)).fetchone()
    if tid is None:
        c.close()
        return []
    rows = c.execute('select timestamp, data from messages where topic_id=? order by timestamp', (tid[0],)).fetchall()
    c.close()
    return [(t * 1e-9, bytes(d)) for t, d in rows]
