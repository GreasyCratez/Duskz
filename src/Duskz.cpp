// Duskz - one worn voice that records itself.
//
// Signal flow: two-operator FM -> eight-stage overdrive -> articulation level -> splice looper -> tape echo
// -> large stereo reverb. Routing "Echo>Loop" puts the echo before the looper, so the repeats are printed.
// The engine is in dz_engine.h, parameters and programs in dz_params.h (written by tools/spec.py).
//
// Playing: keys pick scale degrees (Index moves them), velocity then pressure set the level; the pads are
// Swell (hold the note), Stac (repeating decay), Drive and Invert (seven settings drift at random).
// Touch strips: eight buttons on the screen, each holding one scale degree from the root; tap again to stop.
// MIDI: notes, velocity, channel / poly pressure (Press To), mod wheel (Wheel To), pitch bend, sustain, all-notes-off.
// Recorded loops live in memory only; they are not saved with the project.
//
// SPDX-License-Identifier: MIT
// Copyright (c) 2026 GreasyCratez

#include "dz_engine.h"
#include "mpc_plugin.h"
#include "gc_preset_report.h"

#include <string>

namespace {

class Duskz : public mpc::Plugin {
public:
    Duskz() : mpc::Plugin(makeInfo())
    {
        for (int i = 0; i < kNumParams; ++i) {
            mpc::Param q = spec(kParams[i]);
            q.automatable = kParams[i].automatable != 0;
            addParam(q);
        }
        for (int k = 0; k < kNumPrograms; ++k)
            addProgram(kProgramNames[k], std::vector<float>(kPrograms[k], kPrograms[k] + kNumParams));
    }

    static mpc::PluginInfo makeInfo()
    {
        mpc::PluginInfo i;
        i.name = "Duskz"; i.vendor = "GreasyCratez"; i.uniqueId = MPC_FOURCC('D', 's', 'k', 'z'); i.version = 2000;
        i.isInstrument = true; i.numInputs = 0; i.numOutputs = 2;
        i.tailSamples = 0;
        return i;
    }

    static mpc::Param spec(const ParamSpec& s)
    {
        std::vector<std::string> c;
        for (const char* a = s.choices; *a;) {
            const char* e = std::strchr(a, '|');
            c.push_back(e ? std::string(a, e) : std::string(a));
            a = e ? e + 1 : a + std::strlen(a);
        }
        switch (s.kind) {
            case kLog:    return mpc::logParam(s.id, s.name, s.min, s.max, s.def, s.unit, s.dec);
            case kInt:    return mpc::intParam(s.id, s.name, (int)s.min, (int)s.max, (int)s.def, s.unit);
            case kBool:   return mpc::boolParam(s.id, s.name, s.def >= 0.5f);
            case kChoice: return mpc::choiceParam(s.id, s.name, c, (int)s.def);
            default:      return mpc::floatParam(s.id, s.name, s.min, s.max, s.def, s.unit, s.dec);
        }
    }

    bool formatValue(int i, float v, std::string& out) override
    {
        char t[48];
        auto put = [&](const char* f, auto x) { std::snprintf(t, sizeof t, f, x); out = t; };
        switch (i) {
            case p_orbit:
                if (getInt(p_orbit_mode) == 0) {
                    const float r = dz::orbitRatio(v);
                    if (r <= 0) out = "Off"; else put("x %g", (double)r);
                } else {
                    const float hz = dz::orbitHz(v);
                    if (hz <= 0) out = "Off"; else put("%.0f Hz", (double)hz);
                }
                return true;
            case p_flux: put("%.1f", v * 0.05); return true;
            case p_attack: case p_release: case p_cycle: case p_time:
                if (v >= 1000) put("%.2f s", v * 0.001); else put("%.0f ms", (double)v);
                return true;
            case p_stac_rate: put("%.1f Hz", (double)v); return true;
            case p_index: {
                const int d = dz::indexDegrees((int)std::lround(v), getInt(p_scale));
                if (d == 0) out = "Centre"; else put("%+d deg", d);
                return true;
            }
            case p_speed: { const int s = (int)std::lround(v); if (s == 0) out = "1x"; else put("%+d st", s); return true; }
            case p_travel: {
                const int a = (int)std::lround(std::fabs(v));
                if (a <= 1) out = "Off"; else put(v < 0 ? "Jump %d" : "Glide %d", a);
                return true;
            }
            case p_bend: put("%d st", (int)std::lround(v)); return true;
            case p_status: out = status(); return true;
            case p_volume: case p_edge: case p_stac_blend: case p_drive_amt: case p_drift: case p_glide: case p_repeat:
            case p_echo_mix: case p_sustain: case p_form: case p_walls: case p_space_mix: case p_start: case p_end:
            case p_blend: case p_velocity: case p_width:
                put("%.0f %%", (double)v); return true;
            default: return false;
        }
    }

