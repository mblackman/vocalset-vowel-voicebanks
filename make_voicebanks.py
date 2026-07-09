#!/usr/bin/env python3
"""
Build short, uniform vowel voice banks from the VocalSet singing dataset.

For every singer (female, male) this cuts a short, uniform clip out of the
steady part of each sustained vowel tone and processes it so the clips are
game-ready: consistent length, no leading silence, click-free edges, equal loudness.

The source tokens are VocalSet "long straight" tones — a single sustained pitch
per vowel with no vibrato — which makes them the cleanest steady-state vowels in
the set. Because each file is one long held vowel (not a word), the steady state
is found automatically from the signal's own energy envelope; there is no timing
file to read.

Per-clip processing:
  1. Find the sustain        -> the longest run above --floor x peak RMS
  2. Chop to a uniform length-> --target-ms, centered on the middle of that sustain
  3. Micro-fades in / out    -> --fade-ms linear ramp forced to true zero at both
                                edges, so clips play back-to-back without clicks.
  4. Normalize the volume    -> --normalize peak|rms|none at --norm-dbfs.
  5. (optional) resample     -> --sample-rate (0 keeps the native 44.1 kHz).
  6. Export uncompressed WAV -> 16-bit mono PCM.

Vowels are the five sung "pure" vowels a e i o u (/a ɛ i o u/).

Examples
--------
  # default banks (100 clips, 80 ms, -1 dBFS peak, native 44.1 kHz)
  python3 make_voicebanks.py

  # snappier, quieter, resampled, female voices only, and verify the result
  python3 make_voicebanks.py --target-ms 60 --norm-dbfs -3 --sample-rate 22050 \
      --groups female --verify

  # loudness-matched (RMS) banks for every singer
  python3 make_voicebanks.py --normalize rms --norm-dbfs -20

  # just three vowels, into a separate folder
  python3 make_voicebanks.py --vowels a,i,u --out voicebanks-aiu --manifest manifest-aiu.json

Run `python3 make_voicebanks.py --help` for the full option list.

The functions below (read_wav, find_steady_center, extract_window, apply_fade,
normalize, resample, process_token, build) are importable, so this doubles as a
small library. Standard library only — no ffmpeg / numpy / other dependencies.
"""

import wave
import array
import os
import re
import sys
import json
import math
import argparse

# The five sung "pure" vowels: letter -> IPA + example word.
VOWEL_INFO = {
    "a": {"ipa": "a", "word": "father"},
    "e": {"ipa": "ɛ", "word": "bed"},
    "i": {"ipa": "i", "word": "see"},
    "o": {"ipa": "o", "word": "go"},
    "u": {"ipa": "u", "word": "boot"},
}
ALL_VOWELS = list(VOWEL_INFO.keys())

# output group -> (human label, singer-id prefix char in VocalSet's anon scheme)
GROUP_SRC = {"female": ("f",), "male": ("m",)}

SRC_RATE = 44100  # native sample rate of the VocalSet recordings

# VocalSet source filename, e.g. "f1_long_straight_a.wav" -> singer 'f1', vowel 'a'
NAME_RE = re.compile(r"^([fm]\d+)_.*_([aeiou])\.wav$", re.IGNORECASE)


# --------------------------------------------------------------------- io ---
def read_wav(path):
    """Return (samples as a list of ints, sample_rate). Expects mono 16-bit."""
    with wave.open(path, "rb") as w:
        assert w.getnchannels() == 1, "expected mono"
        assert w.getsampwidth() == 2, "expected 16-bit"
        sr = w.getframerate()
        raw = w.readframes(w.getnframes())
    a = array.array("h")
    a.frombytes(raw)
    if sys.byteorder == "big":       # WAV is little-endian
        a.byteswap()
    return list(a), sr


def write_wav(path, samples, sr):
    """Write a list of floats as 16-bit mono PCM (values clamped to int16)."""
    out = array.array("h", (max(-32768, min(32767, int(round(s)))) for s in samples))
    if sys.byteorder == "big":
        out.byteswap()
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(out.tobytes())


# ----------------------------------------------------------------- dsp ------
def frame_rms(x, sr, hop_ms=10.0):
    """Coarse RMS envelope: one value per `hop_ms` block. Returns (values, hop)."""
    hop = max(1, int(round(sr * hop_ms / 1000.0)))
    env = []
    for i in range(0, len(x) - hop + 1, hop):
        s = 0
        for j in range(i, i + hop):
            v = x[j]
            s += v * v
        env.append((s / hop) ** 0.5)
    return env, hop


