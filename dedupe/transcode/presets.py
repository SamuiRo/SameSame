from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class TranscodePreset:
    preset_id: str
    name: str
    encoder: str
    video_args: tuple[str, ...]
    hardware: bool = False
    description: str = ""
    #: Content family the preset is tuned for: "anime", "mmd", "film", "game"
    #: or "video". Request-scoped custom presets are "custom".
    category: str = "custom"
    #: Plain-language "what is this for", shown as the preset's help tooltip.
    usage: str = ""


@dataclass(frozen=True, slots=True)
class PresetComparison:
    """Measured size, time, and quality of a family's presets on one real file."""

    source: str
    #: preset_id, short label, output size, encode time, VMAF
    rows: tuple[tuple[str, str, str, str, str], ...]
    note: str


#: x265 tuning for live action. Unlike anime's flat colours and line art, film
#: is mostly texture and grain: stronger psychovisual RD keeps that texture
#: instead of smoothing it into blur, SAO stays off for the same reason, and a
#: slightly gentler AQ avoids starving bright areas to feed the dark ones.
_FILM_X265_PARAMS = "aq-mode=3:aq-strength=0.9:psy-rd=2.0:psy-rdoq=1.5:no-sao=1:deblock=-1,-1"

#: x265 tuning for gameplay. Game footage is clean rendered imagery with sharp
#: HUD text and fast camera motion: no grain to keep, so psy-rd is milder than
#: film, while SAO off and lighter deblocking keep text and edges crisp.
_GAME_X265_PARAMS = "aq-mode=3:psy-rd=1.5:no-sao=1:deblock=-1,-1"

#: x265 tuning for MMD and other 3D anime renders (Koikatsu, Blender, VRChat).
#: Toon outlines want anime's protection (SAO off, lighter deblocking), but the
#: soft 3D shading, bloom, and dark stages band easily, and sparkles, hair, and
#: fast dance motion need the detail psy-rdoq keeps. More B-frames help the
#: long smooth camera moves of a typical render.
_MMD_X265_PARAMS = "aq-mode=3:psy-rd=1.5:psy-rdoq=1.0:no-sao=1:deblock=-1,-1:bframes=8"

#: MMD saves to RGB AVI (uncompressed or UT Video). FFmpeg's default RGB to YUV
#: conversion uses the BT.601 matrix and leaves the result untagged, which every
#: player shows as BT.709 for HD, so reds and skin tones shift (pure red comes
#: back as 255,23,0). Convert with BT.709 explicitly and tag it. A YUV source
#: is not re-matrixed: tagged BT.709 and untagged input pass through unchanged.
_MMD_COLOUR_ARGS = (
    "-vf",
    "scale=out_color_matrix=bt709:out_range=tv,"
    "setparams=color_primaries=bt709:color_trc=bt709:colorspace=bt709:range=tv",
)


