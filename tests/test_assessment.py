from __future__ import annotations

import unittest

from dedupe.transcode.assessment import (
    REASON_ALREADY_REENCODED,
    REASON_EFFICIENT_CODEC,
    REASON_SMALL_FILE,
    AudioTrack,
    Verdict,
    assess_compression,
)
from dedupe.transcode.probe import _bit_rate, _frame_rate

EPISODE = 24 * 60


def _episode(total_mbps: float, codec: str, width: int, height: int, *audio: AudioTrack, **kwargs: object):
    size = round(total_mbps * 1e6 * EPISODE / 8)
    return assess_compression(
        size=size, duration=EPISODE, codec=codec, width=width, height=height, audio=audio, **kwargs
    )


def _file(total_mbps: float, seconds: float, codec: str, width: int, height: int, **kwargs: object):
    size = round(total_mbps * 1e6 * seconds / 8)
    return assess_compression(size=size, duration=seconds, codec=codec, width=width, height=height, **kwargs)


class CompressionAssessmentTests(unittest.TestCase):
    # Bitrates below are real files from a 1.1 TB anime library; the expected
    # ratios were measured by encoding them with anime_x265_balanced (A-38).
    X265 = {"encoder": "libx265"}

    def test_blu_ray_rip_with_flac_is_worth_compressing(self) -> None:
        result = _episode(12.6, "h264", 1920, 1080, AudioTrack("flac", 800_000), **self.X265)
        self.assertEqual(result.verdict, Verdict.WORTH)
        self.assertEqual(result.rawness_label, "Heavy")
        self.assertGreater(result.saving_fraction, 0.6)
        self.assertEqual(result.lossless_audio_bps, 800_000)

    def test_near_disc_bitrate_reads_as_raw(self) -> None:
        result = _episode(37.2, "h264", 1920, 1080, AudioTrack("flac"), **self.X265)
        self.assertEqual(result.rawness_label, "Raw")
        self.assertEqual(result.verdict, Verdict.WORTH)

    def test_ordinary_720p_h264_web_rip_is_worth_it(self) -> None:
        # Measured: 2.4 Mb/s of H.264 video became 0.61 Mb/s (ratio 0.25).
        result = _episode(2.6, "h264", 1280, 720, AudioTrack("aac", 128_000), **self.X265)
        self.assertEqual(result.rawness_label, "Compact")
        self.assertEqual(result.verdict, Verdict.WORTH)
        self.assertAlmostEqual(result.target_video_bps / result.video_bps, 0.28, places=2)

    def test_gigabyte_4k_web_episode_is_not_skipped(self) -> None:
        # Measured on a 2160p web upscale: x265 kept 0.73 of the video bits.
        result = _episode(5.9, "h264", 3840, 2160, AudioTrack("aac", 128_000), **self.X265)
        self.assertGreater(result.estimated_saving, 200 * 2**20)
        self.assertEqual(result.verdict, Verdict.MAYBE)
        self.assertAlmostEqual(result.target_video_bps / result.video_bps, 0.73, places=2)

    def test_tiny_clip_is_skipped_however_heavy_it_is(self) -> None:
        result = _file(9.8, 17, "hevc", 1920, 1080, audio=(AudioTrack("flac", 900_000),), **self.X265)
        self.assertGreater(result.saving_fraction, 0.5)
        self.assertEqual(result.verdict, Verdict.SKIP)
        self.assertEqual(result.reason, REASON_SMALL_FILE)

    def test_same_bitrate_is_worth_it_once_enough_space_is_at_stake(self) -> None:
        short = _file(10.0, 74, "hevc", 1920, 1080, **self.X265)
        movie = _file(10.0, 6522, "hevc", 1920, 1080, **self.X265)
        self.assertAlmostEqual(short.saving_fraction, movie.saving_fraction)
        self.assertNotEqual(short.verdict, Verdict.WORTH)
        self.assertEqual(movie.verdict, Verdict.WORTH)

    def test_efficient_web_hevc_is_skipped(self) -> None:
        result = _episode(3.0, "hevc", 1920, 1080, AudioTrack("aac", 128_000), **self.X265)
        self.assertEqual(result.verdict, Verdict.SKIP)
        self.assertEqual(result.reason, REASON_EFFICIENT_CODEC)

    def test_heavy_hevc_blu_ray_raw_is_worth_it(self) -> None:
        # Measured: near-transparent HEVC raws kept only ~0.18 of their bits.
        result = _episode(9.9, "hevc", 1920, 1080, **self.X265)
        self.assertEqual(result.verdict, Verdict.WORTH)
        self.assertAlmostEqual(result.target_video_bps / result.video_bps, 0.18, places=2)

    def test_video_ffmpeg_already_re_encoded_is_skipped(self) -> None:
        result = _episode(12.6, "hevc", 1920, 1080, encoder_tag="Lavc62.36.101 libx265", **self.X265)
        self.assertEqual(result.verdict, Verdict.SKIP)
        self.assertEqual(result.reason, REASON_ALREADY_REENCODED)
        # A release group's own x265 build is not FFmpeg's and is judged normally.
        other = _episode(12.6, "hevc", 1920, 1080, encoder_tag="x265 3.5", **self.X265)
        self.assertEqual(other.verdict, Verdict.WORTH)

    def test_low_resolution_shrinks_less(self) -> None:
        sd = _episode(0.7, "h264", 640, 360, AudioTrack("aac", 96_000), **self.X265)
        self.assertAlmostEqual(sd.target_video_bps / sd.video_bps, 0.39, places=2)
        self.assertEqual(sd.verdict, Verdict.MAYBE)

    def test_an_efficient_av1_file_is_skipped(self) -> None:
        result = _episode(2.4, "av1", 1920, 1080, AudioTrack("opus", 128_000))
        self.assertEqual(result.verdict, Verdict.SKIP)

    def test_estimate_follows_the_preset(self) -> None:
        anime = _episode(4.4, "h264", 1920, 1080, category="anime", encoder="libsvtav1")
        film = _episode(4.4, "h264", 1920, 1080, category="film", encoder="libsvtav1")
        nvenc = _episode(4.4, "h264", 1920, 1080, category="anime", encoder="hevc_nvenc")
        self.assertGreater(anime.estimated_saving, film.estimated_saving)
        self.assertGreater(anime.estimated_saving, nvenc.estimated_saving)

    def test_heavy_4k_render_export_is_worth_it_with_mmd_presets(self) -> None:
        # Measured: a 63 Mb/s 4K60 H.264 export kept these shares.
        for encoder, share in (("libx265", 0.30), ("libsvtav1", 0.16), ("av1_nvenc", 0.38), ("hevc_nvenc", 0.44)):
            result = _file(63.7, 191, "h264", 3840, 2160, frame_rate=60.0, category="mmd", encoder=encoder)
            self.assertEqual(result.verdict, Verdict.WORTH)
            self.assertAlmostEqual(result.target_video_bps / result.video_bps, share, places=2)

    def test_compressed_web_render_is_skipped_however_long(self) -> None:
        # Measured: every mmd preset made a 2.3 Mb/s 720p web video larger.
        for encoder in ("libx265", "libsvtav1", "av1_nvenc", "hevc_nvenc"):
            result = _file(2.4, 600, "h264", 720, 1280, frame_rate=30.0, category="mmd", encoder=encoder)
            self.assertEqual(result.verdict, Verdict.SKIP)

    def test_high_frame_rate_lowers_rawness(self) -> None:
        slow = _episode(6.0, "h264", 1920, 1080, frame_rate=24.0)
        fast = _episode(6.0, "h264", 1920, 1080, frame_rate=60.0)
        self.assertLess(fast.rawness, slow.rawness)

    def test_unknown_inputs_give_no_estimate(self) -> None:
        self.assertIsNone(assess_compression(size=100, duration=0, codec="h264", width=1920, height=1080))
        self.assertIsNone(assess_compression(size=100, duration=60, codec="h264", width=None, height=None))

    def test_probe_reads_frame_rate_and_matroska_bitrate_tags(self) -> None:
        self.assertAlmostEqual(_frame_rate({"avg_frame_rate": "24000/1001"}), 23.976, places=3)
        self.assertEqual(_frame_rate({"avg_frame_rate": "0/0", "r_frame_rate": "30/1"}), 30.0)
        self.assertIsNone(_frame_rate({}))
        self.assertEqual(_bit_rate({"bit_rate": "192000"}, {}), 192000)
        self.assertEqual(_bit_rate({}, {"BPS-eng": "669000"}), 669000)
        self.assertIsNone(_bit_rate({}, {"title": "x"}))


if __name__ == "__main__":
    unittest.main()