def find_steady_center(x, sr, floor=0.6):
    """Index at the middle of the sustained tone.

    The sustain is the longest run of RMS frames at or above `floor` x the peak
    RMS, so the leading breath/attack and the trailing release are excluded.
    Returns the sample index at the middle of that run.
    """
    env, hop = frame_rms(x, sr)
    if not env:
        return len(x) // 2
    thr = max(env) * floor
    best_lo = best_len = cur_lo = cur_len = 0
    for k, r in enumerate(env):
        if r >= thr:
            if cur_len == 0:
                cur_lo = k
            cur_len += 1
            if cur_len > best_len:
                best_len, best_lo = cur_len, cur_lo
        else:
            cur_len = 0
    return (best_lo + best_len // 2) * hop


def extract_window(samples, sr, target_ms, floor=0.6):
    """Cut up to `target_ms` centered on the steady state of a sustained tone.

    Returns a list no longer than the target; a tone shorter than the target
    (rare) is returned whole and padded by the caller.
    """
    n = len(samples)
    L = int(round(target_ms / 1000.0 * sr))
    if L >= n:
        return samples[:]
    c = find_steady_center(samples, sr, floor)
    lo = c - L // 2
    lo = max(0, min(lo, n - L))
    return samples[lo:lo + L]


def resample(x, src, dst):
    """Linear-interpolation resample (dependency-free). Fine for short vowel clips;
    for archival-grade downsampling use a real resampler (sox/librosa)."""
    if src == dst or len(x) < 2:
        return x
    n_out = max(1, int(round(len(x) * dst / float(src))))
    if n_out < 2:
        return x[:1]
    ratio = (len(x) - 1) / (n_out - 1)
    out = []
    for j in range(n_out):
        pos = j * ratio
        i = int(pos)
        frac = pos - i
        out.append(x[i] * (1 - frac) + x[i + 1] * frac if i + 1 < len(x) else x[i])
    return out


def fit_length(x, length):
    """Trim or zero-pad (at the end) so the clip is exactly `length` samples."""
    if len(x) > length:
        return x[:length]
    return x + [0.0] * (length - len(x))


def apply_fade(x, sr, fade_ms):
    """Linear micro-fade in/out, forced to true zero at the first/last sample."""
    fn = min(int(round(fade_ms / 1000.0 * sr)), len(x) // 2)
    for i in range(fn):
        f = i / fn                          # i=0 -> 0.0 at the very edge
        x[i] *= f
        x[-1 - i] *= f
    return x


def normalize(x, mode, dbfs):
    """mode: 'peak' (peak -> dbfs), 'rms' (RMS -> dbfs, capped at -1 dBFS peak), 'none'."""
    if mode == "none" or not x:
        return x
    target = 32767.0 * (10.0 ** (dbfs / 20.0))
    peak = max(abs(s) for s in x) or 1.0
    if mode == "rms":
        rms = (sum(s * s for s in x) / len(x)) ** 0.5 or 1.0
        gain = target / rms
        ceiling = 32767.0 * (10.0 ** (-1.0 / 20.0))     # never clip
        gain = min(gain, ceiling / peak)
    else:  # peak
        gain = target / peak
    return [s * gain for s in x]


def process_token(inpath, P):
    """Full pipeline for one source file. Returns (samples, out_sr)."""
    samples, sr = read_wav(inpath)
    clip = extract_window(samples, sr, P.target_ms, P.floor)
    out_sr = P.sample_rate or sr
    if out_sr != sr:
        clip = resample(clip, sr, out_sr)
    # trim -> fade -> pad: the fade must land on the signal, not on the padding,
    # so a clip shorter than the target still ends in a ramp to zero
    length = int(round(P.target_ms / 1000.0 * out_sr))
    clip = clip[:length]
    clip = apply_fade(clip, out_sr, P.fade_ms)
    clip = fit_length(clip, length)
    clip = normalize(clip, P.normalize, P.norm_dbfs)
    return clip, out_sr


# --------------------------------------------------------------- build ------
def parse_vowels(spec):
    """'all' or 'a,i,u' -> ordered dict letter -> {ipa, word}."""
    if spec.strip().lower() == "all":
        letters = ALL_VOWELS
    else:
        letters = [v.strip() for v in spec.split(",") if v.strip()]
    out = {}
    for v in letters:
        if v not in VOWEL_INFO:
            raise SystemExit(f"unknown vowel {v!r}; choose from {ALL_VOWELS}")
        out[v] = dict(VOWEL_INFO[v])
    return out


def index_source(data_dir):
    """Scan the source dir -> {singer_id: {vowel: filepath}}."""
    idx = {}
    for f in os.listdir(data_dir):
        m = NAME_RE.match(f)
        if not m:
            continue
        singer, vowel = m.group(1).lower(), m.group(2).lower()
        idx.setdefault(singer, {})[vowel] = os.path.join(data_dir, f)
    return idx


def build(P):
    vowels = parse_vowels(P.vowels)
    src_index = index_source(P.data)
    manifest = {
        "name": "VocalSet vowel voice banks",
        "params": {"target_ms": P.target_ms, "fade_ms": P.fade_ms,
                   "normalize": P.normalize, "norm_dbfs": P.norm_dbfs,
                   "sample_rate_hz": P.sample_rate or SRC_RATE,
                   "steady_floor": P.floor, "bit_depth": 16, "channels": 1},
        "vowels": vowels,
        "groups": {},
        "attribution": {
            "dataset": "Wilkins, J., Seetharaman, P., Wahl, A., & Pardo, B. (2018). "
                       "VocalSet: A Singing Voice Dataset. ISMIR 2018.",
            "source": "https://zenodo.org/records/1442513",
            "license": "CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/)",
            "note": "Tokens are the 'long straight' sustained tones for each vowel.",
        },
    }
    total, missing, skipped = 0, [], []
    for group in P.groups:
        (prefix,) = GROUP_SRC[group]
        singers = sorted((s for s in src_index if s.startswith(prefix)),
                         key=lambda s: (s[0], int(s[1:])))
        kept = []
        for singer in singers:
            have = src_index[singer]
            # a singer is only banked if every requested vowel is present, so the
            # manifest never points at a clip that doesn't exist
            if any(v not in have for v in vowels):
                missing.extend(f"{singer}/{v}" for v in vowels if v not in have)
                skipped.append(f"{group}/{singer}")
                continue
            kept.append(singer)
            outdir = os.path.join(P.out, group, singer)
            os.makedirs(outdir, exist_ok=True)
            for v in vowels:
                clip, out_sr = process_token(have[v], P)
                write_wav(os.path.join(outdir, f"{v}.wav"), clip, out_sr)
                total += 1
        manifest["groups"][group] = {"count": len(kept), "speakers": kept,
                                     "vowels": list(vowels.keys())}
    manifest["total_clips"] = total
    os.makedirs(os.path.dirname(P.manifest) or ".", exist_ok=True)
    with open(P.manifest, "w") as fh:
        json.dump(manifest, fh, indent=2, ensure_ascii=False)
    return manifest, total, missing, skipped


def verify(out_dir):
    """Scan the output and print duration / peak / edge stats."""
    durs, peaks, edges, n = [], [], 0, 0
    for root, _, files in os.walk(out_dir):
        for f in sorted(files):
            if not f.endswith(".wav"):
                continue
            s, sr = read_wav(os.path.join(root, f))
            n += 1
            durs.append(len(s) / sr * 1000.0)
            peak = max((abs(x) for x in s), default=1) or 1
            peaks.append(20.0 * math.log10(peak / 32767.0))
            if s and (s[0] != 0 or s[-1] != 0):
                edges += 1
    if not n:
        print("verify: no clips found"); return
    print(f"verify: {n} clips | dur {min(durs):.1f}-{max(durs):.1f} ms | "
          f"peak {min(peaks):.2f}..{max(peaks):.2f} dBFS | non-zero-edge clips {edges}")


# ---------------------------------------------------------------- cli -------
def main(argv=None):
    here = os.path.dirname(os.path.abspath(__file__))
    ap = argparse.ArgumentParser(
        description="Build vowel voice banks from the VocalSet singing dataset.",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter)
    ap.add_argument("--data", default=os.path.join(here, "source", "vocalset"),
                    help="dataset dir (holds the VocalSet long-straight .wav tokens)")
    ap.add_argument("--out", default=os.path.join(here, "voicebanks"),
                    help="output dir for the voice banks")
    ap.add_argument("--manifest", default=os.path.join(here, "manifest.json"),
                    help="path to write the JSON manifest")
    ap.add_argument("--target-ms", type=float, default=80.0,
                    help="clip length in milliseconds")
    ap.add_argument("--fade-ms", type=float, default=3.0,
                    help="micro fade in/out length in milliseconds")
    ap.add_argument("--normalize", choices=["peak", "rms", "none"], default="peak",
                    help="loudness normalization mode")
    ap.add_argument("--norm-dbfs", type=float, default=-1.0,
                    help="normalization target in dBFS (peak target, or RMS target for --normalize rms)")
    ap.add_argument("--sample-rate", type=int, default=0,
                    help="output sample rate in Hz (0 = keep the native 44100)")
    ap.add_argument("--floor", type=float, default=0.6,
                    help="sustain threshold as a fraction of peak RMS (steady-state detector)")
    ap.add_argument("--vowels", default="all",
                    help="'all' or a comma-separated subset of a,e,i,o,u")
    ap.add_argument("--groups", default="female,male",
                    help="comma-separated subset of: female,male")
    ap.add_argument("--verify", action="store_true",
                    help="scan the output afterward and print duration/peak/edge stats")
    ap.add_argument("--quiet", action="store_true", help="suppress the summary")
    P = ap.parse_args(argv)

    P.groups = [g.strip() for g in P.groups.split(",") if g.strip()]
    bad = [g for g in P.groups if g not in GROUP_SRC]
    if bad:
        ap.error(f"unknown group(s) {bad}; choose from {list(GROUP_SRC)}")

    manifest, total, missing, skipped = build(P)
    if not P.quiet:
        print(f"Wrote {total} clips to {P.out}")
        for g in P.groups:
            print(f"  {g:6s}: {manifest['groups'][g]['count']:3d} singers "
                  f"x {len(manifest['groups'][g]['vowels'])} vowels")
        if missing:
            print(f"  WARNING: {len(missing)} missing source token(s): {missing[:10]}")
        if skipped:
            print(f"  WARNING: skipped {len(skipped)} incomplete bank(s): {skipped[:10]}")
    if P.verify:
        verify(P.out)


if __name__ == "__main__":
    main()
