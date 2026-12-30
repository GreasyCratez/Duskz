// dz_engine.h - Duskz: one worn voice that records itself.
//
//   FM voice (2 operators, 4x oversampled) -> eight-stage overdrive -> decimate -> articulation level
//   Routing Loop>Echo:  voice -> splice looper -> tape echo -> stereo reverb
//   Routing Echo>Loop:  voice -> tape echo -> splice looper -> stereo reverb   (echoes are printed)
//
// Everything is mono up to the reverb. Memory is taken once in prepare(); process() never allocates.
// Modelled on the idea of a small touch loop synth; code and numbers are our own (docs/DESIGN.md).
//
// SPDX-License-Identifier: MIT
// Copyright (c) 2026 GreasyCratez
#pragma once

#include "dz_params.h"

#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstring>
#include <vector>

namespace dz {

constexpr float kPi = 3.14159265358979f;
constexpr int kBlock = 32, kOver = 4, kFir = 64;
constexpr int kSplices = 16, kChunkBits = 12, kChunk = 1 << kChunkBits;
constexpr float kLoopSeconds = 160.0f;
constexpr float kStore = 20000.0f;           // int16 units per 1.0, so +4 dB of headroom
constexpr int kStrips = 8, kStripKey = 128 + 60;   // strip keys sit apart from the MIDI keys
constexpr int kTaps = 48, kPhases = 64, kSpeeds = 13;

inline float clampf(float v, float lo, float hi) { return v < lo ? lo : (v > hi ? hi : v); }
inline float lerpf(float a, float b, float t) { return a + (b - a) * t; }

struct Rng {
    uint32_t s = 0x1d5c7a3bu;
    float uni() { s ^= s << 13; s ^= s >> 17; s ^= s << 5; return (float)(s >> 8) * (1.0f / 16777216.0f); }
    float bi() { return uni() * 2.0f - 1.0f; }
};

static const int kScaleLen[11] = { 12, 7, 7, 5, 5, 6, 7, 7, 7, 7, 5 };
static const int kScales[11][12] = {
    { 0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11 }, { 0, 2, 4, 5, 7, 9, 11 }, { 0, 2, 3, 5, 7, 8, 10 }, { 0, 2, 4, 7, 9 },
    { 0, 3, 5, 7, 10 }, { 0, 3, 5, 6, 7, 10 }, { 0, 2, 3, 5, 7, 9, 10 }, { 0, 2, 4, 5, 7, 9, 10 }, { 0, 2, 4, 6, 7, 9, 11 },
    { 0, 1, 3, 5, 7, 8, 10 }, { 0, 1, 5, 7, 10 } };
static const float kRatios[13] = { 0.0f, 0.25f, 0.5f, 1.0f, 1.5f, 2.0f, 3.0f, 3.5f, 4.0f, 5.0f, 7.0f, 9.0f, 11.0f };
static const float kDivBeats[11] = { 1, 2, 1.5f, 1, 0.75f, 0.5f, 2.0f / 3.0f, 1.0f / 3.0f, 0.25f, 1.0f / 6.0f, 0.125f };

// Index knob (-36..36) -> shift in scale degrees, the whole travel being +-3 octaves in every scale.
inline int indexDegrees(int v, int scale) { return (int)std::lround(v / 36.0f * 3.0f * (float)kScaleLen[scale]); }

// Played key -> sounding MIDI note: key 60 is the root; each key is the next degree of the scale.
inline int mapKey(int key, int root, int scale, int index)
{
    const int n = kScaleLen[scale];
    const int d = key - 60 + indexDegrees(index, scale);
    const int oct = d >= 0 ? d / n : -((-d + n - 1) / n);
    return 60 + root + 12 * oct + kScales[scale][d - oct * n];
}

inline float orbitRatio(float knob) { return kRatios[(int)std::lround(clampf(knob, 0, 100) * 0.12f)]; }
inline float orbitHz(float knob) { return knob <= 0.5f ? 0.0f : 10.0f * std::pow(100.0f, (knob - 0.5f) / 99.5f); }

struct SinTab {
    float t[4097];
    SinTab() { for (int i = 0; i <= 4096; ++i) t[i] = std::sin(2.0f * kPi * (float)i / 4096.0f); }
    inline float operator()(float turns) const        // turns > -1000
    {
        const float x = (turns + 1024.0f) * 4096.0f;
        const int i = (int)x;
        const float f = x - (float)i;
        const int k = i & 4095;
        return t[k] + (t[k + 1] - t[k]) * f;
    }
};

struct OnePole {
    float z = 0, a = 1;
    void lp(float hz, float sr) { a = 1.0f - std::exp(-2.0f * kPi * hz / sr); }
    inline float low(float x) { z += a * (x - z); return z; }
    inline float high(float x) { z += a * (x - z); return x - z; }
    void clear() { z = 0; }
};

struct Biquad {
    float b0 = 1, b1 = 0, b2 = 0, a1 = 0, a2 = 0, z1 = 0, z2 = 0;
    void lowpass(float f, float q)          // f in cycles per sample
    {
        const float w = 2 * kPi * clampf(f, 0.001f, 0.48f), al = std::sin(w) / (2 * q), c = std::cos(w), a0 = 1 + al;
        b0 = (1 - c) * 0.5f / a0; b1 = (1 - c) / a0; b2 = b0; a1 = -2 * c / a0; a2 = (1 - al) / a0;
    }
    inline float run(float x) { const float y = b0 * x + z1; z1 = b1 * x - a1 * y + z2; z2 = b2 * x - a2 * y; return y; }
    void clear() { z1 = z2 = 0; }
};

inline double bessel0(double x)
{
    double s = 1, t = 1;
    for (int k = 1; k < 30; ++k) { t *= (x / (2 * k)) * (x / (2 * k)); s += t; }
    return s;
}

// --------------------------------------------------------------------------------------------------------------------
struct Looper {
    struct Splice { int len = 0, chunks = 0; };
    struct Head { int sp = -1; double pos = 0; };

