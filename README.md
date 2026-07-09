# Vowel Voice Banks — VocalSet

Short, uniform, game-ready **vowel clips** (`a e i o u`) for **20 professional
singers** — 9 female, 11 male — derived from the **VocalSet** singing dataset.
Built for text-to-voice / *Animalese*-style dialogue engines, where a script
strings tiny vowel sounds together as text prints on screen.

> **Live preview:** enable GitHub Pages for this repo (see below), then open
> `https://mblackman.github.io/vocalset-vowel-voicebanks/` to audition every voice in the browser.

Each of the **100 clips** (20 singers × 5 vowels) is:

- **80 ms** long — identical across every clip
- cut from the **steady state** of a sustained "long straight" tone (no attack, no
  release, no vibrato) — found automatically from the signal's energy envelope
- **micro-faded** 3 ms in/out to true zero — click-free when played back-to-back
- **peak-normalized** to −1 dBFS — every vowel is equally loud
- **16-bit / 44.1 kHz mono PCM `.wav`** — uncompressed, no MP3 artifacts

## Layout

```
voicebanks/
├── female/  f1/  a.wav e.wav i.wav o.wav u.wav      (9 singers)
└── male/    m1/  a.wav e.wav i.wav o.wav u.wav      (11 singers)

manifest.json          index of singers, vowels, params (used by the preview site)
make_voicebanks.py     the processing script (re-run to regenerate/retune)
index.html             the GitHub Pages preview site
source/                the VocalSet source tokens + attribution
```

Pick and choose whichever singers you like — every `female/f#` and `male/m#`
folder is a complete, self-contained 5-vowel bank (the build script only banks a
singer if every vowel is present).

Singer ids come straight from VocalSet's anonymized labels (`f1`–`f9`,
`m1`–`m11`); their voice types (soprano, tenor, bass, …) are listed in
[`source/vocalset/README-vocalset.txt`](source/vocalset/README-vocalset.txt).

## Vowel mapping

The banks use the five sung "pure" vowels — the same `a e i o u` you'd hear in
Italian solfège, maximally distinct and clean.

| Letter | IPA | As in |
|:------:|:---:|:------|
| **a**  | /a/ | f**a**ther |
| **e**  | /ɛ/ | b**e**d |
| **i**  | /i/ | s**ee** |
| **o**  | /o/ | g**o** |
| **u**  | /u/ | b**oo**t |

## Using the clips

The files are plain 16-bit/44.1 kHz mono WAVs — usable in any engine or DAW.

**Straight from the preview site** — shift-click any vowel pad to save that
clip, or hit a singer's **⬇ zip** button to download their complete bank.
There's also a type-to-speak box: type anything and hear the last voice you
tapped "read" it, Animalese-style.

**Unity**
1. Drop a `voicebanks/<group>` folder into `Assets/`.
2. Per clip (or via a preset): **Load Type → Decompress On Load**,
   **Compression Format → PCM**, keep **Preload Audio Data** on (these are 80 ms
   one-shots, so preloading gives zero-latency triggering).
3. Map typed characters to `AudioClip`s and play them in sequence as text prints.

`manifest.json` gives you the full singer/vowel index for building banks in code.

## Regenerating / retuning the clips

`make_voicebanks.py` is pure Python 3 (≥ 3.6) standard library — no ffmpeg, numpy,
or other dependencies. It's a command-line tool, so you can reshape the sound
without editing any code:

```bash
python3 make_voicebanks.py                 # rebuild the defaults
python3 make_voicebanks.py --help          # see every option
```

Everything about the processing is a flag:

| Flag | What it does | Default |
|------|--------------|:-------:|
| `--target-ms` | clip length in ms (try `60` snappier, `100` fuller) | `80` |
| `--fade-ms` | micro-fade in/out length | `3` |
| `--normalize` | `peak`, `rms` (loudness-matched), or `none` | `peak` |
| `--norm-dbfs` | normalization target in dBFS | `-1.0` |
| `--sample-rate` | output rate in Hz (`0` keeps native 44.1 kHz) | `0` |
| `--floor` | sustain threshold (fraction of peak RMS) for steady-state detection | `0.6` |
| `--vowels` | `all` (5 vowels) or a subset, e.g. `a,i,u` | `all` |
| `--groups` | subset of `female,male` | both |
| `--out` / `--manifest` / `--data` | input/output paths | in-repo |
| `--verify` | scan the output and print duration/peak/edge stats | off |

Some recipes:

```bash
# snappier + quieter + resampled, female voices only, and check the result
python3 make_voicebanks.py --target-ms 60 --norm-dbfs -3 --sample-rate 22050 \
    --groups female --verify

# loudness-matched banks for every singer
python3 make_voicebanks.py --normalize rms --norm-dbfs -20

# just three vowels, into a separate folder (leaves the defaults intact)
python3 make_voicebanks.py --vowels a,i,u \
    --out voicebanks-aiu --manifest manifest-aiu.json
```

**Want to tweak a single clip by hand?** The exported files are ordinary
16-bit WAVs — just open one in [Audacity](https://www.audacityteam.org/) (or any
editor) and re-fade, re-trim, or pitch it however you like.

**Prefer to script it?** The module is importable — `read_wav`,
`find_steady_center`, `extract_window`, `apply_fade`, `normalize`, `resample`,
`process_token`, and `build` are all public:

```python
import make_voicebanks as mvb
samples, sr = mvb.read_wav("voicebanks/female/f1/i.wav")
louder = mvb.normalize(samples, "rms", -16.0)
mvb.write_wav("f1-i-loud.wav", louder, sr)
```

## Local preview

The preview page loads the `voicebanks/` files over HTTP, so serve the folder
rather than opening `index.html` from disk:

```bash
python3 -m http.server 8000
# then open http://localhost:8000/
```

## Publishing to GitHub Pages

1. Push this repo to GitHub.
2. **Settings → Pages → Build and deployment → Source: Deploy from a branch**,
   branch `main`, folder `/ (root)`, then **Save**.
3. Your preview goes live at `https://mblackman.github.io/vocalset-vowel-voicebanks/`.

(`.nojekyll` is included so the files are served as-is.)

## Attribution

Recordings from:

> Wilkins, J., Seetharaman, P., Wahl, A., & Pardo, B. (2018).
> *VocalSet: A Singing Voice Dataset.*
> Proceedings of the 19th International Society for Music Information Retrieval
> Conference (ISMIR 2018).

Source record (v1.2): <https://zenodo.org/records/1442513>. See
[`source/ATTRIBUTION.md`](source/ATTRIBUTION.md) for full provenance.

## License & usage terms

**The code and site** — `make_voicebanks.py`, `index.html`, `manifest.json`, and
the arrangement of the processed banks — are **MIT licensed** ([LICENSE](LICENSE)):
use them for anything.

**The recordings** (and therefore the processed clips in `voicebanks/`) come from
VocalSet and are licensed **Creative Commons Attribution 4.0 International
([CC BY 4.0](https://creativecommons.org/licenses/by/4.0/))**. You may use them
for **any purpose, including commercially**, provided you:

1. **give appropriate credit** — cite the VocalSet paper above and name the authors;
2. **link to the license** — https://creativecommons.org/licenses/by/4.0/; and
3. **indicate that changes were made** — these clips are cut, faded and normalized
   from the originals.

A single credit line in your game's credits/attribution screen covers this, for
example:

> Contains audio adapted from *VocalSet: A Singing Voice Dataset* (Wilkins,
> Seetharaman, Wahl & Pardo, 2018), used under CC BY 4.0. Clips were trimmed,
> faded and loudness-normalized.
