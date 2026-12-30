"""The one list of parameters and programs. `python tools/spec.py` writes src/dz_params.h.
Order and ids are permanent once released: append only."""
import json
from pathlib import Path

SCALES = ["Chromatic", "Major", "Minor", "Maj Pent", "Min Pent", "Maj Blues", "Dorian", "Mixolydian", "Lydian", "Phrygian", "In-Sen"]
NOTES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
DIVS = ["Free", "1/2", "1/4 D", "1/4", "1/8 D", "1/8", "1/4 T", "1/8 T", "1/16", "1/16 T", "1/32"]
PRESS = ["Level+Rate", "Level", "Stac Rate", "Flux", "Drive", "Invert", "Off"]
WHEEL = ["Drive", "Flux", "Invert", "Stac", "Repeat", "Off"]

PARAMS = []   # (id, name, kind, min, max, default, extra)


def f(i, n, lo, hi, d, unit="", dec=0):       # the unit is part of the value text (the MPC shows no units)
    PARAMS.append((i, n, "float", lo, hi, d, {"unit": "", "dec": dec}))


def lg(i, n, lo, hi, d, unit="", dec=1):
    PARAMS.append((i, n, "log", lo, hi, d, {"unit": "", "dec": dec}))


def it(i, n, lo, hi, d):
    PARAMS.append((i, n, "int", lo, hi, d, {}))


def bo(i, n, d=0, auto=True):
    PARAMS.append((i, n, "bool", 0, 1, d, {} if auto else {"auto": False}))


def ch(i, n, c, d=0):
    PARAMS.append((i, n, "choice", 0, len(c) - 1, d, {"choices": c}))


f("volume", "Volume", 0, 100, 70, "%")
f("edge", "Edge", 0, 100, 0, "%")
f("orbit", "Orbit", 0, 100, 25)
f("flux", "Flux", 0, 100, 16)
ch("orbit_mode", "Orbit Mode", ["Ratio", "Free Hz"])
bo("swell", "Swell")
bo("stac", "Stac")
bo("drive", "Drive")
bo("invert", "Invert")
lg("attack", "Attack", 1, 3000, 12, "ms", 0)
lg("release", "Release", 5, 6000, 350, "ms", 0)
lg("stac_rate", "Stac Rate", 0.5, 20, 6, "Hz")
ch("stac_sync", "Stac Sync", DIVS)
lg("cycle", "Cycle", 15, 1500, 140, "ms", 0)
f("stac_blend", "Stac Blend", 0, 100, 100, "%")
f("drive_amt", "Drive Amt", 0, 100, 60, "%")
f("drift", "Drift Width", 0, 100, 60, "%")
ch("root", "Root", NOTES)
ch("scale", "Scale", SCALES)
it("index", "Index", -36, 36, 0)
f("glide", "Glide", 0, 100, 0, "%")
lg("time", "Echo Time", 30, 2000, 380, "ms", 0)
f("repeat", "Repeat", 0, 100, 35, "%")
f("echo_mix", "Echo Mix", 0, 100, 22, "%")
ch("echo_sync", "Echo Sync", DIVS)
f("sustain", "Sustain", 0, 100, 45, "%")
f("form", "Form", 0, 100, 65, "%")
f("walls", "Walls", 0, 100, 60, "%")
f("space_mix", "Space Mix", 0, 100, 28, "%")
bo("rec", "Record")
bo("overdub", "Overdub")
bo("loop_play", "Loop Play", 1)
bo("clear_splice", "Clear Splice", auto=False)       # off the Q-Links: a nudged knob must not erase a take
bo("clear_all", "Clear All", auto=False)
it("scroll", "Scroll", 1, 16, 1)
f("start", "Start", 0, 100, 0, "%")
f("end", "End", 0, 100, 100, "%")
it("speed", "Speed", -12, 12, 0)
f("travel", "Travel", -100, 100, 0)
f("blend", "Blend", 0, 100, 50, "%")
ch("routing", "Routing", ["Loop>Echo", "Echo>Loop"])
f("velocity", "Velocity", 0, 100, 50, "%")
ch("press_to", "Press To", PRESS)
ch("wheel_to", "Wheel To", WHEEL)
it("bend", "Bend Range", 0, 12, 2)
f("width", "Width", 0, 200, 100, "%")
it("status", "Loop", 0, 15, 0)      # display only
STRIPS = tuple("strip%d" % k for k in range(1, 9))
for _k, _s in enumerate(STRIPS):                   # the touch strips: tap to hold a note; never on a Q-Link
    bo(_s, "Strip %d" % (_k + 1), auto=False)

