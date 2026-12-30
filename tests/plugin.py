"""Drives the built native library as a host would: buttons, reports, status text, tempo, state. python tests/plugin.py"""
import ctypes as C
import sys
from pathlib import Path
import numpy as np

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root / "tools"))
import spec  # noqa: E402

SR, B = 48000, 128
ID = spec.IDS.index


class AE(C.Structure):
    pass


DISP = C.CFUNCTYPE(C.c_ssize_t, C.POINTER(AE), C.c_int32, C.c_int32, C.c_ssize_t, C.c_void_p, C.c_float)
PROC = C.CFUNCTYPE(None, C.POINTER(AE), C.c_void_p, C.c_void_p, C.c_int32)
SETP = C.CFUNCTYPE(None, C.POINTER(AE), C.c_int32, C.c_float)
GETP = C.CFUNCTYPE(C.c_float, C.POINTER(AE), C.c_int32)
AE._fields_ = [("magic", C.c_int32), ("dispatcher", DISP), ("process", C.c_void_p), ("setParameter", SETP), ("getParameter", GETP),
               ("numPrograms", C.c_int32), ("numParams", C.c_int32), ("numInputs", C.c_int32), ("numOutputs", C.c_int32),
               ("flags", C.c_int32), ("r1", C.c_ssize_t), ("r2", C.c_ssize_t), ("initialDelay", C.c_int32), ("a", C.c_int32),
               ("b", C.c_int32), ("c", C.c_float), ("object", C.c_void_p), ("user", C.c_void_p), ("uid", C.c_int32),
               ("version", C.c_int32), ("processReplacing", PROC)]


class TimeInfo(C.Structure):
    _fields_ = [("samplePos", C.c_double), ("sampleRate", C.c_double), ("nano", C.c_double), ("ppq", C.c_double), ("tempo", C.c_double),
                ("bar", C.c_double), ("cs", C.c_double), ("ce", C.c_double), ("num", C.c_int32), ("den", C.c_int32),
                ("smpte", C.c_int32), ("rate", C.c_int32), ("clock", C.c_int32), ("flags", C.c_int32)]


class Midi(C.Structure):
    _fields_ = [("type", C.c_int32), ("size", C.c_int32), ("delta", C.c_int32), ("flags", C.c_int32), ("len", C.c_int32),
                ("off", C.c_int32), ("data", C.c_ubyte * 4), ("detune", C.c_byte), ("vel", C.c_byte), ("r1", C.c_byte), ("r2", C.c_byte)]


class Events(C.Structure):
    _fields_ = [("n", C.c_int32), ("reserved", C.c_ssize_t), ("events", C.c_void_p * 8)]


HOST = C.CFUNCTYPE(C.c_ssize_t, C.c_void_p, C.c_int32, C.c_int32, C.c_ssize_t, C.c_void_p, C.c_float)
FAILS = []


def check(ok, text):
    print(("ok   " if ok else "FAIL ") + text)
    if not ok:
        FAILS.append(text)


class Plug:
    def __init__(self, tempo=120.0):
        self.reports = []
        self.ti = TimeInfo(sampleRate=SR, tempo=tempo, num=4, den=4, flags=(1 << 1) | (1 << 9) | (1 << 10))

        def host(e, op, index, value, ptr, opt):
            if op == 1:
                return 2400
            if op == 0:
                self.reports.append(index)
            if op == 7:
                return C.addressof(self.ti)
            return 0

        self.cb = HOST(host)
        lib = C.CDLL(str(root / "build/native/duskz.dll"))
        lib.VSTPluginMain.restype = C.POINTER(AE)
        lib.VSTPluginMain.argtypes = [HOST]
        self.e = lib.VSTPluginMain(self.cb)
        self.a = self.e.contents
        self.d(0)
        self.d(10, opt=SR)
        self.d(11, value=B)
        self.d(12, value=1)

    def d(self, op, index=0, value=0, ptr=None, opt=0.0):
        return self.a.dispatcher(self.e, op, index, value, ptr, opt)

    def set(self, k, plain):
        p = spec.PARAMS[ID(k)]
        lo, hi = p[3], p[4]
        v = np.log(plain / lo) / np.log(hi / lo) if p[2] == "log" else (plain - lo) / (hi - lo)
        self.a.setParameter(self.e, ID(k), float(v))

    def get(self, k):
        return self.a.getParameter(self.e, ID(k))

    def text(self, k):
        b = C.create_string_buffer(256)
        self.d(7, index=ID(k), ptr=C.cast(b, C.c_void_p))
        return b.value.decode()

    def midi(self, *msgs):
        self.ms = [Midi(type=1, size=C.sizeof(Midi), data=(C.c_ubyte * 4)(*m, 0)) for m in msgs]
        ev = Events(n=len(msgs))
        for i, m in enumerate(self.ms):
            ev.events[i] = C.addressof(m)
        self.ev = ev
        self.d(25, ptr=C.addressof(ev))

    def run(self, seconds):
        out = []
        l, r = (C.c_float * B)(), (C.c_float * B)()
        chans = (C.c_void_p * 2)(C.addressof(l), C.addressof(r))
        for _ in range(max(1, int(seconds * SR / B))):
            self.a.processReplacing(self.e, chans, chans, B)
            out.append(np.array(l))
        return np.concatenate(out).astype(float)