    std::string status() const
    {
        const dz::Looper& l = engine.loop;
        char t[64];
        if (l.maxChunks == 0) return "No loop yet";
        if (l.recSplice >= 0)
            std::snprintf(t, sizeof t, "REC splice %d: %.1f s", l.recSplice + 1, l.sp[l.recSplice].len / (double)l.sr);
        else {
            const int s = getInt(p_scroll) - 1;
            const int n = l.count();
            if (engine.full) std::snprintf(t, sizeof t, "Memory full");
            else if (n == 0) return "No loop yet";
            else if (l.sp[s].len == 0) std::snprintf(t, sizeof t, "Splice %d empty", s + 1);
            else std::snprintf(t, sizeof t, "Splice %d: %.1f s", s + 1, l.sp[s].len / (double)l.sr);
        }
        return t;
    }

    void prepare(double sr, int) override { engine.prepare(sr); }

    // A button left on in a loaded state does not act: the engine only acts on a press (off to on) seen after this.
    void reset() override
    {
        pull();
        engine.reset();
    }

    void pull() { for (int i = 0; i < kNumParams; ++i) engine.target[i] = get(i); }

    void process(mpc::ProcessContext& ctx) override
    {
        float* L = ctx.outputs[0];
        float* R = ctx.outputs[1];
        pull();
        if (ctx.transport.tempoValid && ctx.transport.bpm > 20) engine.bpm = ctx.transport.bpm;
        int done = 0;
        for (int k = 0; k < ctx.numMidiEvents; ++k) {
            const mpc::MidiEvent& e = ctx.midi[k];
            const int at = mpc::clamp(e.sampleOffset, done, ctx.numFrames);
            if (at > done) { engine.process(L + done, R + done, at - done); done = at; answer(); pull(); }
            midi(e);
        }
        if (ctx.numFrames > done) engine.process(L + done, R + done, ctx.numFrames - done);
        answer();
    }

    void midi(const mpc::MidiEvent& e)
    {
        if (e.isNoteOn()) engine.noteOn(e.note(), e.velocity() / 127.0f);
        else if (e.isNoteOff()) engine.noteOff(e.note());
        else if (e.isAllNotesOff()) { engine.allNotesOff(); answer(); pull(); }
        else if (e.isController() && e.controller() == 1) engine.wheel = e.controllerValue() / 127.0f;
        else if (e.isController() && e.controller() == 64) engine.setPedal(e.controllerValue() >= 64);
        else if (e.isPitchBend()) engine.bendNorm = mpc::clamp(e.pitchBend() / 8191.0f, -1.0f, 1.0f);
        else if (e.isAftertouch()) engine.setPressure(e.data[1] / 127.0f);
        else if (e.status() == 0xA0 && e.note() == engine.curKey) engine.setPressure(e.data[2] / 127.0f);
    }

    // What the engine changed by itself (buttons springing back, all-notes-off stopping the loop).
    void answer()
    {
        auto put = [this](int p, float v) {
            if (get(p) != v) { set(p, v); notifyHostParameterChanged(p); }
        };
        if (engine.wantOff) {
            static const int which[5] = { p_rec, p_overdub, p_loop_play, p_clear_splice, p_clear_all };
            for (int b = 0; b < 5; ++b) if (engine.wantOff & (1u << b)) put(which[b], 0);
            for (int b = 0; b < dz::kStrips; ++b) if (engine.wantOff & (0x100u << b)) put(p_strip1 + b, 0);
            engine.wantOff = 0;
        }
        if (engine.wantPlayOn) { engine.wantPlayOn = false; put(p_loop_play, 1); }
        if (engine.wantScroll > 0) { put(p_scroll, (float)engine.wantScroll); engine.wantScroll = -1; }
        if (engine.statusChanged) {
            engine.statusChanged = false;
            // only after the user used the sampler: a program change alone reports nothing
            if (engine.loop.count() > 0 || engine.loop.recSplice >= 0 || shown_) {
                shown_ = engine.loop.count() > 0 || engine.loop.recSplice >= 0;
                set(p_status, (float)((getInt(p_status) + 1) & 15));
                notifyHostParameterChanged(p_status);
                requestDisplayUpdate();
            }
        }
    }

    bool presetReportSkips(int i) const { return i == p_status; }

    dz::Engine engine;
    bool shown_ = false;
};

}  // namespace

GC_PLUGIN_ENTRY(Duskz)
