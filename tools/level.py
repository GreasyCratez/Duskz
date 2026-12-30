"""Evens the programs' loudness: measures with choice_level and sets each Volume (tools/gains.json).
    python tools/level.py        (builds the native library first and between rounds)"""
import json
import math
import os
import re
import subprocess
import sys
from pathlib import Path

root = Path(__file__).resolve().parents[1]
sdk = root.parents[1]
TARGET = -17.0
exe = sdk / "briefs/requests-2026-12-25-tools/choice_level.exe"
gains = root / "tools/gains.json"
build = [sys.executable, str(sdk / "tools/build.py"), str(root), "--target", "native"]
subprocess.run(build, check=True, stdout=subprocess.DEVNULL)
for rnd in range(3):
    out = subprocess.run([str(exe), str(root / "build/native/duskz.dll"), "programs"], capture_output=True, text=True).stdout
    rows = re.findall(r"^(.{24}) +(-?[\d.]+) dB +peak ([\d.]+)", out, re.M)
    db = [float(r[1]) for r in rows]
    print("round %d: %d programs, %.1f .. %.1f dB, max peak %.2f" % (rnd, len(db), min(db), max(db), max(float(r[2]) for r in rows)))
    if max(db) - min(db) < 1.5 or rnd == 2:
        break
    sys.path.insert(0, str(root / "tools"))
    old = json.loads(gains.read_text()) if gains.exists() else {}
    for name, d, _ in rows:
        v = old.get(name.strip(), 70)
        old[name.strip()] = max(25, min(100, round(v * 10 ** ((TARGET - float(d)) / 40))))
    gains.write_text(json.dumps(old, indent=1) + "\n")
    subprocess.run([sys.executable, str(root / "tools/spec.py")], check=True)
    subprocess.run(build, check=True, stdout=subprocess.DEVNULL)