p = Plug()
check(np.abs(p.run(0.5)).max() == 0, "silent after loading")
p.midi((0x90, 57, 100))
check(np.abs(p.run(0.5)).max() > 0.02, "note on sounds")
p.reports.clear()
p.set("rec", 1)
p.run(1.0)
check(p.text("status").startswith("REC splice 1"), "status while recording: %r" % p.text("status"))
p.set("rec", 0)
p.run(0.2)
check(p.text("status").startswith("Splice 1: 1.0 s") and ID("status") in p.reports, "status after recording: %r, reported" % p.text("status"))
p.set("clear_splice", 1)
p.reports.clear()
p.run(0.1)
check(p.get("clear_splice") == 0 and ID("clear_splice") in p.reports and p.text("status") == "No loop yet", "Clear splice acts, springs back, tells the host")
p.set("rec", 1); p.run(0.5); p.set("rec", 0); p.run(0.1)
p.reports.clear()
p.midi((0xB0, 123, 0))
x = p.run(0.5)
check(p.get("loop_play") == 0 and ID("loop_play") in p.reports and np.abs(x[SR // 10:]).max() < 1e-5, "all-notes-off: silent, PLAY goes off on screen")
# splice 2 after splice 1: Scroll follows
p.set("loop_play", 1)
p.midi((0x90, 60, 100)); p.run(0.1)
p.set("rec", 1); p.run(0.5); p.set("rec", 0); p.run(0.1)
check(p.text("scroll") == "2", "a second recording is splice 2 and Scroll follows (%s)" % p.text("scroll"))
# state: a saved Record button does not record on load
p.set("rec", 1); p.run(0.1)
ptr = C.c_void_p()
n = p.d(23, ptr=C.cast(C.byref(ptr), C.c_void_p))
blob = C.string_at(ptr, n)
q = Plug()
buf = C.create_string_buffer(blob, n)
q.d(24, value=n, ptr=C.cast(buf, C.c_void_p))
q.run(0.5)
check(q.text("status") == "No loop yet" and np.abs(q.run(0.5)).max() == 0, "loading a state saved mid-recording: no recording, silent")
# program change while recording ends the take and keeps it
p.set("rec", 1); p.run(0.3)
p.d(2, value=3); p.run(0.3)
check(p.get("rec") == 0 and p.text("status").startswith("Splice"), "program change ends a take and keeps the loops (%s)" % p.text("status"))
# touch strips: tap holds, tap again stops, only one lit, never droning after a load
s = Plug()
for k, v in (("echo_mix", 0), ("space_mix", 0), ("release", 30)):
    s.set(k, v)
s.run(0.1)
s.set("strip1", 1)
check(np.abs(s.run(0.5)).max() > 0.02, "tapping a strip sounds a note")
s.reports.clear()
s.set("strip5", 1); s.run(0.3)
check(s.get("strip1") == 0 and s.get("strip5") == 1 and ID("strip1") in s.reports, "a second strip takes over, the first goes dark")
s.set("strip5", 0); s.run(0.5)
check(np.abs(s.run(0.3)).max() < 1e-4, "tapping the lit strip again stops it")
s.set("strip3", 1); s.run(0.2)
s.midi((0xB0, 123, 0)); s.run(0.3)
check(s.get("strip3") == 0 and np.abs(s.run(0.3)).max() < 1e-4, "all-notes-off darkens the strips")
s.set("strip2", 1); s.run(0.2)
ptr = C.c_void_p()
n = s.d(23, ptr=C.cast(C.byref(ptr), C.c_void_p))
buf = C.create_string_buffer(C.string_at(ptr, n), n)
r = Plug()
r.d(24, value=n, ptr=C.cast(buf, C.c_void_p))
r.run(0.3)
check(np.abs(r.run(0.3)).max() == 0, "a saved lit strip loads silent")
r.midi((0x90, 60, 100)); r.run(0.1)
check(r.get("strip2") == 0, "the first key darkens it")
# tempo: stac 1/8 at 90 and 180 bpm
counts = []
for bpm in (90, 180):
    t = Plug(bpm)
    for k, v in (("stac", 1), ("stac_sync", 5), ("cycle", 30), ("echo_mix", 0), ("space_mix", 0)):
        t.set(k, v)
    t.midi((0x90, 60, 100))
    x = t.run(4.0)
    env = np.array([np.abs(x[i:i + 240]).max() for i in range(0, len(x) - 240, 240)])
    counts.append(int(np.sum((env[1:] > 0.4 * env.max()) & (env[:-1] <= 0.4 * env.max()))))
check(11 <= counts[0] <= 13 and 23 <= counts[1] <= 25, "Stac follows the MPC tempo: %s in 4 s at 90 / 180 bpm" % counts)
print("FAILS: %d" % len(FAILS))
sys.exit(1 if FAILS else 0)