    std::vector<int16_t> pool;
    std::vector<uint16_t> list;                       // kSplices rows of maxChunks
    std::vector<uint16_t> freeStack;
    std::vector<float> sinc;                          // kSpeeds x (kPhases+1) x kTaps
    Splice sp[kSplices];
    int maxChunks = 0, nFree = 0;
    float sr = 44100;

    Head a, b;                                        // b fades out while a fades in
    float fade = 1.0f, fadeStep = 0.002f;
    float playGain = 0, odGain = 0, lastOut = 0, tail = 0, tailK = 0.99f;
    int recSplice = -1;
    float ring[256] = {};
    int ringW = 0;
    float ratio = 1.0f;
    Biquad aa1, aa2;
    // travel
    float r1 = 0, r2 = 0.5f, q1 = 0, q2 = 0.5f, t1 = 0, t2 = 0.5f;
    double travelClock = 0;

    void prepare(double rate)
    {
        sr = (float)rate;
        maxChunks = (int)std::ceil(kLoopSeconds * rate / kChunk);
        pool.assign((size_t)maxChunks * kChunk, 0);
        list.assign((size_t)maxChunks * kSplices, 0);
        freeStack.assign((size_t)maxChunks, 0);
        clearAll();
        sinc.assign((size_t)kSpeeds * (kPhases + 1) * kTaps, 0.0f);
        const double beta = 6.0, i0 = bessel0(beta);
        for (int s = 0; s < kSpeeds; ++s) {
            // cut low enough that reading 2^(s/12) times too fast folds nothing back (transition about 0.075 wide)
            const double fc = std::min(0.45, 0.5 / std::pow(2.0, s / 12.0) - 0.035);
            for (int p = 0; p <= kPhases; ++p) {
                float* h = &sinc[(size_t)((s * (kPhases + 1) + p) * kTaps)];
                double sum = 0;
                for (int k = 0; k < kTaps; ++k) {
                    const double x = k - (kTaps / 2 - 1) - (double)p / kPhases;
                    const double w = x / (kTaps / 2);
                    const double win = std::fabs(w) < 1 ? bessel0(beta * std::sqrt(1 - w * w)) / i0 : 0;
                    const double v = x == 0 ? 2 * fc : std::sin(2 * 3.141592653589793 * fc * x) / (3.141592653589793 * x);
                    h[k] = (float)(v * win); sum += v * win;
                }
                for (int k = 0; k < kTaps; ++k) h[k] = (float)(h[k] / sum);
            }
        }
        fadeStep = 1.0f / (0.012f * sr);
        tailK = std::exp(-1.0f / (0.003f * sr));
    }

    void clearAll()
    {
        for (int i = 0; i < kSplices; ++i) { sp[i].len = 0; sp[i].chunks = 0; }
        nFree = maxChunks;
        for (int i = 0; i < maxChunks; ++i) freeStack[(size_t)i] = (uint16_t)(maxChunks - 1 - i);
        a.sp = b.sp = -1; recSplice = -1; tail += lastOut; lastOut = 0;
    }
    void clear(int i)
    {
        if (i < 0 || i >= kSplices) return;
        for (int k = sp[i].chunks - 1; k >= 0; --k) freeStack[(size_t)nFree++] = list[(size_t)i * maxChunks + k];
        sp[i].len = 0; sp[i].chunks = 0;
        if (a.sp == i || b.sp == i) { a.sp = b.sp = -1; tail += lastOut; lastOut = 0; }
        if (recSplice == i) recSplice = -1;
    }
    int count() const { int n = 0; for (int i = 0; i < kSplices; ++i) n += sp[i].len > 0; return n; }
    float secondsFree() const { return (float)nFree * kChunk / sr; }

    inline int16_t& at(int i, int k) { return pool[(size_t)list[(size_t)i * maxChunks + (k >> kChunkBits)] * kChunk + (size_t)(k & (kChunk - 1))]; }

    bool startRecord(int from)
    {
        for (int n = 0; n < kSplices; ++n) {
            const int i = (from + n) % kSplices;
            if (sp[i].len == 0 && nFree > 0) { recSplice = i; sp[i].chunks = 0; return true; }
        }
        return false;
    }
    // returns false when memory is full
    bool record(float x)
    {
        Splice& s = sp[recSplice];
        if ((s.len >> kChunkBits) >= s.chunks) {
            if (nFree <= 0) return false;
            list[(size_t)recSplice * maxChunks + s.chunks++] = freeStack[(size_t)--nFree];
        }
        at(recSplice, s.len) = (int16_t)(clampf(x, -1.6f, 1.6f) * kStore);
        ++s.len;
        return true;
    }
    // ends the recording; returns the splice it made, or -1 if it was too short to keep
    int stopRecord()
    {
        const int i = recSplice;
        recSplice = -1;
        if (i < 0) return -1;
        if (sp[i].len < (int)(0.05f * sr)) { clear(i); return -1; }
        return i;
    }

    float read(const Head& h, int speedIdx)
    {
        const Splice& s = sp[h.sp];
        const int i = (int)h.pos;
        const float f = (float)(h.pos - i) * kPhases;
        const int p = (int)f;
        const float pf = f - p;
        const float* h0 = &sinc[(size_t)((speedIdx * (kPhases + 1) + p) * kTaps)];
        const float* h1 = h0 + kTaps;
        const int first = i - (kTaps / 2 - 1);
        float y = 0;
        if (first >= 0 && first + kTaps <= s.len && (first & (kChunk - 1)) + kTaps <= kChunk) {
            const int16_t* d = &at(h.sp, first);
            for (int k = 0; k < kTaps; ++k) y += (float)d[k] * (h0[k] + (h1[k] - h0[k]) * pf);
        } else {
            for (int k = 0; k < kTaps; ++k) {
                const int j = first + k;
                if (j >= 0 && j < s.len) y += (float)at(h.sp, j) * (h0[k] + (h1[k] - h0[k]) * pf);
            }
        }
        return y * (1.0f / kStore);
    }