PRESETS: dict[str, TranscodePreset] = {
    "anime_x265_max": TranscodePreset(
        preset_id="anime_x265_max",
        name="Anime x265 maximum quality",
        encoder="libx265",
        video_args=(
            "-c:v",
            "libx265",
            "-crf",
            "20",
            "-preset",
            "slower",
            "-x265-params",
            "no-sao=1:aq-mode=3:deblock=-1,-1",
            "-pix_fmt",
            "yuv420p10le",
        ),
        description="CPU · CRF 20 · slower · 10-bit",
        category="anime",
        usage="Anime you want to keep for good, at the best quality. Protects line art and flat colours. The slowest option.",
    ),
    "anime_x265_balanced": TranscodePreset(
        preset_id="anime_x265_balanced",
        name="Anime x265 balanced",
        encoder="libx265",
        video_args=(
            "-c:v",
            "libx265",
            "-crf",
            "22",
            "-preset",
            "slow",
            "-x265-params",
            "no-sao=1:aq-mode=3:deblock=-1,-1",
            "-pix_fmt",
            "yuv420p10le",
        ),
        description="CPU · CRF 22 · slow · 10-bit",
        category="anime",
        usage="The default for anime: almost the quality of Maximum in about half the time.",
    ),
    "anime_av1_nvenc": TranscodePreset(
        preset_id="anime_av1_nvenc",
        name="Anime NVIDIA AV1",
        encoder="av1_nvenc",
        video_args=(
            "-c:v",
            "av1_nvenc",
            "-cq",
            "22",
            "-preset",
            "p7",
            "-tune",
            "hq",
            "-multipass",
            "fullres",
            "-pix_fmt",
            "yuv420p",
        ),
        hardware=True,
        description="NVIDIA RTX 40+ · CQ 22 · p7",
        category="anime",
        usage="Anime on an RTX 40/50 GPU when speed matters. Several times faster than CPU, files a little larger.",
    ),
    "anime_hevc_nvenc": TranscodePreset(
        preset_id="anime_hevc_nvenc",
        name="Anime NVIDIA HEVC",
        encoder="hevc_nvenc",
        video_args=(
            "-c:v",
            "hevc_nvenc",
            "-cq",
            "22",
            "-preset",
            "p7",
            "-tune",
            "hq",
            "-pix_fmt",
            "yuv420p",
        ),
        hardware=True,
        description="NVIDIA · CQ 22 · p7",
        category="anime",
        usage="Big anime batches on any NVIDIA GPU. The fastest anime preset, largest files, 8-bit.",
    ),
    "mmd_x265_balanced": TranscodePreset(
        preset_id="mmd_x265_balanced",
        name="MMD / 3D anime x265 balanced",
        encoder="libx265",
        video_args=(
            *_MMD_COLOUR_ARGS,
            "-c:v",
            "libx265",
            "-crf",
            "21",
            "-preset",
            "slow",
            "-x265-params",
            _MMD_X265_PARAMS,
            "-pix_fmt",
            "yuv420p10le",
        ),
        description="CPU · CRF 21 · slow · BT.709 · 10-bit",
        category="mmd",
        usage="MMD dance videos and other 3D anime renders (Koikatsu, Blender, VRChat), including raw AVI exports. "
        "Best quality with the cleanest gradients, but on 4K about ten times slower than NVIDIA AV1 for a file "
        "roughly a quarter smaller. For favourites you archive, or devices that play HEVC but not AV1.",
    ),
    "mmd_svtav1": TranscodePreset(
        preset_id="mmd_svtav1",
        name="MMD / 3D anime SVT-AV1 compact",
        encoder="libsvtav1",
        video_args=(
            *_MMD_COLOUR_ARGS,
            "-c:v",
            "libsvtav1",
            "-crf",
            "34",
            "-preset",
            "4",
            "-svtav1-params",
            "tune=0:enable-qm=1",
            "-pix_fmt",
            "yuv420p10le",
        ),
        description="CPU · AV1 CRF 34 · preset 4 · BT.709 · 10-bit",
        category="mmd",
        usage="MMD and 3D anime renders when size matters most: up to half the size of x265 and faster than it, "
        "but fine render noise and texture are smoothed. Needs an AV1-capable player.",
    ),
    "mmd_av1_nvenc": TranscodePreset(
        preset_id="mmd_av1_nvenc",
        name="MMD / 3D anime NVIDIA AV1",
        encoder="av1_nvenc",
        video_args=(
            *_MMD_COLOUR_ARGS,
            "-c:v",
            "av1_nvenc",
            "-cq",
            "34",
            "-preset",
            "p7",
            "-tune",
            "hq",
            "-multipass",
            "fullres",
            "-rc-lookahead",
            "32",
            "-spatial-aq",
            "1",
            "-temporal-aq",
            "1",
            "-pix_fmt",
            "p010le",
        ),
        hardware=True,
        description="NVIDIA RTX 40+ · CQ 34 · p7 · AQ · BT.709 · 10-bit",
        category="mmd",
        usage="The everyday choice for MMD and 3D anime renders on an RTX 40/50 GPU: looks practically the same as "
        "x265 in a fraction of the time, files somewhat larger. Needs an AV1-capable player.",
    ),
    "mmd_hevc_nvenc": TranscodePreset(
        preset_id="mmd_hevc_nvenc",
        name="MMD / 3D anime NVIDIA HEVC",
        encoder="hevc_nvenc",
        video_args=(
            *_MMD_COLOUR_ARGS,
            "-c:v",
            "hevc_nvenc",
            "-cq",
            "28",
            "-preset",
            "p7",
            "-tune",
            "hq",
            "-multipass",
            "fullres",
            "-rc-lookahead",
            "32",
            "-spatial-aq",
            "1",
            "-temporal-aq",
            "1",
            "-profile:v",
            "main10",
            "-pix_fmt",
            "p010le",
        ),
        hardware=True,
        description="NVIDIA · CQ 28 · p7 · AQ · BT.709 · 10-bit",
        category="mmd",
        usage="MMD and 3D anime renders on an NVIDIA GPU without AV1 encoding, or for devices that cannot play AV1. "
        "Fast, plays everywhere HEVC does, the largest files of the four.",
    ),
    "film_x265_max": TranscodePreset(
        preset_id="film_x265_max",
        name="Film x265 maximum quality",
        encoder="libx265",
        video_args=(
            "-c:v",
            "libx265",
            "-crf",
            "20",
            "-preset",
            "slower",
            "-x265-params",
            _FILM_X265_PARAMS,
            "-pix_fmt",
            "yuv420p10le",
        ),
        description="CPU · CRF 20 · slower · 10-bit",
        category="film",
        usage="Movies and live-action series to archive. Keeps texture, skin and fine detail instead of smoothing it. Very slow.",
    ),
    "film_x265_balanced": TranscodePreset(
        preset_id="film_x265_balanced",
        name="Film x265 balanced",
        encoder="libx265",
        video_args=(
            "-c:v",
            "libx265",
            "-crf",
            "22",
            "-preset",
            "slow",
            "-x265-params",
            _FILM_X265_PARAMS,
            "-pix_fmt",
            "yuv420p10le",
        ),
        description="CPU · CRF 22 · slow · 10-bit",
        category="film",
        usage="The default for movies and live-action series: good detail and good savings at a reasonable speed.",
    ),
    "film_x265_grain": TranscodePreset(
        preset_id="film_x265_grain",
        name="Film x265 heavy grain",
        encoder="libx265",
        video_args=(
            "-c:v",
            "libx265",
            "-crf",
            "20",
            "-preset",
            "slow",
            "-tune",
            "grain",
            "-pix_fmt",
            "yuv420p10le",
        ),
        description="CPU · CRF 20 · slow · tune grain · 10-bit · old/grainy film, smaller savings",
        category="film",
        usage="Old or visibly grainy films (35mm transfers, classics) where the grain must survive. Saves the least space.",
    ),
    "film_svtav1": TranscodePreset(
        preset_id="film_svtav1",
        name="Film SVT-AV1 compact",
        encoder="libsvtav1",
        video_args=(
            "-c:v",
            "libsvtav1",
            "-crf",
            "28",
            "-preset",
            "4",
            "-svtav1-params",
            "tune=0:film-grain=8:film-grain-denoise=0",
            "-pix_fmt",
            "yuv420p10le",
        ),
        description="CPU · AV1 CRF 28 · preset 4 · grain synthesis · 10-bit",
        category="film",
        usage="Movies when the smallest file matters most. AV1 recreates the film grain on playback. Slow (CPU), needs an AV1-capable player.",
    ),
    "film_av1_nvenc": TranscodePreset(
        preset_id="film_av1_nvenc",
        name="Film NVIDIA AV1",
        encoder="av1_nvenc",
        video_args=(
            "-c:v",
            "av1_nvenc",
            "-cq",
            "26",
            "-preset",
            "p7",
            "-tune",
            "hq",
            "-multipass",
            "fullres",
            "-rc-lookahead",
            "32",
            "-spatial-aq",
            "1",
            "-temporal-aq",
            "1",
            "-pix_fmt",
            "p010le",
        ),
        hardware=True,
        description="NVIDIA RTX 40+ · CQ 26 · p7 · AQ · 10-bit",
        category="film",
        usage="Movies on an RTX 40/50 GPU: fast, good quality, 10-bit. Needs an AV1-capable player.",
    ),
    "film_hevc_nvenc": TranscodePreset(
        preset_id="film_hevc_nvenc",
        name="Film NVIDIA HEVC",
        encoder="hevc_nvenc",
        video_args=(
            "-c:v",
            "hevc_nvenc",
            "-cq",
            "24",
            "-preset",
            "p7",
            "-tune",
            "hq",
            "-multipass",
            "fullres",
            "-rc-lookahead",
            "32",
            "-spatial-aq",
            "1",
            "-temporal-aq",
            "1",
            "-profile:v",
            "main10",
            "-pix_fmt",
            "p010le",
        ),
        hardware=True,
        description="NVIDIA · CQ 24 · p7 · AQ · 10-bit",
        category="film",
        usage="Movies on any NVIDIA GPU: fast, 10-bit, plays on almost every TV and device.",
    ),
    "game_x265_balanced": TranscodePreset(
        preset_id="game_x265_balanced",
        name="Game x265 balanced",
        encoder="libx265",
        video_args=(
            "-c:v",
            "libx265",
            "-crf",
            "22",
            "-preset",
            "slow",
            "-x265-params",
            _GAME_X265_PARAMS,
            "-pix_fmt",
            "yuv420p10le",
        ),
        description="CPU · CRF 22 · slow · 10-bit",
        category="game",
        usage="Gameplay recordings (OBS, ShadowPlay, console capture) to keep on CPU. Sharp HUD and text, keeps 60+ fps. Slow on long sessions.",
    ),
    "game_svtav1": TranscodePreset(
        preset_id="game_svtav1",
        name="Game SVT-AV1 compact",
        encoder="libsvtav1",
        video_args=(
            "-c:v",
            "libsvtav1",
            "-crf",
            "30",
            "-preset",
            "6",
            "-svtav1-params",
            "tune=0",
            "-pix_fmt",
            "yuv420p10le",
        ),
        description="CPU · AV1 CRF 30 · preset 6 · 10-bit",
        category="game",
        usage="Gameplay archive with the smallest files. Slow (CPU), needs an AV1-capable player.",
    ),
    "game_av1_nvenc": TranscodePreset(
        preset_id="game_av1_nvenc",
        name="Game NVIDIA AV1",
        encoder="av1_nvenc",
        video_args=(
            "-c:v",
            "av1_nvenc",
            "-cq",
            "28",
            "-preset",
            "p7",
            "-tune",
            "hq",
            "-multipass",
            "fullres",
            "-rc-lookahead",
            "32",
            "-spatial-aq",
            "1",
            "-temporal-aq",
            "1",
            "-pix_fmt",
            "p010le",
        ),
        hardware=True,
        description="NVIDIA RTX 40+ · CQ 28 · p7 · AQ · 10-bit",
        category="game",
        usage="The usual best choice for gameplay recordings on an RTX 40/50 GPU: fast, and huge recordings shrink several times.",
    ),
    "game_hevc_nvenc": TranscodePreset(
        preset_id="game_hevc_nvenc",
        name="Game NVIDIA HEVC",
        encoder="hevc_nvenc",
        video_args=(
            "-c:v",
            "hevc_nvenc",
            "-cq",
            "25",
            "-preset",
            "p7",
            "-tune",
            "hq",
            "-multipass",
            "fullres",
            "-rc-lookahead",
            "32",
            "-spatial-aq",
            "1",
            "-temporal-aq",
            "1",
            "-profile:v",
            "main10",
            "-pix_fmt",
            "p010le",
        ),
        hardware=True,
        description="NVIDIA · CQ 25 · p7 · AQ · 10-bit",
        category="game",
        usage="Gameplay recordings on any NVIDIA GPU: fast, plays everywhere HEVC does.",
    ),
    "video_x265_compact": TranscodePreset(
        preset_id="video_x265_compact",
        name="Video x265 compact",
        encoder="libx265",
        video_args=(
            "-c:v",
            "libx265",
            "-crf",
            "24",
            "-preset",
            "medium",
            "-x265-params",
            "aq-mode=3",
            "-pix_fmt",
            "yuv420p10le",
        ),
        description="CPU · CRF 24 · medium · 10-bit · phone, camera, screen, web video",
        category="video",
        usage="Everyday video: phone and camera clips, screen recordings, web downloads. Small files, moderate speed.",
    ),
    "video_hevc_nvenc_fast": TranscodePreset(
        preset_id="video_hevc_nvenc_fast",
        name="Video NVIDIA HEVC fast",
        encoder="hevc_nvenc",
        video_args=(
            "-c:v",
            "hevc_nvenc",
            "-cq",
            "27",
            "-preset",
            "p5",
            "-tune",
            "hq",
            "-rc-lookahead",
            "20",
            "-spatial-aq",
            "1",
            "-temporal-aq",
            "1",
            "-profile:v",
            "main10",
            "-pix_fmt",
            "p010le",
        ),
        hardware=True,
        description="NVIDIA · CQ 27 · p5 · AQ · 10-bit · large batches of everyday video",
        category="video",
        usage="Large piles of everyday video on an NVIDIA GPU. The quickest way to reclaim space; not for archiving.",
    ),
}


def get_preset(preset_id: str) -> TranscodePreset:
    try:
        return PRESETS[preset_id]
    except KeyError as exc:
        choices = ", ".join(PRESETS)
        raise ValueError(f"Unknown preset '{preset_id}'. Available presets: {choices}") from exc


#: Shown in the preset help so the choice between presets of one family can be
#: made on numbers. Source: docs/MMD_ENCODING_PRESETS.md, "Measurements".
PRESET_COMPARISONS: dict[str, PresetComparison] = {
    "mmd": PresetComparison(
        source="4K 60 fps export, 3 min, 1.52 GB, RTX 5070 Ti",
        rows=(
            ("mmd_x265_balanced", "x265", "~460 MB", "~35-40 min", "99.2"),
            ("mmd_svtav1", "SVT-AV1", "249 MB", "9 min", "97.5"),
            ("mmd_av1_nvenc", "NVIDIA AV1", "597 MB", "3 min", "99.1"),
            ("mmd_hevc_nvenc", "NVIDIA HEVC", "686 MB", "5 min", "99.0"),
        ),
        note="Quality is VMAF, out of 100; a few tenths are not visible. ~ is estimated from short segments. "
        "Other files and computers give other numbers. Compressed web downloads usually do not shrink.",
    ),
}
