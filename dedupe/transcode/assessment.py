"""How raw a video is, and whether re-encoding it is likely to pay off.

The expected output is the source's own video bitrate times a ratio measured
on real encodes: a CRF encode keeps roughly as much as the source holds, so it
scales with the source rather than with a fixed per-resolution target. The
ratio depends on the source codec, on how heavily a modern-codec source was
encoded, and on resolution. The verdict then weighs both the share and the
absolute amount of space won. It is a triage aid for picking files, not a
promise: actual results depend on the content.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from enum import Enum

#: Video bitrate (bits/s) an efficient AV1 encode typically needs at 1920×1080
#: and ~24 fps, per content family. Anime's flat colour needs the least; film
#: grain and gameplay motion need more. 3D anime renders sit between: toon
#: shading is clean, but soft gradients, glow, and particles cost bits.
REFERENCE_1080P_BPS = {
    "anime": 2.2e6,
    "mmd": 2.7e6,
    "film": 3.2e6,
    "game": 3.5e6,
    "video": 3.0e6,
    "custom": 3.0e6,
}

#: How many more bits each output encoder needs than SVT-AV1 for the same look.
ENCODER_FACTOR = {
    "libsvtav1": 1.0,
    "av1_nvenc": 1.15,
    "libx265": 1.25,
    "hevc_nvenc": 1.45,
}

#: How many more bits each *source* codec needs than AV1 for the same look. A
#: source well above its own codec's efficient level is "raw"; one near it was
#: already encoded sensibly, so re-encoding mostly trades quality for space.
SOURCE_CODEC_FACTOR = {
    "av1": 1.0,
    "hevc": 1.4,
    "vp9": 1.4,
    "h264": 2.0,
    "vc1": 2.5,
    "mpeg4": 2.5,
    "msmpeg4v3": 2.5,
    "mpeg2video": 3.0,
    "mpeg1video": 3.5,
}
_DEFAULT_SOURCE_FACTOR = 2.0

#: Audio is copied unchanged by every preset, so its bytes stay in the output.
#: Used when the container reports no per-stream bitrate.
#: Share of the source's video bits that `anime_x265_balanced` (libx265
#: CRF 22, slow) keeps, measured on a real anime library (A-38): 33 full
#: episodes plus 36-second samples of 12 more files. H.264 BD and web rips at
#: 720p-1080p landed at 0.20-0.30 whatever their bitrate, so older codecs get
#: a flat ratio. Modern-codec sources (HEVC, VP9, AV1) depend on how heavily
#: they were encoded: near-transparent BD raws dropped to ~0.18, while
#: ordinary web HEVC kept 0.6-0.75 (see `_modern_ratio`).
LEGACY_CODEC_RATIO = 0.28
_MODERN_CODECS = {"hevc": 0.66, "vp9": 0.66, "av1": 0.9}
_MODERN_RATIO_FLOOR = {"hevc": 0.18, "vp9": 0.18, "av1": 0.25}

#: Resolution correction to the ratio, by pixel count. Low resolutions shrink
#: less (360p/480p kept ~0.4), and 4K web upscales kept far more (0.73).
_RESOLUTION_RATIO_POINTS = (
    (640 * 360, 1.4),
    (854 * 480, 1.4),
    (1280 * 720, 1.0),
    (1920 * 1080, 1.0),
    (3840 * 2160, 2.6),
)

#: 3D renders do not follow the flat anime ratio: detail and motion cost bits
#: whatever the source spent, so the ratio depends on how heavy the source is.
#: Measured (docs/MMD_ENCODING_PRESETS.md) on two H.264 videos with the `mmd_*`
#: presets: a 4K60 editor export at 63 Mb/s (rawness 2.62) kept the shares
#: below, while a 720p web short at 2.3 Mb/s (rawness 0.70) grew ~3.5 times
#: with x265. The exponent joins those two points; between them it is a guess.
_RENDER_RATIO = {"libx265": 0.30, "libsvtav1": 0.16, "av1_nvenc": 0.38, "hevc_nvenc": 0.44}
_RENDER_HEAVY_RAWNESS = 2.62
_RENDER_EXPONENT = -1.88

#: Below this saving a re-encode is not worth the time, whatever the share.
MIN_SAVING_BYTES = 50 * 2**20
#: "Worth it" needs a real amount of space back, not only a high percentage.
WORTH_MIN_SAVING_BYTES = 150 * 2**20
MIN_SAVING_FRACTION = 0.2
WORTH_SAVING_FRACTION = 0.5
#: A modern-codec source must be this much heavier than an efficient encode
#: in its own codec before a second lossy pass is suggested.
MODERN_REENCODE_MIN_RAWNESS = 1.5


def _interpolate(points: tuple[tuple[float, float], ...], x: float) -> float:
    """Piecewise linear in log(x), flat beyond both ends."""
    if x <= points[0][0]:
        return points[0][1]
    for (x0, y0), (x1, y1) in zip(points, points[1:]):
        if x <= x1:
            t = (math.log(x) - math.log(x0)) / (math.log(x1) - math.log(x0))
            return y0 + t * (y1 - y0)
    return points[-1][1]


def _modern_ratio(codec: str, rawness: float) -> float:
    """Heavier modern-codec sources shrink more; efficient ones barely move."""
    base = _MODERN_CODECS[codec]
    return max(_MODERN_RATIO_FLOOR[codec], base * max(rawness, 0.1) ** -1.5)


def _render_ratio(encoder: str, rawness: float) -> float:
    """Heavy exports of 3D renders shrink a lot; compressed web copies grow."""
    base = _RENDER_RATIO.get(encoder, _RENDER_RATIO["libx265"])
    return base * min(max(rawness, 0.1) / _RENDER_HEAVY_RAWNESS, 1.0) ** _RENDER_EXPONENT


_LOSSLESS_AUDIO = {"flac", "truehd", "mlp", "alac", "dts", "pcm_s16le", "pcm_s24le", "pcm_s32le", "pcm_bluray"}
_LOSSLESS_AUDIO_FALLBACK_BPS = 900e3
_LOSSY_AUDIO_FALLBACK_BPS = 160e3

_REFERENCE_PIXELS = 1920 * 1080


REASON_BIG_WIN = "big_win"
REASON_PARTIAL = "partial"
REASON_TOO_LITTLE = "too_little"
REASON_SMALL_FILE = "small_file"
REASON_EFFICIENT_CODEC = "efficient_codec"
REASON_ALREADY_REENCODED = "already_reencoded"

#: FFmpeg's own encoders, as they appear in a stream's ENCODER tag
#: ("Lavc62.36.101 libx265"). A video FFmpeg already wrote with one of these
#: was re-encoded by SameSame or a similar tool; another pass only loses quality.
_REENCODE_TAGS = (
    "libx265",
    "libsvtav1",
    "libaom-av1",
    "librav1e",
    "hevc_nvenc",
    "av1_nvenc",
    "hevc_qsv",
    "av1_qsv",
    "hevc_amf",
    "av1_amf",
)


class Verdict(str, Enum):
    WORTH = "worth"
    MAYBE = "maybe"
    SKIP = "skip"

    @property
    def label(self) -> str:
        return {"worth": "Worth it", "maybe": "Maybe", "skip": "Skip"}[self.value]

    @property
    def rank(self) -> int:
        return {"worth": 2, "maybe": 1, "skip": 0}[self.value]


@dataclass(frozen=True, slots=True)
class AudioTrack:
    codec: str
    bit_rate: int | None = None

    @property
    def lossless(self) -> bool:
        return self.codec.startswith("pcm_") or self.codec in _LOSSLESS_AUDIO

    @property
    def assumed_bps(self) -> float:
        if self.bit_rate:
            return float(self.bit_rate)
        return _LOSSLESS_AUDIO_FALLBACK_BPS if self.lossless else _LOSSY_AUDIO_FALLBACK_BPS


@dataclass(frozen=True, slots=True)
class CompressionAssessment:
    verdict: Verdict
    #: Video bitrate relative to an efficient encode in the source's own codec:
    #: ~1 means sensibly encoded already, 3+ means close to a disc rip.
    rawness: float
    total_bps: float
    video_bps: float
    target_video_bps: float
    estimated_output_size: int
    estimated_saving: int
    saving_fraction: float
    lossless_audio_bps: float
    #: Why the verdict was reached; one of the REASON_* constants.
    reason: str = ""

    @property
    def rawness_label(self) -> str:
        if self.rawness >= 3.0:
            return "Raw"
        if self.rawness >= 1.6:
            return "Heavy"
        if self.rawness >= 1.15:
            return "Moderate"
        return "Compact"


def assess_compression(
    *,
    size: int,
    duration: float,
    codec: str,
    width: int | None,
    height: int | None,
    frame_rate: float | None = None,
    audio: tuple[AudioTrack, ...] = (),
    category: str = "anime",
    encoder: str = "libsvtav1",
    encoder_tag: str | None = None,
) -> CompressionAssessment | None:
    """Estimate what re-encoding this file would save; None when unknowable."""
    if size <= 0 or duration <= 0 or not height:
        return None
    pixels = (width or round(height * 16 / 9)) * height
    fps_factor = 1.0
    if frame_rate and frame_rate > 0:
        # Bits grow slower than frames: consecutive frames predict each other.
        fps_factor = min(1.6, max(0.8, (frame_rate / 24.0) ** 0.5))
    reference = REFERENCE_1080P_BPS.get(category, REFERENCE_1080P_BPS["custom"])
    efficient_av1_bps = reference * (pixels / _REFERENCE_PIXELS) ** 0.75 * fps_factor

    total_bps = size * 8 / duration
    audio_bps = sum(track.assumed_bps for track in audio)
    # Never let a guessed audio bitrate eat the whole file.
    video_bps = max(total_bps - audio_bps, total_bps * 0.5)
    lossless_audio_bps = sum(track.assumed_bps for track in audio if track.lossless)

    codec_key = codec.casefold()
    source_factor = SOURCE_CODEC_FACTOR.get(codec_key, _DEFAULT_SOURCE_FACTOR)
    rawness = video_bps / (efficient_av1_bps * source_factor)

    modern = codec_key in _MODERN_CODECS
    if category == "mmd" and not modern:
        ratio = _render_ratio(encoder, rawness)
    else:
        ratio = _modern_ratio(codec_key, rawness) if modern else LEGACY_CODEC_RATIO
        ratio *= _interpolate(_RESOLUTION_RATIO_POINTS, pixels)
        # The ratios were measured with libx265 on anime; scale for other presets.
        ratio *= ENCODER_FACTOR.get(encoder, 1.25) / ENCODER_FACTOR["libx265"]
        ratio *= reference / REFERENCE_1080P_BPS["anime"]
    ratio = min(ratio, 1.0)
    target_video_bps = video_bps * ratio

    saving = max(0.0, (video_bps - target_video_bps) * duration / 8)
    saving = min(saving, size * 0.95)
    saving_fraction = saving / size

    tag = (encoder_tag or "").casefold()
    if tag.startswith("lavc") and any(name in tag for name in _REENCODE_TAGS):
        verdict, reason = Verdict.SKIP, REASON_ALREADY_REENCODED
    elif modern and rawness < MODERN_REENCODE_MIN_RAWNESS:
        # Already in an efficient codec at a sensible bitrate: a second lossy
        # pass mostly trades quality for a modest saving.
        verdict, reason = Verdict.SKIP, REASON_EFFICIENT_CODEC
    elif saving_fraction < MIN_SAVING_FRACTION:
        verdict, reason = Verdict.SKIP, REASON_TOO_LITTLE
    elif saving < MIN_SAVING_BYTES:
        verdict, reason = Verdict.SKIP, REASON_SMALL_FILE
    elif saving_fraction >= WORTH_SAVING_FRACTION and saving >= WORTH_MIN_SAVING_BYTES:
        verdict, reason = Verdict.WORTH, REASON_BIG_WIN
    else:
        verdict, reason = Verdict.MAYBE, REASON_PARTIAL

    return CompressionAssessment(
        verdict=verdict,
        rawness=rawness,
        total_bps=total_bps,
        video_bps=video_bps,
        target_video_bps=target_video_bps,
        estimated_output_size=max(0, round(size - saving)),
        estimated_saving=round(saving),
        saving_fraction=saving_fraction,
        lossless_audio_bps=lossless_audio_bps,
        reason=reason,
    )