    void window(int i, float start, float end, float travel, float& lo, float& hi) const
    {
        const float len = (float)sp[i].len;
        float s = clampf(start, 0, 1) * len, e = clampf(end, 0, 1) * len;
        if (e < s) std::swap(s, e);
        const float minW = std::min(len, 0.06f * sr);
        const float amt = std::fabs(travel);
        if (amt > 0.01f) {
            const float w = std::max(minW, (e - s) * (1.0f - 0.75f * amt * r1));
            s = lerpf(s, r2 * std::max(0.0f, len - w), amt);
            e = s + w;
        }
        if (e - s < minW) { e = std::min(len, s + minW); s = e - minW; }
        lo = std::max(0.0f, s); hi = std::min(len, e);
    }

    void jump(int i, double pos) { b = a; a.sp = i; a.pos = pos; fade = 0; }

    // once per control block
    void control(int n, float travel, float speedRatio, Rng& rng)
    {
        ratio += (speedRatio - ratio) * 0.25f;
        if (std::fabs(ratio - speedRatio) < 1e-4f) ratio = speedRatio;
        if (ratio < 0.999f) { aa1.lowpass(0.45f * ratio, 0.541f); aa2.lowpass(0.45f * ratio, 1.307f); }
        travelClock += n / (double)sr;
        const double period = travel < 0 ? 1.4 : 2.5;
        if (travelClock >= period) {
            travelClock = 0;
            q1 = t1; q2 = t2; t1 = rng.uni(); t2 = rng.uni();
            if (travel < 0) { r1 = t1; r2 = t2; }
        }
        if (travel > 0) {
            float x = (float)(travelClock / period);
            x = x * x * (3 - 2 * x);
            r1 = lerpf(q1, t1, x); r2 = lerpf(q2, t2, x);
        }
    }

    // one sample of the active splice `i`; dub = overdub input, dubbing = overdub wanted
    float play(int i, bool run, bool dubbing, float dub, float start, float end, float travel)
    {
        const bool have = i >= 0 && sp[i].len > 0 && i != recSplice;
        playGain += ((run && have ? 1.0f : 0.0f) - playGain) * 0.004f;
        odGain += ((dubbing && run && have ? 1.0f : 0.0f) - odGain) * 0.004f;
        float out = 0;
        if (playGain > 1e-5f || (run && have)) {
            const int si = (int)clampf(std::ceil(12.0f * std::log2(std::max(1.0f, ratio)) - 0.05f), 0, kSpeeds - 1);
            float lo = 0, hi = 0;
            if (have) {
                window(i, start, end, travel, lo, hi);
                const float xf = std::min(0.012f * sr, (hi - lo) * 0.25f);
                if (a.sp != i) jump(i, lo);
                else if (fade >= 1.0f && (a.pos >= hi - xf * ratio || a.pos < lo - 2 * xf)) jump(i, lo);
                fadeStep = 1.0f / std::max(16.0f, std::min(0.012f * sr, xf));
            }
            const double bPos = b.pos;
            const bool fading = fade < 1.0f && b.sp == i;
            float ya = 0, yb = 0;
            if (a.sp >= 0 && sp[a.sp].len > 0) ya = read(a, si);
            if (fade < 1.0f) {
                if (b.sp >= 0 && sp[b.sp].len > 0) yb = read(b, si);
                const float g = fade * fade * (3 - 2 * fade);
                out = ya * g + yb * (1 - g);
                fade += fadeStep;
                b.pos += ratio;
            } else out = ya;
            if (have) {
                const float x = odGain > 1e-4f && ratio < 0.999f ? aa2.run(aa1.run(dub)) : dub;
                ringW = (ringW + 1) & 255;
                ring[ringW] = x;
                if (odGain > 1e-4f) {
                    // written `lag` behind the head, outside what the reader's taps can see, each place getting the input
                    // heard when the head was there: a half-written layer is never read back
                    const double lag = kTaps / 2 + 4;
                    overdub(i, a.pos - lag, a.pos - lag + ratio, a.pos, lo);
                    if (fading) overdub(i, bPos - lag, bPos - lag + ratio, bPos, lo);
                    // the fading head finishes the end of the window it was running behind on
                    if (fading && fade >= 1.0f) overdub(i, bPos - lag + ratio, hi, bPos, lo);
                }
            }
            a.pos += ratio;
        }
        out *= playGain;
        lastOut = out;
        out += tail; tail *= tailK;
        if (std::fabs(tail) < 1e-6f) tail = 0;
        return out;
    }

