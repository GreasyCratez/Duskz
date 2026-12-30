"""ctypes access to the engine; builds tests/shim.cpp into build/tmp/shim.dll."""
import ctypes as C
import os
import subprocess
import sys
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import spec  # noqa: E402

SR = 48000
spec.write()
SDK = ROOT.parents[1]
ZIG = SDK / ".sdk-tools/zigenv/Lib/site-packages/ziglang/zig.exe"
TMP = ROOT / "build/tmp"
TMP.mkdir(parents=True, exist_ok=True)
env = dict(os.environ, TMP=str(TMP), TEMP=str(TMP), ZIG_LOCAL_CACHE_DIR="F:/mpc-tmp/zig-local", ZIG_GLOBAL_CACHE_DIR="F:/mpc-tmp/zig-global")
subprocess.run([str(ZIG), "c++", "-O2", "-std=c++17", "-shared", "-I", str(SDK / "framework"), "-o", str(TMP / "shim.dll"),
                str(ROOT / "tests/shim.cpp")], check=True, env=env)
lib = C.CDLL(str(TMP / "shim.dll"))
lib.dz_new.restype = C.c_void_p
lib.dz_new.argtypes = [C.c_double]
for n, a, r in (("del", [], None), ("set", [C.c_int, C.c_float], None), ("get", [C.c_int], C.c_float), ("on", [C.c_int, C.c_float], None),
                ("off", [C.c_int], None), ("ctl", [C.c_int, C.c_float], None), ("run", [C.c_void_p, C.c_void_p, C.c_int], None),
                ("len", [C.c_int], C.c_int), ("free", [], C.c_float), ("read", [C.c_int, C.c_void_p, C.c_int], None),
                ("load", [C.c_int, C.c_void_p, C.c_int], None), ("loopplay", [C.c_void_p, C.c_int, C.c_float, C.c_float, C.c_float, C.c_float], None)):
    f = getattr(lib, "dz_" + n)
    f.argtypes = [C.c_void_p] + a
    f.restype = r


class Syn:
    def __init__(self, program=0, sr=SR, **kw):
        self.sr = sr
        self.h = lib.dz_new(sr)
        if isinstance(program, str):
            program = [n for n, _ in spec.PROGRAMS].index(program)
        for k, v in spec.PROGRAMS[program][1].items():
            lib.dz_set(self.h, spec.IDS.index(k), v)
        self.set(**kw)

    def __del__(self):
        lib.dz_del(self.h)

    def set(self, **kw):
        for k, v in kw.items():
            if isinstance(v, str):
                v = spec.PARAMS[spec.IDS.index(k)][6]["choices"].index(v)
            lib.dz_set(self.h, spec.IDS.index(k), v)

    def get(self, k):
        return lib.dz_get(self.h, spec.IDS.index(k))

    def on(self, n, vel=0.8):
        lib.dz_on(self.h, n, vel)

    def off(self, n):
        lib.dz_off(self.h, n)

    def wheel(self, v): lib.dz_ctl(self.h, 0, v)
    def press(self, v): lib.dz_ctl(self.h, 1, v)
    def bend(self, v): lib.dz_ctl(self.h, 2, v)
    def pedal(self, v): lib.dz_ctl(self.h, 3, v)
    def panic(self): lib.dz_ctl(self.h, 4, 0)

    def run(self, seconds, block=128):
        n = int(seconds * self.sr)
        l, r = np.zeros(n, np.float32), np.zeros(n, np.float32)
        for i in range(0, n, block):
            m = min(block, n - i)
            lib.dz_run(self.h, l[i:].ctypes.data, r[i:].ctypes.data, m)
        return l.astype(float), r.astype(float)

    def length(self, s=0):
        return lib.dz_len(self.h, s) / self.sr

    def splice(self, s=0):
        out = np.zeros(lib.dz_len(self.h, s), np.float32)
        lib.dz_read(self.h, s, out.ctypes.data, len(out))
        return out.astype(float)

    def load(self, x, s=0):
        x = np.asarray(x, np.float32)
        lib.dz_load(self.h, s, x.ctypes.data, len(x))

    def loopplay(self, seconds, speed=1.0, start=0.0, end=1.0, travel=0.0):
        out = np.zeros(int(seconds * self.sr), np.float32)
        lib.dz_loopplay(self.h, out.ctypes.data, len(out), speed, start, end, travel)
        return out.astype(float)


def db(x):
    return 20 * np.log10(np.abs(x) + 1e-12)


def rms(x):
    return 10 * np.log10(np.mean(np.asarray(x) ** 2) + 1e-20)


def spectrum(x, sr=SR):
    w = np.blackman(len(x))
    a = np.abs(np.fft.rfft(x * w)) / (w.sum() / 2)
    return np.fft.rfftfreq(len(x), 1 / sr), a


def peak_hz(x, sr=SR):
    f, a = spectrum(x, sr)
    k = int(np.argmax(a[1:]) + 1)
    y0, y1, y2 = np.log(a[k - 1:k + 2] + 1e-20)
    return (k + 0.5 * (y0 - y2) / (y0 - 2 * y1 + y2)) * sr / len(x)
