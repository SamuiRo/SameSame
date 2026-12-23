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
H.264 MKV with cover art, and measured on two real MMD videos (see
[Measurements](#measurements)). Raw RGB AVI exports are not yet measured:
**test on one of your own files first**.

## Why 3D anime renders need their own settings

They sit between anime and gameplay:

- **Toon outlines** behave like anime line art, so SAO stays off and
  deblocking is lighter (`no-sao=1:deblock=-1,-1`).
- **Soft 3D shading, bloom, glow, and dark stages** are smooth gradients that
  band easily, so every preset is 10-bit, x265 uses `aq-mode=3`, and NVENC
  uses spatial and temporal AQ. CRF/CQ values were chosen by measurement
  (below), so that both NVENC presets land near the x265 one in quality.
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
| `mmd_av1_nvenc` | `av1_nvenc` | CQ 34, `p7`, `hq`, multipass fullres, lookahead 32, spatial+temporal AQ, `p010le` | Fast on RTX 40/50 |
| `mmd_hevc_nvenc` | `hevc_nvenc` | CQ 28, `p7`, `hq`, multipass fullres, lookahead 32, spatial+temporal AQ, `main10`, `p010le` | Fast on any NVIDIA GPU, plays everywhere HEVC does |

All four start with the colour filter above. `mmd_x265_balanced` uses these
x265 parameters:

```
aq-mode=3:psy-rd=1.5:psy-rdoq=1.0:no-sao=1:deblock=-1,-1:bframes=8
```

## Which one to choose

The same guidance and the measured table are in the GUI: hover a preset in the
open list, or the **?** beside it.

- **`mmd_av1_nvenc`** for everyday use on an RTX 40/50. Its quality is within
  0.1-0.2 VMAF of x265, which is not visible, at roughly a tenth of the time.
- **`mmd_x265_balanced`** for favourites you archive, or devices that play HEVC
  but not AV1. The extra time buys a file about 20-25% smaller and slightly
  cleaner gradients, not a visibly better picture.
- **`mmd_svtav1`** when size matters most: smaller and faster than x265, but
  fine noise and texture are smoothed more.
- **`mmd_hevc_nvenc`** on NVIDIA GPUs without AV1 encoding, or for devices that
  cannot play AV1.

NVENC is a dedicated block on the GPU: very fast, but it tries fewer ways to
compress each frame, so it needs more data for the same quality. x265 searches
much further on the CPU, which is slow at 4K60.

## Measurements

RTX 5070 Ti. VMAF is against the source: the mean, and the 5th-percentile frame.

### Heavy export: 4K60 H.264 at 63 Mb/s

An editor export (MainConcept H.264, 3840x2160, 60 fps, 191 s, 1.52 GB): dark
night sky, reflections, long hair, moving camera. Three 10-second segments
(at 30, 90 and 150 s), VMAF 4K model. CAMBI measures banding, lower is better;
the 8-bit source itself scores 5.87.

| Encode | Video | Of source | Speed | VMAF | 5% low | CAMBI |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `mmd_x265_balanced` (CRF 21) | 19.0 Mb/s | 30% | 5 fps | 99.23 | 97.50 | 0.46 |
| `mmd_av1_nvenc` (CQ 34, shipped) | 24.1 Mb/s | 38% | 46 fps | 99.13 | 97.30 | 1.99 |
| `mmd_hevc_nvenc` (CQ 28, shipped) | 28.0 Mb/s | 44% | 35 fps | 98.98 | 97.21 | 1.38 |
| `mmd_svtav1` (CRF 34) | 10.3 Mb/s | 16% | 15 fps | 97.50 | 95.50 | 2.11 |
| `anime_x265_balanced` (CRF 22) | 16.5 Mb/s | 26% | 8 fps | 98.98 | 97.21 | 0.66 |
| AV1 NVENC at CQ 24 (first draft) | 40.7 Mb/s | 64% | 55 fps | 99.74 | 98.51 | 1.78 |
| AV1 NVENC at CQ 38 | 16.2 Mb/s | 25% | 55 fps | 98.12 | 96.04 | 2.09 |
| HEVC NVENC at CQ 22 (first draft) | 32.6 Mb/s | 51% | 35 fps | 98.88 | 96.87 | 1.24 |
| HEVC NVENC at CQ 30 | 20.6 Mb/s | 32% | 35 fps | 98.18 | 96.19 | 1.57 |

- **The first NVENC values were too high.** AV1 at CQ 24 and CQ 28 both ended
  at ~40 Mb/s, a rate ceiling; with the ceiling lifted CQ 24 wrote 71 Mb/s,
  more than the source. HEVC at CQ 22 was capped too, and scored no better
  than CQ 28.
- x265 is the most efficient at this quality and bands least, but runs at
  ~5 fps on 4K. AV1 NVENC is about 9 times faster for a ~27% larger file.
- In a 1:1 frame comparison outlines, jewellery and colour matched the source.
  Fine render noise on sky and skin is smoothed, most in SVT-AV1.

The whole 1.52 GB file through `samesame-transcode`, validation included:

| Preset | Output | Saved | Total time |
| --- | ---: | ---: | ---: |
| `mmd_av1_nvenc` | 597 MB | 61% | 3 min 7 s |
| `mmd_hevc_nvenc` | 686 MB | 55% | 5 min 10 s |
| `mmd_svtav1` | 249 MB | 84% | 8 min 57 s |

### Web download: 720p H.264 at 2.3 Mb/s

Measured before the NVENC values above were raised; the table names the
CRF/CQ used. The sample: a YouTube MMD short, 43 s, 720x1280, 30 fps, H.264 Main at
2.3 Mb/s (13.1 MB), glossy toon shading, bloom text, dark stage.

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
- AV1 NVENC at CQ 24 matched x265 in size and quality here, 17 times faster.
  That did not hold on the 4K export, hence the higher CQ now.
- SVT-AV1 at CRF 27 was the largest file of all, so the compact preset ships at
  CRF 34: about 20% smaller than x265 at gameplay-preset quality. `tune=0`
  favours perceived sharpness over VMAF, so VMAF understates it slightly.

### The verdict

The anime ratios misjudged both files: they promised a ~66% saving on the web
short and called the 4K export *Skip* (11% with x265, really 70%). H.264 and
older sources now use a separate curve for the `mmd` family, drawn through
these two points: a heavy export is *Worth it*, a compressed web copy is
*Skip* at any length. Between the two it is an interpolation. Other
families are unchanged.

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