    void overdub(int i, double p0, double p1, double head, float lo)
    {
        const float keep = 1.0f - 0.08f * odGain;
        const int len = sp[i].len;
        for (int k = std::max(0, (int)std::ceil(std::max(p0, (double)lo))); k < p1 && k < len; ++k) {
            const float age = clampf((float)((head - k) / ratio), 0.0f, 250.0f);
            const int n = (int)age;
            const float v = lerpf(ring[(ringW - n) & 255], ring[(ringW - n - 1) & 255], age - n);
            float y = at(i, k) * (1.0f / kStore) * keep + v * odGain;
            const float m = std::fabs(y);
            if (m > 0.8f) y = std::copysign(0.8f + 0.6f * std::tanh((m - 0.8f) / 0.6f), y);
            at(i, k) = (int16_t)(y * kStore);
        }
    }
};

// --------------------------------------------------------------------------------------------------------------------
struct Echo {
    std::vector<float> buf;
    int mask = 0, w = 0;
    float delay = 1000, target = 1000, sr = 44100, coef = 0.0004f, wow = 0;
    OnePole lp1, hp;
    void prepare(double rate)
    {
        sr = (float)rate;
        int n = 1; while (n < (int)(2.3 * rate)) n <<= 1;
        buf.assign((size_t)n, 0); mask = n - 1;
        lp1.lp(5500, sr); hp.lp(70, sr);
        coef = 1.0f - std::exp(-1.0f / (0.09f * sr));
    }
    void clear() { std::fill(buf.begin(), buf.end(), 0.0f); w = 0; lp1.clear(); hp.clear(); delay = target; }
    inline float run(float in, float fb)
    {
        float d = (target - delay) * coef;
        d = clampf(d, -0.9f, 0.9f);                 // the read head never runs backwards: the pitch bends
        delay += d;
        const float rp = (float)w - delay + (float)buf.size();
        const int i = (int)rp;
        const float f = rp - i;
        const float xm = buf[(size_t)((i - 1) & mask)], x0 = buf[(size_t)(i & mask)], x1 = buf[(size_t)((i + 1) & mask)], x2 = buf[(size_t)((i + 2) & mask)];
        const float c1 = 0.5f * (x1 - xm), c2 = xm - 2.5f * x0 + 2 * x1 - 0.5f * x2, c3 = 0.5f * (x2 - xm) + 1.5f * (x0 - x1);
        const float y = ((c3 * f + c2) * f + c1) * f + x0;
        const float back = hp.high(lp1.low(y)) * fb;
        float s = in + back;
        const float m = std::fabs(s);               // tape: clean to 0.6, then squashed, never past 1.3
        if (m > 0.6f) s = std::copysign(0.6f + 0.7f * std::tanh((m - 0.6f) / 0.7f), s);
        buf[(size_t)w] = s;
        w = (w + 1) & mask;
        return y;
    }
};

// --------------------------------------------------------------------------------------------------------------------
struct Reverb {
    struct Line {
        std::vector<float> d; int w = 0, len = 1; float g = 0.5f, z = 0;
        void size(int n) { len = n; d.assign((size_t)n + 40, 0.0f); w = 0; }
    };
    struct Ap {
        std::vector<float> d; int w = 0;
        inline float run(float x, float g)
        {
            const float y = d[(size_t)w];
            const float v = x + g * y;
            d[(size_t)w] = v;
            if (++w >= (int)d.size()) w = 0;
            return y - g * v;
        }
    };
    Line line[8];
    Ap ap[4];
    float sr = 44100, damp = 0.5f, diff = 0.5f, depth = 0, lfo = 0, mc = 0.7071f, ms = 0.7071f;
    void prepare(double rate)
    {
        sr = (float)rate;
        static const int L[8] = { 1493, 1867, 2269, 2791, 3299, 3907, 4639, 5521 }, A[4] = { 142, 107, 379, 277 };
        for (int i = 0; i < 8; ++i) line[i].size((int)(L[i] * rate / 48000.0));
        for (int i = 0; i < 4; ++i) { ap[i].d.assign((size_t)(A[i] * rate / 48000.0), 0.0f); ap[i].w = 0; }
    }
    void clear()
    {
        for (auto& l : line) { std::fill(l.d.begin(), l.d.end(), 0.0f); l.z = 0; }
        for (auto& a : ap) std::fill(a.d.begin(), a.d.end(), 0.0f);
    }
    static float rt60(float sustain) { return 0.4f * std::pow(60.0f, clampf(sustain, 0, 1)); }
    void set(float sustain, float form, float walls)
    {
        const float t = rt60(sustain);
        for (auto& l : line) l.g = std::pow(10.0f, -3.0f * (float)l.len / (t * sr));
        const float hz = 900.0f * std::pow(16.0f, clampf(walls, 0, 1));
        damp = 1.0f - std::exp(-2.0f * kPi * std::min(hz, sr * 0.45f) / sr);
        diff = 0.72f * clampf(form, 0, 1);
        depth = 12.0f * clampf(form, 0, 1);
        const float th = lerpf(0.11f, 0.785398f, std::sqrt(clampf(form, 0, 1)));   // grainy: the lines hardly mix
        mc = std::cos(th); ms = std::sin(th);
    }
    inline void run(float in, float& L, float& R)
    {
        float x = in;
        for (int i = 0; i < 4; ++i) x = lerpf(x, ap[i].run(x, 0.62f), diff / 0.72f);
        float o[8];
        lfo += 0.31f / sr; if (lfo >= 1) lfo -= 1;
        const float tri = 4.0f * std::fabs(lfo - 0.5f) - 1.0f;
        for (int i = 0; i < 8; ++i) {
            Line& l = line[i];
            float v;
            const int n = (int)l.d.size();
            float m = 0;
            if (i < 4) m = depth * (((i & 1) ? -tri : tri) * 0.5f + 0.5f);
            float rp = (float)(l.w - l.len) - m + (float)(n * 2);
            const int k = (int)rp;
            const float f = rp - k;
            v = lerpf(l.d[(size_t)(k % n)], l.d[(size_t)((k + 1) % n)], f);
            l.z += damp * (v - l.z);
            o[i] = l.z;
        }
        L = o[0] - o[2] + o[4] - o[6];
        R = o[1] - o[3] + o[5] - o[7];
        float h[8];
        for (int i = 0; i < 8; ++i) h[i] = o[i] * line[i].g;
        for (int s = 1; s < 8; s <<= 1)                 // Hadamard
            for (int i = 0; i < 8; i += s << 1)
                for (int k = i; k < i + s; ++k) { const float a = h[k], c = h[k + s]; h[k] = mc * a + ms * c; h[k + s] = ms * a - mc * c; }
        for (int i = 0; i < 8; ++i) {
            Line& l = line[i];
            l.d[(size_t)l.w] = h[i] + ((i & 2) ? -x : x) * 0.5f;
            if (++l.w >= (int)l.d.size()) l.w = 0;
        }
    }
};

// --------------------------------------------------------------------------------------------------------------------
struct Engine {
    float target[kNumParams];
    // what the engine asks its owner to change (the owner clears these)
    uint32_t wantOff = 0;                 // bit 0 rec, 1 overdub, 2 loop play, 3 clear splice, 4 clear all, 8..15 strips
    int wantScroll = -1;
    bool statusChanged = false;
    double bpm = 120;