IDS = [p[0] for p in PARAMS]
MOMENTARY = ("rec", "overdub", "clear_splice", "clear_all") + STRIPS      # never part of a program
DEFAULTS = {p[0]: p[5] for p in PARAMS}

# ---- programs ------------------------------------------------------------------------------------------------------
PROGRAMS = []


def prog(name, **kw):
    for k in kw:
        assert k in DEFAULTS and k not in MOMENTARY, k
    v = dict(DEFAULTS)
    for k, x in kw.items():
        p = PARAMS[IDS.index(k)]
        v[k] = p[6]["choices"].index(x) if isinstance(x, str) else x
    PROGRAMS.append((name, v))


prog("Init")
prog("Evening Sine", flux=0, attack=420, release=1800, sustain=62, space_mix=45, echo_mix=18)
prog("Copper Bell", orbit=68, flux=42, stac=1, stac_rate=1.2, cycle=700, sustain=60, space_mix=40)
prog("Pizz Rain", orbit=44, flux=30, stac=1, stac_rate=7, cycle=60, scale="Min Pent", echo_mix=38, repeat=55, space_mix=35)
prog("Worn Reed", edge=55, orbit=25, flux=14, attack=60, drive=1, drive_amt=30, walls=40)
prog("Tape Choir", edge=20, orbit=18, flux=22, attack=700, release=2600, glide=25, echo_mix=35, repeat=62, time=520, sustain=70, form=90, space_mix=52)
prog("Rust Bass", edge=75, orbit=25, flux=22, drive=1, drive_amt=55, release=90, index=-12, echo_mix=0, space_mix=8)
prog("Sub Lantern", flux=14, edge=30, orbit=18, release=200, index=-12, echo_mix=0, space_mix=10)
prog("Square Street", edge=100, flux=0, release=120, echo_mix=28, time=250, space_mix=18)
prog("Glass Orbit", orbit=88, flux=34, attack=4, release=1200, sustain=68, walls=85, space_mix=46)
prog("Iron Gull", orbit=62, flux=80, drive=1, drive_amt=45, glide=40, sustain=55, space_mix=30)
prog("Long Field", attack=1400, release=4200, flux=18, orbit=44, sustain=88, form=95, walls=45, space_mix=62, echo_mix=30, repeat=70, time=900)
prog("Grain Cellar", edge=40, orbit=55, flux=38, stac=1, stac_rate=13, cycle=25, form=0, sustain=72, space_mix=50)
prog("Drift Lamp", invert=1, drift=55, attack=500, release=2500, orbit=44, flux=26, sustain=66, space_mix=45, echo_mix=30)
prog("Loose Wires", invert=1, drift=100, drive=1, drive_amt=40, stac=1, stac_blend=55, stac_rate=4, cycle=220, repeat=68, echo_mix=40)
prog("Howl Line", repeat=88, time=300, echo_mix=40, attack=200, release=600, flux=20, walls=40, space_mix=30)
prog("Sync Plucks", stac=1, stac_sync="1/8", cycle=90, orbit=55, flux=28, echo_sync="1/8 D", echo_mix=35, repeat=50)
prog("Sync Stabs", stac=1, stac_sync="1/16", cycle=45, edge=70, flux=20, orbit=25, echo_sync="1/4", echo_mix=30, scale="Minor")
prog("Half Moon", stac=1, stac_blend=50, stac_sync="1/4", cycle=500, edge=15, orbit=44, flux=30, sustain=60, space_mix=40)
prog("Dorian Walk", scale="Dorian", root="D", glide=18, edge=45, flux=12, release=260, echo_sync="1/8 D", echo_mix=30)
prog("Lydian Haze", scale="Lydian", root="F", attack=900, release=3000, orbit=55, flux=16, sustain=80, space_mix=58, walls=70)
prog("Quiet Garden", scale="In-Sen", root="A", stac=1, stac_rate=2.2, cycle=380, orbit=74, flux=22, echo_mix=36, time=640, space_mix=44)
prog("Blue Porch", scale="Maj Blues", root="G", edge=62, flux=18, drive=1, drive_amt=25, release=180, echo_mix=24, time=130)
prog("Folk Lamp", scale="Maj Pent", edge=30, orbit=25, flux=26, stac=1, stac_rate=3.5, cycle=260, space_mix=34)
prog("Phrygian Smoke", scale="Phrygian", root="E", drive=1, drive_amt=65, edge=25, flux=30, glide=30, walls=30, sustain=75, space_mix=42)
prog("Free Metal", orbit_mode="Free Hz", orbit=72, flux=44, stac=1, stac_rate=2.5, cycle=450, sustain=62, space_mix=36)
prog("Ring Tide", orbit_mode="Free Hz", orbit=38, flux=60, attack=300, release=1500, echo_mix=32, repeat=60)
prog("Wide Harbor", edge=10, flux=10, orbit=44, attack=250, release=2000, width=170, sustain=78, space_mix=55)
prog("Dry Workbench", edge=50, orbit=44, flux=30, echo_mix=0, space_mix=0, release=80)
prog("Rec: First Layer", attack=350, release=1400, orbit=25, flux=12, echo_mix=12, space_mix=25, blend=50)
prog("Rec: Ticking Bed", stac=1, stac_sync="1/8", cycle=60, orbit=68, flux=30, blend=55, echo_mix=10, space_mix=20)
prog("Rec: Low Pedal", index=-12, flux=14, edge=35, attack=80, release=900, blend=55, echo_mix=0, space_mix=18)
prog("Rec: Octave Down", speed=-12, blend=60, attack=200, release=900, orbit=55, flux=24, space_mix=40, sustain=65)
prog("Rec: Octave Up", speed=12, blend=55, stac=1, stac_rate=3, cycle=200, orbit=44, flux=18, space_mix=45, sustain=70)
prog("Rec: Jumping", travel=-65, blend=65, start=0, end=30, attack=30, orbit=62, flux=30, echo_mix=25, space_mix=35)
prog("Rec: Gliding", travel=70, blend=65, start=10, end=50, attack=600, release=2500, sustain=75, space_mix=48)
prog("Rec: Printed Echo", routing="Echo>Loop", echo_mix=45, repeat=66, time=430, blend=55, stac=1, stac_rate=2, cycle=300, orbit=44, flux=22)


