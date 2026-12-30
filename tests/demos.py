"""Renders build/demos/*.wav and one spectrogram sheet, and prints their numbers. python tests/demos.py"""
import wave
import numpy as np
from PIL import Image, ImageDraw
from lib import SR, ROOT, Syn, rms, spectrum

out = ROOT / "build/demos"
out.mkdir(parents=True, exist_ok=True)


def line(s, notes, dur=0.4, gate=0.8, tail=2.0):
    ls, rs = [], []
    for n in notes:
        s.on(n, 0.8); a = s.run(dur * gate); s.off(n); b = s.run(dur * (1 - gate))
        ls += [a[0], b[0]]; rs += [a[1], b[1]]
    a = s.run(tail)
    return np.concatenate(ls + [a[0]]), np.concatenate(rs + [a[1]])


def loop_demo():
    s = Syn("Rec: First Layer")
    parts = []
    s.on(48, .8); parts.append(s.run(0.3)); s.set(rec=1)
    for n in (48, 55, 60, 58):
        s.on(n, .8); parts.append(s.run(1.0)); s.off(n)
    s.set(rec=0, overdub=1)
    for n in (72, 75, 67, 70):
        s.on(n, .5); parts.append(s.run(0.5)); s.off(n); parts.append(s.run(0.5))
    s.set(overdub=0, travel=60, start=10, end=60, speed=-12)
    parts.append(s.run(6.0))
    s.panic(); parts.append(s.run(0.5))
    return np.concatenate([p[0] for p in parts]), np.concatenate([p[1] for p in parts])


demos = {
    "bass": line(Syn("Rust Bass"), [36, 36, 48, 39, 36, 43, 34, 36]),
    "808-like": line(Syn("Sub Lantern"), [36, 36, 31, 36], 0.7),
    "chords-arpeggio": line(Syn("Tape Choir"), [48, 55, 63, 67], 1.2, 0.95, 5.0),
    "plucks": line(Syn("Pizz Rain"), [60, 62, 64, 65, 67], 0.8),
    "bells": line(Syn("Copper Bell"), [72, 76, 79], 1.5),
    "howl": line(Syn("Howl Line"), [57], 1.0, 0.8, 6.0),
    "loops": loop_demo(),
}
sheet = Image.new("RGB", (1200, 200 * len(demos)), "black")
for k, (name, (l, r)) in enumerate(demos.items()):
    with wave.open(str(out / (name + ".wav")), "wb") as w:
        w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR)
        w.writeframes((np.clip(np.stack([l, r], 1), -1, 1) * 32767).astype("<i2").tobytes())
    m = 0.5 * (l + r)
    f, a = spectrum(m)
    p = a ** 2
    band = lambda lo, hi: 10 * np.log10(p[(f >= lo) & (f < hi)].sum() / p.sum() + 1e-12)
    print("%-16s rms %6.1f  peak %.2f  dc %+.4f  <60Hz %5.1f  60-500 %5.1f  500-4k %5.1f  >4k %5.1f  >10k %5.1f" %
          (name, rms(m), np.abs(np.stack([l, r])).max(), m.mean(), band(0, 60), band(60, 500), band(500, 4000), band(4000, 24000), band(10000, 24000)))
    n = 2048
    hop = max(1, (len(m) - n) // 1200)
    cols = [20 * np.log10(np.abs(np.fft.rfft(m[i:i + n] * np.hanning(n))) + 1e-6) for i in range(0, len(m) - n, hop)][:1200]
    fi = np.geomspace(30, 20000, 200)[::-1] / (SR / n)
    img = np.array([np.interp(fi, np.arange(len(c)), c) for c in cols]).T
    img = np.clip((img + 40) / 90, 0, 1)
    rgb = np.stack([np.clip(img * 2, 0, 1), np.clip(img * 2 - 0.7, 0, 1), np.clip(img * 0.8, 0, 1) * (img < 0.6) + (img >= 0.6) * img], 2)
    sheet.paste(Image.fromarray((rgb * 255).astype(np.uint8)), (0, 200 * k))
    ImageDraw.Draw(sheet).text((8, 200 * k + 6), name, fill="white")
sheet.save(out / "spectra.png")