    float sr = 44100;
    SinTab sine;
    Rng rng;
    Looper loop;
    Echo echo;
    Reverb verb;

    // MIDI state
    int held[16] = {};
    int nHeld = 0, curKey = -1;
    float vel = 0.8f, pressure = 0, wheel = 0, bendNorm = 0;
    bool sustainPedal = false, pressed = false, killed = true, played = false;

    // voice
    float phC = 0, phM = 0, hz = 220, targetHz = 220, lvl = 0, gate = 0, stacPhase = 0, stacEnv = 0, stacAtk = 0, stacMix = 0, lvl2 = 0;
    float driveNow = 0, fluxNow = 0, edgeNow = 0, invertAmt = 0, volNow = 0, echoMixNow = 0, verbMixNow = 0, blendIn = 1, blendOut = 1, widthNow = 1, fbNow = 0, dryNow = 1, dryVNow = 1;
    float firC[kFir] = {}, firZ[kFir * 2] = {};
    int firW = 0;
    OnePole dc;
    // second poles: gain changes start and end without a corner
    float echo2 = 0, verb2 = 0, dry2 = 1, dryV2 = 1, vol2 = 0;
    bool snap = true;

    // invert drift
    struct Drift { float from = 0, to = 0, ph = 1, rate = 0.5f, v = 0; } drift[7];

    // panic
    float panicGain = 1;
    bool panic = false;

    // status
    bool recWas = false, clearWas = false, allWas = false;
    uint32_t stripWas = 0, stale = 0;

    uint32_t strips() const
    {
        uint32_t m = 0;
        for (int i = 0; i < kStrips; ++i) if (target[p_strip1 + i] >= 0.5f) m |= 1u << i;
        return m;
    }
    bool full = false;
    int statusClock = 0, scrollSeen = 0;

    Engine() { for (int i = 0; i < kNumParams; ++i) target[i] = kParams[i].def; }

    void prepare(double rate)
    {
        sr = (float)rate;
        loop.prepare(rate);
        echo.prepare(rate);
        verb.prepare(rate);
        // 4x decimator: windowed sinc, flat to 18 kHz at 48 kHz
        const double fc = 0.47 / kOver, beta = 7.0, i0 = bessel0(beta);
        double sum = 0;
        for (int k = 0; k < kFir; ++k) {
            const double x = k - (kFir - 1) * 0.5, w = x / (kFir * 0.5);
            const double v = std::sin(2 * 3.141592653589793 * fc * x) / (3.141592653589793 * x) * bessel0(beta * std::sqrt(1 - w * w)) / i0;
            firC[k] = (float)v; sum += v;
        }
        for (int k = 0; k < kFir; ++k) firC[k] = (float)(firC[k] / sum);
        dc.lp(12, sr);
        reset();
    }

    // silence everything that rings; the recorded splices stay
    void reset()
    {
        nHeld = 0; curKey = -1; pressed = false; killed = true; sustainPedal = false; pressure = 0; wheel = 0; bendNorm = 0;
        lvl = lvl2 = gate = stacEnv = stacAtk = 0; phC = phM = 0; stacPhase = 0; invertAmt = 0;
        std::memset(firZ, 0, sizeof firZ); firW = 0; dc.clear();
        echo.clear(); verb.clear();
        if (loop.recSplice >= 0) loop.stopRecord();
        loop.playGain = loop.odGain = loop.lastOut = loop.tail = 0; loop.a.sp = loop.b.sp = -1;
        panic = false; panicGain = 1; snap = true;
        recWas = target[p_rec] >= 0.5f; clearWas = target[p_clear_splice] >= 0.5f; allWas = target[p_clear_all] >= 0.5f;
        // a strip left lit (saved project, stopped engine) does not drone; the next key or strip darkens it
        stripWas = stale = strips();
    }

    void noteOn(int key, float v)
    {
        if (v <= 0) { noteOff(key); return; }
        const bool legato = gateOpen();
        if (key < 128 && (stale & stripWas)) {
            for (int i = 0; i < kStrips; ++i) if (stale & stripWas & (1u << i)) target[p_strip1 + i] = 0;
            wantOff |= (stale & stripWas) << 8; stripWas &= ~stale; stale = 0;
        }
        release(key);
        if (nHeld == 16) { std::memmove(held, held + 1, 15 * sizeof(int)); --nHeld; }
        held[nHeld++] = key;
        curKey = key; vel = v; pressure = 0; pressed = false; killed = false; played = true;
        stacPhase = 1.0f;                               // the repeat starts on the key
        retune(!legato || target[p_glide] <= 0);
        if (!legato && lvl < 0.001f) { phC = 0; phM = 0; }
    }
    void release(int key)
    {
        int n = 0;
        for (int i = 0; i < nHeld; ++i) if (held[i] != key) held[n++] = held[i];
        nHeld = n;
    }
    void noteOff(int key)
    {
        release(key);
        if (nHeld > 0 && held[nHeld - 1] != curKey) { curKey = held[nHeld - 1]; retune(false); }
        if (nHeld == 0 && sustainPedal && !killed) pedalHold = true;
    }
    void setPedal(bool down) { sustainPedal = down; if (!down) pedalHold = false; }
    bool pedalHold = false;
    void setPressure(float p) { pressure = p; if (p > 0.01f) pressed = true; }
    void allNotesOff()
    {
        nHeld = 0; sustainPedal = false; pedalHold = false; killed = true; pressure = 0;
        panic = true;
        wantOff |= strips() << 8;
        for (int i = 0; i < kStrips; ++i) target[p_strip1 + i] = 0;
        stripWas = 0;
        if (loop.recSplice >= 0) { finishRecord(false); wantOff |= 1u; }
        if (target[p_overdub] >= 0.5f) { target[p_overdub] = 0; wantOff |= 2u; }
        if (target[p_loop_play] >= 0.5f && loop.count() > 0) { target[p_loop_play] = 0; wantOff |= 4u; }
    }