# per-program Volume from tools/level.py
_G = Path(__file__).resolve().parent / "gains.json"
if _G.exists():
    for _n, _v in PROGRAMS:
        _v["volume"] = json.loads(_G.read_text()).get(_n, _v["volume"])


def write():
    def c(s):
        return '"%s"' % s

    def num(x):
        return "%sf" % float(x)

    lines = ["// Written by tools/spec.py - edit that, not this.", "#pragma once", "",
             "enum ParamKind { kFloat, kLog, kInt, kBool, kChoice };",
             "struct ParamSpec { const char* id; const char* name; int kind; float min, max, def; const char* unit; int dec; const char* choices; int automatable; };",
             "enum ParamId {"]
    lines.append("    " + ", ".join("p_%s" % i for i in IDS) + ", kNumParams")
    lines += ["};", "static const ParamSpec kParams[kNumParams] = {"]
    kinds = {"float": "kFloat", "log": "kLog", "int": "kInt", "bool": "kBool", "choice": "kChoice"}
    for i, n, k, lo, hi, d, x in PARAMS:
        lines.append("    { %s, %s, %s, %s, %s, %s, %s, %d, %s, %d }," % (
            c(i), c(n), kinds[k], num(lo), num(hi), num(d), c(x.get("unit", "")), x.get("dec", 0), c("|".join(x.get("choices", []))), x.get("auto", True)))
    lines += ["};", "constexpr int kNumPrograms = %d;" % len(PROGRAMS),
              "static const char* const kProgramNames[kNumPrograms] = { %s };" % ", ".join(c(n) for n, _ in PROGRAMS),
              "static const float kPrograms[kNumPrograms][kNumParams] = {"]
    for n, v in PROGRAMS:
        lines.append("    { %s }," % ", ".join(num(v[i]) for i in IDS))
    lines.append("};")
    path = Path(__file__).resolve().parents[1] / "src/dz_params.h"
    text = "\n".join(lines) + "\n"
    if not path.exists() or path.read_text() != text:
        path.write_text(text, newline="\n")


if __name__ == "__main__":
    assert len({n for n, _ in PROGRAMS}) == len(PROGRAMS)
    write()
    print(len(PARAMS), "parameters,", len(PROGRAMS), "programs")
