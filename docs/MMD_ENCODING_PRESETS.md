# FFmpeg Presets for MMD and 3D Anime Renders

## Status

Added in `1.22.0`. These are the source specification for the `mmd_*` preset
IDs. They cover MikuMikuDance (MMD) videos and similar 3D anime-style renders:
Koikatsu, Honey Select, Blender toon renders, VRChat and VRoid captures. The
queue, safety, stream copying, and validation rules are the same as for every
other preset: audio, subtitles, chapters, metadata, and attachments are
copied, the source is kept, and an output that is not smaller than its source
is skipped.

Every argument set below was run end to end through `samesame-transcode`
(encode, probe, full decode validation) with FFmpeg 2026-06 and an RTX 5070 Ti,
on a synthetic 1080p60 RGB UT Video AVI (the format MMD exports) and on an
H.264 MKV with cover art, and measured on one real MMD video (see
[Measurements](#measurements)). Raw exports are not yet measured:
**test on one of your own files first**.

## Why 3D anime renders need their own settings

They sit between anime and gameplay:

- **Toon outlines** behave like anime line art, so SAO stays off and
  deblocking is lighter (`no-sao=1:deblock=-1,-1`).
- **Soft 3D shading, bloom, glow, and dark stages** are smooth gradients that
  band easily, so every preset is 10-bit, x265 uses `aq-mode=3`, and NVENC
  uses spatial and temporal AQ. CRF/CQ is one or two steps lower than the
  anime and game presets.
- **Sparkles, particles, hair, and fast dance motion** lose detail when the
  encoder smooths them, so x265 adds `psy-rdoq=1.0` to the gameplay
  `psy-rd=1.5`, and uses up to 8 B-frames for long smooth camera moves.
- **Frame rate is never forced**, so 60 fps renders stay 60 fps. There is no
  grain to keep or synthesize.

### Colour: RGB exports

MMD saves video as RGB AVI (uncompressed or UT Video). FFmpeg converts RGB to
YUV with the BT.601 matrix by default and leaves the result untagged, and
players show untagged HD video as BT.709. Reds and skin tones then shift:
pure red comes back as `255,23,0`. Every `mmd_*` preset therefore converts
and tags explicitly:

```
-vf scale=out_color_matrix=bt709:out_range=tv,setparams=color_primaries=bt709:color_trc=bt709:colorspace=bt709:range=tv
```

Measured: a red RGB source returns as `252,0,0` (10-bit 4:2:0 rounding).
A YUV source is not re-matrixed: tagged BT.709 and untagged H.264 both pass
through with the same colour. Two limits follow from tagging everything
BT.709:

- an **untagged standard-definition** (480p/576p) source, which players would
  treat as BT.601, is now tagged BT.709 and shifts slightly; use another
  preset for old SD clips;
- the presets are **SDR only**; MMD does not produce HDR.

An alpha channel (RGBA export) is dropped, as by every 4:2:0 preset.

## Presets

| Preset ID | Encoder | Key settings | Use when |
| --- | --- | --- | --- |
| `mmd_x265_balanced` | `libx265` | CRF 21, `slow`, MMD params, 10-bit | **Default for MMD** on CPU |
| `mmd_svtav1` | `libsvtav1` | CRF 34, preset 4, `tune=0:enable-qm=1`, 10-bit | Smallest files on CPU; needs an AV1 player |
| `mmd_av1_nvenc` | `av1_nvenc` | CQ 24, `p7`, `hq`, multipass fullres, lookahead 32, spatial+temporal AQ, `p010le` | Fast on RTX 40/50 |
| `mmd_hevc_nvenc` | `hevc_nvenc` | CQ 22, `p7`, `hq`, multipass fullres, lookahead 32, spatial+temporal AQ, `main10`, `p010le` | Fast on any NVIDIA GPU, plays everywhere HEVC does |

All four start with the colour filter above. `mmd_x265_balanced` uses these
x265 parameters:

```
aq-mode=3:psy-rd=1.5:psy-rdoq=1.0:no-sao=1:deblock=-1,-1:bframes=8
```

## Measurements

One real sample: a YouTube MMD short, 43 s, 720x1280, 30 fps, H.264 Main at
2.3 Mb/s (13.1 MB), glossy toon shading, bloom text, dark stage. VMAF is
against that source (mean, and the 5th-percentile frame); RTX 5070 Ti.

| Encode | Size | Video | Time | VMAF | 5% low |
| --- | ---: | ---: | ---: | ---: | ---: |
| `mmd_x265_balanced` (CRF 21) | 44.6 MB | 8.3 Mb/s | 50 s | 99.81 | 98.57 |
| `mmd_av1_nvenc` (CQ 24) | 46.0 MB | 8.5 Mb/s | 3 s | 99.82 | 98.47 |
| `mmd_hevc_nvenc` (CQ 22) | 38.7 MB | 7.2 Mb/s | 4 s | 99.64 | 97.09 |
| `mmd_svtav1` at CRF 27 (first draft) | 57.6 MB | 10.7 Mb/s | 14 s | 99.66 | 98.07 |
| `mmd_svtav1` at CRF 34 (shipped) | 35.7 MB | 6.6 Mb/s | 19 s | 99.16 | 95.41 |
| `anime_x265_balanced` (CRF 22) | 41.9 MB | 7.8 Mb/s | 48 s | 99.72 | 97.60 |
| `game_x265_balanced` (CRF 22) | 41.5 MB | 7.7 Mb/s | 47 s | 99.72 | 97.67 |
| `video_x265_compact` (CRF 24) | 31.9 MB | 5.9 Mb/s | 15 s | 98.70 | 92.89 |
| MMD x265 params at CRF 30 | 17.7 MB | 3.3 Mb/s | 40 s | 96.06 | 88.82 |
| MMD x265 params at CRF 33 | 12.2 MB | 2.3 Mb/s | 36 s | 89.75 | 82.53 |
| MMD AV1 NVENC params at CQ 42 | 10.4 MB | 1.9 Mb/s | 3 s | 86.02 | 80.24 |

What it shows:

- **Web downloads are not worth re-encoding.** Every preset roughly tripled
  this file; SameSame discards such an output and keeps the source. Matching
  the source size takes x265 CRF 33, at a visible loss (VMAF ~90).
- The MMD x265 parameters lift the worst frames (5% low 98.57 against anime's
  97.60) for ~6% more size.
- `mmd_av1_nvenc` matches `mmd_x265_balanced` in size and quality about 17
  times faster.
- SVT-AV1 at CRF 27 was the largest file of all, so the compact preset ships at
  CRF 34: about 20% smaller than x265 at gameplay-preset quality. `tune=0`
  favours perceived sharpness over VMAF, so VMAF understates it slightly.

The compression verdict predicted a ~66% saving for this file. It still said
*Skip*, but only because the file is small; see the open item in
`STATUS.md`.

## Notes

- **Raw exports shrink the most.** An uncompressed or UT Video AVI is
  hundreds of megabytes per minute; any preset turns it into a small fraction.
  Web downloads (YouTube, Niconico, iwara) are already compressed hard and
  usually grow instead (see Measurements).
- **The compression verdict** rates 3D renders between anime and gameplay
  (reference 2.7 Mb/s for an efficient 1080p AV1 encode, before the frame-rate
  correction).
- **CRF/CQ scales differ per encoder**; see the notes in
  `FILM_ENCODING_PRESETS.md`.