    bool gateOpen() const { return !killed && (nHeld > 0 || (sustainPedal && pedalHold) || (target[p_swell] >= 0.5f && played)); }

    void retune(bool snap)
    {
        const int note = mapKey(curKey < 0 ? 60 : curKey & 127, (int)target[p_root], (int)target[p_scale], (int)std::lround(target[p_index]));
        targetHz = 440.0f * std::pow(2.0f, (clampf((float)note, 0, 127) - 69.0f) / 12.0f);
        if (snap) hz = targetHz;
    }

    void finishRecord(bool play)
    {
        const int i = loop.stopRecord();
        if (i >= 0) {
            target[p_scroll] = (float)(i + 1); wantScroll = i + 1;
            if (play) { target[p_loop_play] = 1; wantPlayOn = true; }
        }
        statusChanged = true;
    }

    // --------------------------------------------------------------------------------------------------------------
    void buttons()
    {
        const bool rec = target[p_rec] >= 0.5f;
        const int sel = (int)clampf(std::lround(target[p_scroll]) - 1.0f, 0, kSplices - 1);
        if (rec && !recWas) {
            full = !loop.startRecord(sel);
            if (full) { target[p_rec] = 0; wantOff |= 1u; }
            statusChanged = true;
        } else if (!rec && recWas && loop.recSplice >= 0) {
            finishRecord(true);
        }
        recWas = target[p_rec] >= 0.5f;
        const bool clr = target[p_clear_splice] >= 0.5f, all = target[p_clear_all] >= 0.5f;
        if (clr && !clearWas) { loop.clear(sel); full = false; wantOff |= 8u; statusChanged = true; }
        if (all && !allWas) {
            loop.clearAll(); full = false; wantOff |= 16u; statusChanged = true;
            target[p_scroll] = 1; wantScroll = 1;
            if (target[p_rec] >= 0.5f) { target[p_rec] = 0; recWas = false; wantOff |= 1u; }
        }
        clearWas = clr; allWas = all;

        // one strip at a time: the new one starts before the old one lets go, so GLIDE slides between them
        const uint32_t now = strips(), down = now & ~stripWas, up = stripWas & ~now;
        stripWas = now; stale &= now;
        for (int i = 0; i < kStrips; ++i) {
            if (!(down & (1u << i))) continue;
            noteOn(kStripKey + i, 0.8f);
            for (int j = 0; j < kStrips; ++j) {
                if (j == i || !(stripWas & (1u << j))) continue;
                release(kStripKey + j);
                target[p_strip1 + j] = 0; stripWas &= ~(1u << j); wantOff |= 0x100u << j;
            }
        }
        for (int i = 0; i < kStrips; ++i) if (up & (1u << i)) noteOff(kStripKey + i);
        if (sel != scrollSeen) { scrollSeen = sel; statusChanged = true; }
    }
    bool wantPlayOn = false;

    void driftStep(float dt)
    {
        for (auto& d : drift) {
            d.ph += dt * d.rate;
            if (d.ph >= 1) { d.ph = 0; d.from = d.to; d.to = rng.bi(); d.rate = 0.15f * std::pow(14.0f, rng.uni()); }
            const float x = d.ph * d.ph * (3 - 2 * d.ph);
            d.v = lerpf(d.from, d.to, x);
        }
    }

    float syncSeconds(int div) const { return kDivBeats[div] * 60.0f / (float)clampf((float)bpm, 30, 300); }

