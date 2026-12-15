"""Background music made from scratch (no third-party audio, so no licence to check): a light, warm loop.

    uv run --with numpy python scripts/make_bgm.py 162 submission/video/bgm.wav

Soft pad chords (Cmaj7 - Am7 - Fmaj7 - G6) at 96 bpm, a plucked arpeggio, a round bass and a quiet shaker.
Fades in and out; make_video.py --bgm mixes it under the narration and ducks it while someone speaks.
"""
from __future__ import annotations

import sys
import wave

import numpy as np

SR = 44100
BPM = 96
BEAT = 60 / BPM
BAR = 4 * BEAT
rng = np.random.default_rng(7)


def hz(midi: float) -> float:
    return 440.0 * 2 ** ((midi - 69) / 12)


def lowpass(x: np.ndarray, cut: float) -> np.ndarray:
    a = np.exp(-2 * np.pi * cut / SR)
    y = np.empty_like(x)
    acc = 0.0
    for i, v in enumerate(x):          # one-pole, fine for a few minutes of audio
        acc = (1 - a) * v + a * acc
        y[i] = acc
    return y


def env(n: int, att: float, rel: float) -> np.ndarray:
    t = np.arange(n) / SR
    e = np.minimum(1, t / att) if att > 0 else np.ones(n)
    tail = np.clip((n / SR - t) / rel, 0, 1)
    return e * tail


CHORDS = [  # (bass, chord tones), midi
    (36, [60, 64, 67, 71]),   # Cmaj7
    (33, [57, 60, 64, 67]),   # Am7
    (29, [53, 57, 60, 64]),   # Fmaj7
    (31, [55, 59, 62, 64]),   # G6
]


def render(seconds: float) -> np.ndarray:
    n = int(seconds * SR)
    pad, pluck, bass, shk = (np.zeros(n) for _ in range(4))
    bar_n = int(BAR * SR)
    for b in range(int(np.ceil(seconds / BAR)) + 1):
        root, tones = CHORDS[b % 4]
        s = b * bar_n
        if s >= n:
            break
        L = min(bar_n + int(0.6 * SR), n - s)
        t = np.arange(L) / SR
        # pad: detuned soft saws per tone
        chord = np.zeros(L)
        for m in tones:
            for det in (-0.06, 0.06):
                f = hz(m + det)
                ph = (t * f) % 1.0
                chord += (2 * ph - 1) * 0.5 + np.sin(2 * np.pi * f * t)
        pad[s:s + L] += chord * env(L, 0.5, 0.7)
        # bass: round sine on beats 1 and 3
        for k in (0, 2):
            bs = s + int(k * BEAT * SR)
            BL = min(int(1.8 * BEAT * SR), n - bs)
            if BL <= 0:
                continue
            tb = np.arange(BL) / SR
            bass[bs:bs + BL] += np.sin(2 * np.pi * hz(root + 12) * tb) * np.exp(-tb * 2.2) * env(BL, 0.01, 0.1)
        # pluck arpeggio in 8ths
        pattern = [0, 1, 2, 3, 2, 1, 2, 3]
        for k, idx in enumerate(pattern):
            ps = s + int(k * BEAT / 2 * SR)
            PL = min(int(0.9 * SR), n - ps)
            if PL <= 0:
                continue
            tp = np.arange(PL) / SR
            f = hz(tones[idx] + 12)
            tone = np.sin(2 * np.pi * f * tp) + 0.35 * np.sin(4 * np.pi * f * tp) + 0.1 * np.sin(6 * np.pi * f * tp)
            vel = 0.85 if k % 2 == 0 else 0.6
            pluck[ps:ps + PL] += tone * np.exp(-tp * 5.5) * vel
        # shaker on off-beats
        for k in range(8):
            if k % 2 == 0:
                continue
            ss = s + int(k * BEAT / 2 * SR)
            SL = min(int(0.08 * SR), n - ss)
            if SL <= 0:
                continue
            ts = np.arange(SL) / SR
            shk[ss:ss + SL] += rng.standard_normal(SL) * np.exp(-ts * 60)
    pad = lowpass(pad, 1400)
    shk = shk - lowpass(shk, 5000)                       # keep only the hiss
    mix = 0.10 * pad + 0.22 * pluck + 0.45 * bass + 0.05 * shk
    # simple stereo-ish width is not needed; mono is fine under a voice
    fade = np.ones(n)
    fi, fo = int(1.5 * SR), int(3.0 * SR)
    fade[:fi] = np.linspace(0, 1, fi)
    fade[-fo:] = np.linspace(1, 0, fo)
    mix *= fade
    return mix / (np.max(np.abs(mix)) + 1e-9) * 0.89


def main() -> int:
    seconds, out = float(sys.argv[1]), sys.argv[2]
    y = (render(seconds) * 32767).astype(np.int16)
    with wave.open(out, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(y.tobytes())
    print(f"{out}: {seconds:.1f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
