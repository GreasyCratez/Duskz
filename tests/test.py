"""Duskz engine measurements. python tests/test.py"""
import sys
import time
import numpy as np
from lib import SR, Syn, spec, db, rms, spectrum, peak_hz

FAILS = []


def check(ok, text):
    print(("ok   " if ok else "FAIL ") + text)
    if not ok:
        FAILS.append(text)


DRY = dict(echo_mix=0, space_mix=0, flux=0, edge=0, velocity=0, attack=2)
cents = lambda a, b: 1200 * np.log2(a / b)

# ---- silent after load, plain key, release, all-notes-off ----------------------------------------------------------------
s = Syn()
l, r = s.run(1.0)
check(np.max(np.abs(l)) == 0, "silent after loading")
for k, (name, _) in enumerate(spec.PROGRAMS):
    s = Syn(k, swell=1)
    if np.max(np.abs(s.run(0.3)[0])) > 1e-4:
        check(False, "program %s sounds with no key and Swell on" % name)
s = Syn()
s.on(60)
l, _ = s.run(1.0)
check(rms(l[SR // 2:]) > -35, "a plain key with no pressure sounds (%.1f dB)" % rms(l[SR // 2:]))
s.off(60)
l, _ = s.run(8.0)
check(rms(l[-SR:]) < -80, "key up: dies away (last second %.1f dB)" % rms(l[-SR:]))
s = Syn(swell=1)
s.on(60); s.run(0.3); s.off(60)
l, _ = s.run(3.0)
check(rms(l[-SR:]) > -35, "Swell pad holds the note")
s.set(swell=0)
l, _ = s.run(6.0)
check(rms(l[-SR:]) < -75, "Swell pad off releases")
s = Syn()
s.pedal(1); s.on(60); s.run(0.2); s.off(60)
l, _ = s.run(2.0)
check(rms(l[-SR // 2:]) > -35, "sustain pedal holds")
s.pedal(0)
check(rms(s.run(6.0)[0][-SR:]) < -75, "pedal up releases")
s = Syn("Howl Line", swell=1)
s.on(60); s.run(3.0); s.panic()
l, r = s.run(0.5)
l2, _ = s.run(5.0)
check(np.max(np.abs(l[int(0.05 * SR):])) < 1e-5 and np.max(np.abs(l2)) < 1e-5, "all-notes-off ends note, hold pad and self-oscillating echo")

# ---- tuning and keys -------------------------------------------------------------------------------------------------
worst = 0
for key in (24, 36, 48, 60, 69, 81, 93):
    s = Syn(**DRY)
    s.on(key); s.run(0.2)
    l, _ = s.run(1.0)
    worst = max(worst, abs(cents(peak_hz(l), 440 * 2 ** ((key - 69) / 12))))
check(worst < 3, "tuning, C1 to A6: within %.2f cents" % worst)
for scale, root, want in (("Chromatic", "C", [60, 61, 62, 63]), ("Major", "C", [60, 62, 64, 65]), ("Min Pent", "A", [69, 72, 74, 76]),
                          ("In-Sen", "C", [60, 61, 65, 67, 70, 72])):
    got = []
    for d in range(len(want)):
        s = Syn(scale=scale, root=root, **DRY)
        s.on(60 + d); s.run(0.1)
        l, _ = s.run(0.5)
        got.append(int(round(69 + 12 * np.log2(peak_hz(l) / 440))))
    check(got == want, "%s on %s: keys 60.. give %s" % (scale, root, got))
for v, semis in ((36, 36), (-36, -36), (12, 12)):
    s = Syn(index=v, **DRY)
    s.on(60); s.run(0.1)
    l, _ = s.run(0.5)
    check(abs(cents(peak_hz(l), 261.626 * 2 ** (semis / 12))) < 5, "Index %d = %+d semitones (chromatic)" % (v, semis))
s = Syn(bend=2, **DRY)
s.on(69); s.bend(1.0); s.run(0.1)
check(abs(cents(peak_hz(s.run(0.5)[0]), 493.88)) < 4, "pitch bend +2")

# ---- FM, Edge, Drive --------------------------------------------------------------------------------------------------
s = Syn(**{**DRY, "flux": 60, "orbit": 30}); s.on(57); s.run(0.2)
f, a = spectrum(s.run(1.0)[0])
check(a[np.argmin(abs(f - 440))] > 0.02, "Flux makes partials (second harmonic %.1f dB)" % db(a[np.argmin(abs(f - 440))]))


def alias(x, f0, sr=SR):
    """strongest line that is no multiple of f0, below 18 kHz, relative to the strongest line"""
    f, a = spectrum(x, sr)
    d = np.abs(f - np.round(f / f0) * f0)
    bad = a[(d > 8) & (f > 30) & (f < 18000)]
    return db(bad.max() / a.max())


for label, kw, limit in (("index 10 (Flux 100 + Drive), ratio 1, C6", dict(flux=100, orbit=25, drive=1, drive_amt=100), -40),
                         ("index 5, ratio 7, C6", dict(flux=100, orbit=83), -50), ("square, C6", dict(edge=100), -45),
                         ("square + full drive, C7", dict(edge=100, drive=1, drive_amt=100), -38)):
    note = 96 if "C7" in label else 84
    s = Syn(**{**DRY, **kw}); s.on(note); s.run(0.3)
    v = alias(s.run(1.0)[0], 440 * 2 ** ((note - 69) / 12))
    check(v < limit, "aliasing %s: %.1f dB (limit %d)" % (label, v, limit))
s = Syn(**{**DRY, "drive": 1, "drive_amt": 100}); s.on(48); s.run(0.2)
d = s.run(1.0)[0]
s = Syn(**DRY); s.on(48); s.run(0.2)
c = s.run(1.0)[0]
check(-6 < rms(d) - rms(c) < 8, "Drive level step %+.1f dB" % (rms(d) - rms(c)))
check(abs(np.mean(d)) < 0.005, "no DC from the lopsided stages")
s = Syn(**{**DRY, "orbit": 0, "flux": 100}); s.on(60); s.run(0.1)
f, a = spectrum(s.run(1.0)[0])
check(db(a[np.argmin(abs(f - 523.25))] / a.max()) < -60, "Orbit at zero: FM off")

# ---- articulation -----------------------------------------------------------------------------------------------------
s = Syn(stac=1, stac_rate=5, cycle=60, **DRY); s.on(60); s.run(0.5)
l = s.run(2.0)[0]
env = np.array([np.abs(l[i:i + 480]).max() for i in range(0, len(l) - 480, 480)])
starts = np.sum((env[1:] > 0.5 * env.max()) & (env[:-1] <= 0.5 * env.max()))
check(9 <= starts <= 11 and env.min() < 0.05 * env.max(), "Stac repeats at 5 Hz (%d in 2 s)" % starts)


def count(s):
    s.run(0.5)
    l = s.run(2.0)[0]
    env = np.array([np.abs(l[i:i + 240]).max() for i in range(0, len(l) - 240, 240)])
    return np.sum((env[1:] > 0.4 * env.max()) & (env[:-1] <= 0.4 * env.max()))


s = Syn(stac=1, stac_rate=5, cycle=40, **DRY); s.on(60); s.press(0.5)
n = count(s)
check(n >= 18, "pressure speeds Stac up (%d in 2 s at 5 Hz + half pressure)" % n)
s = Syn(stac=1, stac_sync="1/8", cycle=40, **DRY); s.on(60)
n = count(s)
check(7 <= n <= 9, "Stac sync 1/8 at 120 bpm (%d in 2 s)" % n)
a_ = Syn(**{**DRY, "velocity": 100}); a_.on(60, 0.25)
soft = rms(a_.run(0.5)[0][SR // 4:])
a_.press(1.0)
hard = rms(a_.run(0.5)[0][SR // 4:])
check(hard - soft > 8, "level follows velocity, then pressure (%+.1f dB)" % (hard - soft))
s = Syn(invert=1, drift=100, **{**DRY, "flux": 30}); s.on(60)
segs = [s.run(1.5)[0] for _ in range(6)]
cs = [np.sum(f * a) / np.sum(a) for f, a in (spectrum(x) for x in segs)]
check(np.std(cs) > 30, "Invert: the sound drifts (centroid %s Hz)" % [int(c) for c in cs])
s.set(invert=0); s.run(0.3)
a_, b_ = Syn(**{**DRY, "flux": 30}), s
a_.on(60); a_.run(1.0)
ca = [np.sum(f * a) / np.sum(a) for f, a in (spectrum(x.run(1.0)[0]) for x in (a_, b_))]
check(abs(ca[0] - ca[1]) < 0.03 * ca[0], "Invert off snaps back (%.0f / %.0f Hz)" % tuple(ca))


# ---- clicks: every control moved while sounding ------------------------------------------------------------------------
def click(x):
    """largest second difference, against the same signal's usual one"""
    d = np.abs(np.diff(x, 2))
    return d.max() / (np.percentile(d, 99.9) + 1e-9)


for k, v0, v1 in (("swell", 0, 1), ("stac", 0, 1), ("drive", 0, 1), ("invert", 0, 1), ("echo_mix", 0, 100), ("space_mix", 0, 100),
                  ("volume", 30, 90), ("width", 0, 200), ("edge", 0, 50), ("flux", 0, 50), ("routing", 0, 1)):
    s = Syn(**{**DRY, k: v0}); s.on(48); s.run(0.6)
    pre = s.run(0.2)[0]
    s.set(**{k: v1}); mid = s.run(0.3)[0]
    post = s.run(0.2)[0]
    ref = max(np.abs(np.diff(pre, 2)).max(), np.abs(np.diff(post, 2)).max(), 1e-4)
    j = np.abs(np.diff(np.concatenate([pre, mid]), 2)).max() / ref
    check(j < 3, "no click: %s %g -> %g (%.2f x)" % (k, v0, v1, j))

# ---- looper --------------------------------------------------------------------------------------------------------------
s = Syn(**DRY)
s.on(57); s.run(0.2); s.set(rec=1); s.run(2.0); s.set(rec=0); s.run(0.05); s.off(57)
check(abs(s.length(0) - 2.0) < 0.01, "Record makes a splice of %.2f s" % s.length(0))
l = s.run(8.0)[0]
check(rms(l[-SR:]) > -30, "the loop keeps playing with the keys up (%.1f dB)" % rms(l[-SR:]))
d = np.abs(np.diff(l[SR:], 2))
check(d.max() < 2.5 * np.percentile(d, 99), "loop seam: no click (%.2f x)" % (d.max() / np.percentile(d, 99)))
w = 480
env = np.array([rms(l[i:i + w]) for i in range(SR, len(l) - w, w)])
check(env.min() > np.median(env) - 7, "seam dip %.1f dB at worst (cross-fade of one tone out of phase)" % (np.median(env) - env.min()))
s.set(loop_play=0)
check(rms(s.run(7.0)[0][-SR:]) < -75, "Stop ends the loop")
s.set(loop_play=1)
check(rms(s.run(1.0)[0][-SR // 2:]) > -30, "Play starts it again")
s.panic()
check(np.abs(s.run(1.0)[0][SR // 10:]).max() < 1e-5 and s.get("loop_play") == 0, "all-notes-off stops the loop")

t = np.arange(SR * 2) / SR
tone = 0.4 * np.sin(2 * np.pi * 330 * t) + 0.2 * np.sin(2 * np.pi * 1234.5 * t)
for k, label, moves in ((0, "Speed", [dict(speed=1.0), dict(speed=2.0), dict(speed=0.5)]),
                        (1, "Start / End", [dict(), dict(start=0.2, end=0.9), dict(start=0.5, end=0.55), dict(start=0, end=1)]),
                        (2, "Travel left", [dict(travel=-1.0, end=0.4)] * 6), (3, "Travel right", [dict(travel=1.0, end=0.4)] * 6)):
    s = Syn(); s.load(tone)
    out = np.concatenate([s.loopplay(1.7, **m) for m in moves])
    d = np.abs(np.diff(out[SR // 10:], 2))
    check(d.max() < 2.2 * np.percentile(d, 99.5), "looper %s: no click (%.2f x), level %.1f dB" % (label, d.max() / np.percentile(d, 99.5), rms(out)))
for st in (12, 7, -12):
    s = Syn(); s.load(tone)
    x = s.loopplay(1.5, speed=2 ** (st / 12))[SR // 2:SR // 2 + 32768]
    check(abs(cents(peak_hz(x), 330 * 2 ** (st / 12))) < 6, "Speed %+d semitones" % st)
# faster than recorded: nothing may fold back. A tone above half the new Nyquist must vanish.
for st in (3, 7, 12):
    r_ = 2 ** (st / 12)
    worst = -200
    for hz in (SR / 2 / r_ + 1500, SR / 2 / r_ + 4000, 21000):
        if hz > 23000:
            continue
        s = Syn(); s.load(0.7 * np.sin(2 * np.pi * hz * np.arange(SR * 4) / SR))
        x = s.loopplay(1.0, speed=r_)[SR // 4:SR // 4 + 16384]
        worst = max(worst, rms(x) - rms(np.sin(np.arange(100000)) * 0.7))
    check(worst < -50, "Speed +%d: folding content %.1f dB" % (st, worst))
# 20 overdubs
s = Syn(**{**DRY, "edge": 100, "drive": 1, "drive_amt": 100, "velocity": 0})
s.on(36); s.run(0.1); s.set(rec=1); s.run(0.5); s.set(rec=0); s.set(overdub=1)
levels = []
for n in range(20):
    s.run(0.5)
    levels.append(np.abs(s.splice(0)).max())
l = s.run(1.0)[0]
check(max(levels) < 1.45 and np.isfinite(l).all() and np.abs(l).max() <= 0.99, "20 overdubs: splice peak %.2f then %.2f, out %.2f" % (levels[0], levels[-1], np.abs(l).max()))
s = Syn(**DRY)
s.on(57); s.run(0.1); s.set(rec=1); s.run(1.0); s.set(rec=0); s.off(57); s.run(0.5)
s.set(overdub=1); s.on(64); l = s.run(1.0)[0]; s.set(overdub=0); s.off(64); s.run(1.0)
f, a = spectrum(s.run(1.0)[0])
check(a[np.argmin(abs(f - 329.6))] > 0.01 and a[np.argmin(abs(f - 220))] > 0.01, "Overdub adds a layer")
# overdub, then move the window and the speed: the stored layer has no step in it
s = Syn(**DRY); s.on(57); s.run(0.1); s.set(rec=1); s.run(2.0); s.set(rec=0); s.off(57); s.run(0.3)
s.set(overdub=1); s.on(64); s.run(5.0); s.set(overdub=0); s.off(64); s.run(1.0)
x = s.run(6.0)[0]
d = np.abs(np.diff(x, 3))
step = np.abs(np.diff(s.splice(), 3)).max()
check(d.max() < 0.004 and step < 0.03, "looped overdub: no step at the seam (played %.4f, stored %.3f)" % (d.max(), step))
s = Syn(glide=80, swell=0, **DRY); s.on(48); s.run(0.2); s.on(72); x = s.run(0.1)[0]
check(150 < peak_hz(x) < 500, "Glide slides between notes (%.0f Hz half way)" % peak_hz(x))
for st in (-12, -5, 7):
    s = Syn(**DRY); s.load(0.4 * np.sin(2 * np.pi * 220 * np.arange(SR * 2) / SR)); s.set(speed=st, overdub=1); s.run(0.5)
    x = s.run(4.0)[0]
    d = np.abs(np.diff(x, 3))
    check(d.max() < 0.004, "overdubbing at speed %+d: what plays stays smooth (%.4f)" % (st, d.max()))
# Blend
s = Syn(**DRY); s.load(tone); s.set(blend=0)
check(np.abs(s.run(1.0)[0]).max() < 1e-3, "Blend 0: input only")
s.on(60)
x0 = s.run(1.0)[0]
s.set(blend=100); s.run(0.1)
f, a = spectrum(s.run(1.0)[0])
check(db(a[np.argmin(abs(f - 261.6))]) < -55 and a[np.argmin(abs(f - 330))] > 0.01, "Blend 100: loop only")
# splices, clear, memory
s = Syn(**DRY); s.on(60)
for k in range(3):
    s.set(rec=1); s.run(0.4 + 0.1 * k); s.set(rec=0); s.run(0.1)
check([round(s.length(i), 1) for i in range(4)] == [0.4, 0.5, 0.6, 0], "Record again = new splice")
s.set(scroll=2); s.run(0.2); s.set(clear_splice=1); s.run(0.1)
check([round(s.length(i), 1) for i in range(3)] == [0.4, 0, 0.6] and s.get("clear_splice") == 0, "Clear splice clears the chosen one, button springs back")
s.set(clear_all=1); s.run(0.1)
check(sum(s.length(i) for i in range(16)) == 0 and s.get("clear_all") == 0, "Clear all")
s.set(rec=1); s.run(165.0, 512)
check(159.9 < s.length(0) < 160.2 and s.get("rec") == 0, "160 s of memory, then Record stops itself (%.1f s)" % s.length(0))
print("     pool: %.1f MB int16 at 48 kHz" % (160 * 48000 * 2 / 1e6))
# Echo>Loop prints the echo
for routing, want in (("Echo>Loop", True), ("Loop>Echo", False)):
    s = Syn(**{**DRY, "echo_mix": 50, "repeat": 50, "time": 700, "routing": routing, "stac": 1, "stac_rate": 0.5, "cycle": 100})
    s.on(60); s.set(rec=1); s.run(1.5); s.set(rec=0)
    x = s.splice(0)
    got = rms(x[int(0.75 * SR):int(0.95 * SR)]) > -45
    check(got == want, "%s: echo %s in the splice" % (routing, "printed" if want else "not printed"))

# ---- echo and reverb ---------------------------------------------------------------------------------------------------
s = Syn(**{**DRY, "echo_mix": 100, "repeat": 100, "time": 250}); s.on(60); s.run(0.3); s.off(60)
x = s.run(60.0, 512)[0]
check(np.isfinite(x).all() and np.abs(x).max() < 1.0 and rms(x[-SR:]) > -30, "echo at full Repeat for 60 s: oscillates, peak %.2f, %.1f dB" % (np.abs(x).max(), rms(x[-SR:])))
for rep, grows in ((90, True), (85, True), (65, False)):
    s = Syn(**{**DRY, "echo_mix": 100, "repeat": rep, "time": 250}); s.on(60); s.run(0.3); s.off(60)
    x = s.run(30.0, 512)[0]
    check((rms(x[-2 * SR:]) > -40) == grows, "Repeat %d: after 30 s %.1f dB" % (rep, rms(x[-2 * SR:])))
s = Syn(**{**DRY, "echo_mix": 100, "repeat": 0, "time": 500, "release": 20}); s.on(72); s.run(0.05); s.off(72)
x = s.run(1.0)[0]
on = int(np.argmax(np.abs(x[int(0.3 * SR):]) > 0.02)) + int(0.3 * SR)
check(abs(on / SR + 0.05 - 0.5) < 0.02, "echo arrives after %.0f ms (set 500)" % ((on / SR + 0.05) * 1000))
s = Syn(**{**DRY, "echo_mix": 100, "repeat": 0, "time": 500}); s.on(69); s.run(1.0); s.set(time=350)
x = s.run(1.0)[0]
h = [peak_hz(x[i:i + 4096]) for i in range(0, 20000, 4096)]
check(max(h) > 460, "moving Time bends the pitch (up to %.0f Hz from 440)" % max(h))
for sus, lo, hi in ((0, 0.25, 0.8), (50, 2, 4.5), (100, 12, 30)):
    s = Syn(**{**DRY, "space_mix": 100, "sustain": sus, "walls": 100, "release": 10}); s.on(60); s.run(0.5); s.off(60)
    x = s.run(12.0, 512)[0]
    e = np.array([rms(x[i:i + SR // 10]) for i in range(int(0.1 * SR), len(x) - SR // 10, SR // 10)])
    k = np.argmax(e < e[0] - 30) if np.any(e < e[0] - 30) else len(e)
    t60 = k * 0.1 * 2 if k < len(e) else 0.1 * len(e) * 60 / max(1, e[0] - e[-1])
    check(lo <= t60 <= hi, "Sustain %d: RT60 about %.1f s" % (sus, t60))
tails = {}
for k, v in (("walls", 0), ("walls", 100), ("form", 0), ("form", 100)):
    s = Syn(**{**DRY, "space_mix": 100, "sustain": 60, k: v, "edge": 100, "release": 10, "stac": 1, "stac_rate": 0.5, "cycle": 30}); s.on(72); s.run(0.1); s.off(72)
    tails[(k, v)] = s.run(1.0)[0]
cen = lambda x: (lambda f, a: np.sum(f * a) / np.sum(a))(*spectrum(x[SR // 5:]))
check(cen(tails[("walls", 100)]) > 1.4 * cen(tails[("walls", 0)]), "Walls darkens (%.0f / %.0f Hz)" % (cen(tails[("walls", 0)]), cen(tails[("walls", 100)])))
crest = lambda x: (lambda e: e.max() / e.mean())(x[:SR // 3] ** 2)
check(crest(tails[("form", 0)]) > 1.3 * crest(tails[("form", 100)]), "Form grainy -> smeared (crest %.0f / %.0f)" % (crest(tails[("form", 0)]), crest(tails[("form", 100)])))
s = Syn(**{**DRY, "space_mix": 100, "width": 0}); s.on(60); l, r_ = s.run(1.0)
check(np.abs(l - r_).max() < 1e-6, "Width 0 is mono")
s = Syn(**{**DRY, "space_mix": 50}); s.on(48); l, r_ = s.run(2.0)
check(rms(l + r_) - rms(2 * l) > -4, "mono sum of the reverb mix %.1f dB" % (rms(l + r_) - rms(2 * l)))

# ---- every control is heard ------------------------------------------------------------------------------------------------
def take(k, v):
    base = dict(flux=40, edge=25, echo_mix=40, space_mix=40, drive=1, stac=1, stac_blend=60, stac_rate=4, repeat=50, travel=0)
    if k in ("orbit_mode",):
        base.update(flux=70)
    if k in ("drift",):
        base.update(invert=1)
    s = Syn("Init", **base)
    s.on(50, 0.5); s.run(0.3)
    s.set(rec=1)
    for key in (55, 62, 48):
        s.on(key, 0.5); s.run(0.6); s.off(key)
    s.set(rec=0); s.run(0.2)
    s.set(rec=1); s.on(71, 0.5); s.run(0.8); s.set(rec=0); s.off(71); s.off(50); s.run(0.1); s.set(scroll=1)
    if k in ("press_to", "wheel_to"):
        s.set(drive=0)
    s.set(**{k: v})
    s.on(64, 0.5); s.press(0.6); s.wheel(0.7); s.bend(0.6)
    a = s.run(1.5)[0]
    s.off(64); s.on(67, 0.5); b = s.run(1.5)[0]
    s.off(67)
    c, d = s.run(1.5)
    return np.concatenate([a, b, c, c - d])


deaf = []
for p in spec.PARAMS:
    k = p[0]
    if k in ("status", "glide", "rec", "overdub", "clear_splice", "clear_all"):
        continue
    lo, hi = (p[3], p[4])
    if k == "blend":
        lo, hi = 0, 100
    a, b = take(k, lo), take(k, hi)
    if rms(a - b) < rms(a) - 30:
        deaf.append(k)
check(not deaf, "every control changes the sound (deaf: %s)" % deaf)

# ---- other rates, stress, CPU -----------------------------------------------------------------------------------------
for sr in (44100, 96000):
    s = Syn(sr=sr, **{k: v for k, v in DRY.items()}); s.on(69); s.run(0.3)
    check(abs(cents(peak_hz(s.run(1.0)[0], sr), 440)) < 3, "tuned at %d Hz" % sr)
rng = np.random.default_rng(1)
s = Syn()
ok, pk = True, 0.0
for n in range(1500):
    for _ in range(3):
        p = spec.PARAMS[rng.integers(len(spec.PARAMS))]
        lib_v = rng.uniform(p[3], p[4])
        s.set(**{p[0]: float(np.round(lib_v)) if p[2] in ("int", "bool", "choice") else float(lib_v)})
    if rng.random() < 0.3:
        s.on(int(rng.integers(0, 128)), float(rng.uniform(0.1, 1)))
    if rng.random() < 0.2:
        s.off(int(rng.integers(0, 128)))
    if rng.random() < 0.05:
        s.bend(float(rng.uniform(-1, 1))); s.press(float(rng.random())); s.wheel(float(rng.random()))
    if rng.random() < 0.01:
        s.panic()
    l, r_ = s.run(0.05, int(rng.integers(1, 512)))
    ok &= bool(np.isfinite(l).all() and np.isfinite(r_).all())
    pk = max(pk, np.abs(l).max(), np.abs(r_).max())
check(ok and pk <= 0.99, "1500 random moves: finite, peak %.2f" % pk)
best = 9
for _ in range(5):
    s = Syn("Loose Wires", speed=12)
    s.load(np.random.default_rng(0).uniform(-.3, .3, SR)); s.set(overdub=1); s.on(96); s.press(1)
    t0 = time.perf_counter(); s.run(5.0, 128); best = min(best, (time.perf_counter() - t0) / 5.0)
check(best < 0.04, "CPU, drive + drift + overdub + speed up + echo + reverb: %.2f %% of one PC core (best of 5, busy PC)" % (best * 100))
print("FAILS: %d" % len(FAILS))
sys.exit(1 if FAILS else 0)