    void control(float* L, float* R, int n)
    {
        const float* t = target;
        const float dt = n / sr;
        if (panic && panicGain <= 0) {
            panic = false;
            echo.clear(); verb.clear(); lvl = lvl2 = 0; loop.playGain = loop.odGain = loop.tail = 0; loop.a.sp = loop.b.sp = -1;
            std::memset(firZ, 0, sizeof firZ); dc.clear();
        }
        buttons();

        // sources
        const int press = (int)t[p_press_to], wheelTo = (int)t[p_wheel_to];
        const float pr = pressure, wh = wheel;
        const bool invertOn = t[p_invert] >= 0.5f || (press == 5 && pr > 0.05f) || (wheelTo == 2 && wh > 0.05f);
        float width = t[p_drift] * 0.01f;
        if (t[p_invert] < 0.5f) width *= std::max(press == 5 ? pr : 0.0f, wheelTo == 2 ? wh : 0.0f);
        invertAmt = invertOn ? std::min(1.0f, invertAmt + dt / 0.03f) : std::max(0.0f, invertAmt - dt / 0.008f);   // release snaps back
        driftStep(dt);
        float dr[7];
        for (int i = 0; i < 7; ++i) dr[i] = drift[i].v * width * invertAmt;

        const float amt = t[p_drive_amt] * 0.01f;
        float drive = t[p_drive] >= 0.5f ? amt : 0.0f;
        if (press == 4) drive = std::max(drive, pr * amt);
        if (wheelTo == 0) drive = std::max(drive, wh * amt);
        drive = clampf(drive + 0.5f * dr[1], 0, 1);

        float flux = t[p_flux] * 0.05f;                                   // 0..5
        if (press == 3) flux += pr * 3.0f;
        if (wheelTo == 1) flux += wh * 3.0f;
        flux = clampf(flux + 2.5f * dr[2], 0, 5);
        const float index = flux * (1.0f + drive);                        // up to 10 with drive

        const float edge = clampf(t[p_edge] * 0.01f + 0.5f * dr[0], 0, 1);

        // pitch
        retune(false);
        const float gl = t[p_glide] * 0.01f;
        const float gk = gl <= 0 ? 1.0f : 1.0f - std::exp(-dt / (0.002f + 0.7f * gl * gl));
        hz *= std::pow(targetHz / hz, gk);
        const float f0 = clampf(hz * std::pow(2.0f, bendNorm * t[p_bend] / 12.0f), 8, 12000);
        float fm = (int)t[p_orbit_mode] == 0 ? f0 * orbitRatio(t[p_orbit]) : orbitHz(t[p_orbit]);
        fm = std::min(fm, 30000.0f);
        float idx = fm > 0 ? index : 0.0f;
        if (fm > 0) idx = std::min(idx, std::max(0.0f, (90000.0f - f0) / fm - 1.0f));     // nothing folds at 4x

        // articulation
        const bool open = gateOpen();
        const float vAmt = t[p_velocity] * 0.01f;
        float level = 1.0f - vAmt * (1.0f - vel);
        const bool levelPress = (press == 0 || press == 1);
        if (levelPress && pressed) level = clampf(0.45f * level + 0.65f * pr, 0, 1);
        const float aT = t[p_attack] * 0.001f, rT = t[p_release] * 0.001f;
        const float target_ = open ? level : 0.0f;
        const float ck = 1.0f - std::exp(-1.0f / (sr * std::max(0.0005f, (target_ > lvl ? aT : rT) / 3.0f)));

        const bool stacOn = t[p_stac] >= 0.5f || (wheelTo == 3 && wh > 0.05f);
        float blend = t[p_stac] >= 0.5f ? t[p_stac_blend] * 0.01f : 0.0f;
        if (wheelTo == 3) blend = std::max(blend, wh);
        if (!stacOn) blend = 0;
        float rate = t[p_stac_rate];
        const int div = (int)t[p_stac_sync];
        if (div > 0) rate = 1.0f / syncSeconds(div);
        else if (press == 0 || press == 2) rate = std::min(30.0f, rate * (1.0f + 2.0f * pr));
        const float decK = std::exp(-1.0f / (sr * t[p_cycle] * 0.001f / 4.0f));
        const float atkStep = 1.0f / (0.0025f * sr), cornerK = 1.0f - std::exp(-1.0f / (0.0015f * sr));

        // echo and reverb
        const int edv = (int)t[p_echo_sync];
        const float secs = edv > 0 ? syncSeconds(edv) : t[p_time] * 0.001f;
        echo.target = clampf(secs, 0.02f, 2.2f) * sr;
        float rep = t[p_repeat] * 0.01f;
        if (wheelTo == 4) rep = std::max(rep, wh);
        rep = clampf(rep + 0.3f * dr[6], 0, 1);
        const float fb = rep * 1.3f;
        verb.set(t[p_sustain] * 0.01f + 0.4f * dr[3], t[p_form] * 0.01f + 0.5f * dr[4], t[p_walls] * 0.01f + 0.5f * dr[5]);
        const float em = t[p_echo_mix] * 0.01f, vm = t[p_space_mix] * 0.01f;
        const float eDry = std::min(1.0f, 2.0f - 2.0f * em), eWet = std::min(1.0f, 2.0f * em);
        const float vDry = std::min(1.0f, 2.0f - 2.0f * vm), vWet = std::min(1.0f, 2.0f * vm);

        // looper
        const float b = t[p_blend] * 0.01f;
        const float bIn = std::min(1.0f, 2.0f - 2.0f * b), bOut = std::min(1.0f, 2.0f * b);
        const float travel = t[p_travel] * 0.01f;
        const float speed = std::pow(2.0f, std::lround(t[p_speed]) / 12.0f);
        loop.control(n, travel, speed, rng);
        const int sel = (int)clampf(std::lround(t[p_scroll]) - 1.0f, 0, kSplices - 1);
        const bool run = t[p_loop_play] >= 0.5f;
        const bool dub = t[p_overdub] >= 0.5f && loop.recSplice < 0;
        const float start = t[p_start] * 0.01f, end = t[p_end] * 0.01f;
        const int routing = (int)t[p_routing];
        const float vol = t[p_volume] * 0.01f;
        const float wd = t[p_width] * 0.01f;

        // ---- the voice, four times oversampled -------------------------------------------------------------------
        const float inc = f0 / (sr * kOver), incM = fm / (sr * kOver);
        const float sq = clampf(sr / (f0 * 7.0f), 1.4f, 9.0f), sqNorm = 1.0f / std::tanh(sq);
        const float s = 0.01f, sm = 1.0f / (0.006f * sr);
        if (snap) {
            snap = false;
            fbNow = fb; echoMixNow = echo2 = eWet; verbMixNow = verb2 = vWet; dryNow = dry2 = eDry; dryVNow = dryV2 = vDry;
            blendIn = bIn; blendOut = bOut; widthNow = wd; volNow = vol2 = vol; driveNow = drive; fluxNow = idx; edgeNow = edge;
            echo.delay = echo.target;
        }
        float vox[kBlock];
        const bool sounding = open || lvl > 1e-5f || lvl2 > 1e-5f;
        for (int i = 0; i < n; ++i) {
            driveNow += (drive - driveNow) * s;
            fluxNow += (idx - fluxNow) * s;
            edgeNow += (edge - edgeNow) * s;
            float y = 0;
            if (sounding) {
                // high and bright notes are driven less, so their harmonics do not fold back
                const float kt = clampf(1400.0f / (f0 + fluxNow * std::min(fm, 6000.0f)), 0.12f, 1.0f);
                const float g = 1.0f + 0.4f * driveNow * kt, asym = 0.05f * driveNow * kt, ix = fluxNow / (2.0f * kPi);
                const float wet = std::min(1.0f, driveNow * 3.0f);
                for (int o = 0; o < kOver; ++o) {
                    phC += inc; if (phC >= 1) phC -= 1;
                    phM += incM; if (phM >= 1) phM -= 1;
                    const float ph = phC + ix * sine(phM);
                    float x = sine(ph);
                    if (edgeNow > 0.001f) {
                        const float u = ph + 16.75f;
                        const float tri = 4.0f * std::fabs(u - (float)(int)u - 0.5f) - 1.0f;
                        if (edgeNow <= 0.5f) x = lerpf(x, tri, edgeNow * 2);
                        else {                                          // square: the sine pushed into a soft limit
                            const float a = sq * x, a2 = a * a;
                            const float sat = std::fabs(a) >= 3.0f ? std::copysign(1.0f, a) : a * (27.0f + a2) / (27.0f + 9.0f * a2);
                            x = lerpf(tri, sat * sqNorm * 0.85f, edgeNow * 2 - 1);
                        }
                    }
                    if (wet > 0.001f) {                               // eight soft stages, each more lopsided
                        float d = x;
                        for (int k = 0; k < 8; ++k) {
                            const float bias = asym * (float)(k + 1) * 0.5f;
                            const float u = d * g + bias;
                            d = u / std::sqrt(1.0f + u * u) - bias / std::sqrt(1.0f + bias * bias);
                        }
                        x = lerpf(x, d * 0.9f, wet);
                    }
                    firZ[firW] = firZ[firW + kFir] = x;
                    firW = (firW + 1) & (kFir - 1);
                }
                const float* z = firZ + firW;
                for (int k = 0; k < kFir; ++k) y += z[k] * firC[k];
                y = dc.high(y);
            }
            lvl += (target_ - lvl) * ck;
            if (lvl < 1e-6f && target_ == 0) lvl = 0;
            // repeat envelope
            stacPhase += rate / sr;
            if (stacPhase >= 1) { stacPhase -= std::floor(stacPhase); stacAtk = 1; }
            if (stacAtk > 0) { stacEnv += atkStep; if (stacEnv >= 1) { stacEnv = 1; stacAtk = 0; } }
            else stacEnv *= decK;
            stacMix += (blend - stacMix) * 0.005f;
            lvl2 += (lvl - lvl2) * cornerK;                 // no corner where the level starts to move
            vox[i] = y * lvl2 * lerpf(1.0f, stacEnv, stacMix) * 0.5f;
        }

        // ---- looper, echo, reverb --------------------------------------------------------------------------------
        for (int i = 0; i < n; ++i) {
            fbNow += (fb - fbNow) * s;
            echoMixNow += (eWet - echoMixNow) * sm; echo2 += (echoMixNow - echo2) * sm;
            verbMixNow += (vWet - verbMixNow) * sm; verb2 += (verbMixNow - verb2) * sm;
            blendIn += (bIn - blendIn) * s;
            blendOut += (bOut - blendOut) * s;
            dryNow += (eDry - dryNow) * sm; dry2 += (dryNow - dry2) * sm;
            dryVNow += (vDry - dryVNow) * sm; dryV2 += (dryVNow - dryV2) * sm;
            float x = vox[i];
            float sig;
            if (routing == 0) {
                const float lp = loop.play(sel, run, dub, x, start, end, travel);
                const float mix = x * blendIn + lp * blendOut;
                if (loop.recSplice >= 0 && !loop.record(x + lp * blendOut)) stopFull();
                const float d = echo.run(mix, fbNow);
                sig = mix * dry2 + d * echo2;
            } else {
                const float d = echo.run(x, fbNow);
                const float in = x * dry2 + d * echo2;
                const float lp = loop.play(sel, run, dub, in, start, end, travel);
                if (loop.recSplice >= 0 && !loop.record(in + lp * blendOut)) stopFull();
                sig = in * blendIn + lp * blendOut;
            }
            float wl, wr;
            verb.run(sig, wl, wr);
            float l = sig * dryV2 + wl * verb2 * 0.42f;
            float r = sig * dryV2 + wr * verb2 * 0.42f;
            widthNow += (wd - widthNow) * s;
            const float m = 0.5f * (l + r), sd = 0.5f * (l - r) * widthNow;
            l = m + sd; r = m - sd;
            volNow += (vol - volNow) * sm; vol2 += (volNow - vol2) * sm;
            const float gain = vol2 * vol2 * 2.4f;
            if (panic) {
                panicGain -= 1.0f / (0.02f * sr);
                if (panicGain < 0) panicGain = 0;
            } else if (panicGain < 1) panicGain = std::min(1.0f, panicGain + 1.0f / (0.002f * sr));
            L[i] = ceiling(l * gain * panicGain);
            R[i] = ceiling(r * gain * panicGain);
        }

        statusClock += n;
        if (statusClock >= (int)(sr * 0.25f)) {
            statusClock = 0;
            if (loop.recSplice >= 0) statusChanged = true;
        }
    }

    void stopFull()
    {
        full = true;
        finishRecord(true);
        target[p_rec] = 0; recWas = false; wantOff |= 1u;
    }

    static inline float ceiling(float x)
    {
        const float m = std::fabs(x);
        if (m > 0.75f) x = std::copysign(0.75f + 0.23f * std::tanh((m - 0.75f) / 0.23f), x);
        return x;
    }

    void process(float* L, float* R, int n)
    {
        for (int done = 0; done < n; done += kBlock) control(L + done, R + done, std::min(kBlock, n - done));
    }
};

}  // namespace dz
