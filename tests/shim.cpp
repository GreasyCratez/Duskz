// C interface to the engine, for tests/test.py (ctypes).
#include "../src/dz_engine.h"
#include "mpc_plugin.h"
#define X extern "C" __declspec(dllexport)
using dz::Engine;
X void* dz_new(double sr) { auto* e = new Engine(); e->prepare(sr); return e; }
X void dz_del(void* e) { delete (Engine*)e; }
X void dz_set(void* e, int i, float v) { ((Engine*)e)->target[i] = v; }
X float dz_get(void* e, int i) { return ((Engine*)e)->target[i]; }
X void dz_on(void* e, int n, float v) { ((Engine*)e)->noteOn(n, v); }
X void dz_off(void* e, int n) { ((Engine*)e)->noteOff(n); }
X void dz_ctl(void* e, int what, float v) { auto* g = (Engine*)e; if (what == 0) g->wheel = v; else if (what == 1) g->setPressure(v); else if (what == 2) g->bendNorm = v; else if (what == 3) g->setPedal(v > 0.5f); else g->allNotesOff(); }
X void dz_run(void* e, float* l, float* r, int n)
{
    mpc::ScopedDenormalsOff off; auto* g = (Engine*)e; g->process(l, r, n);
    static const int w[5] = { p_rec, p_overdub, p_loop_play, p_clear_splice, p_clear_all };   // what the plugin does with these
    for (int b = 0; b < 5; ++b) if (g->wantOff & (1u << b)) g->target[w[b]] = 0;
    g->wantOff = 0;
    if (g->wantPlayOn) { g->target[p_loop_play] = 1; g->wantPlayOn = false; }
    if (g->wantScroll > 0) g->wantScroll = -1;
}
X int dz_len(void* e, int s) { return ((Engine*)e)->loop.sp[s].len; }
X float dz_free(void* e) { return ((Engine*)e)->loop.secondsFree(); }
X void dz_read(void* e, int s, float* out, int n) { auto* g = (Engine*)e; for (int i = 0; i < n && i < g->loop.sp[s].len; ++i) out[i] = g->loop.at(s, i) / dz::kStore; }
// puts any signal straight into splice s, to test the looper's reader
X void dz_load(void* e, int s, const float* in, int n) { auto* g = (Engine*)e; g->loop.clear(s); g->loop.recSplice = -1; if (g->loop.startRecord(s)) { for (int i = 0; i < n; ++i) g->loop.record(in[i]); g->loop.stopRecord(); } }
X void dz_loopplay(void* e, float* out, int n, float speed, float start, float end, float travel)
{
    auto* g = (Engine*)e;
    for (int i = 0; i < n; ++i) { if (i % 32 == 0) g->loop.control(32, travel, speed, g->rng); out[i] = g->loop.play(0, true, false, 0, start, end, travel); }
}
