from __future__ import annotations

import json
import hashlib
import subprocess
import sys
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from dedupe.events import CancellationToken
from dedupe.transcode.capabilities import check_encoder_capability
from dedupe.transcode.command_builder import PlanError, build_plan, default_output_path
from dedupe.transcode.models import (
    JobStatus,
    MediaInfo,
    StreamInfo,
    TranscodePlan,
    TranscodeRequest,
    TranscodeResult,
    ValidationResult,
)
from dedupe.transcode.presets import PRESETS
from dedupe.transcode.probe import list_encoders, probe_media
from dedupe.transcode.runner import run_transcode
from dedupe.transcode.queue import TranscodeQueue
from dedupe.transcode.source_cleanup import recycle_transcode_source
from dedupe.transcode.source_cleanup import cleanup_transcode_source
from dedupe.transcode.validation import validate_output


def media(path: Path, *, size: int = 1000, duration: float = 60.0) -> MediaInfo:
    return MediaInfo(
        path=path,
        size=size,
        duration=duration,
        format_name="matroska",
        streams=(
            StreamInfo(0, "video", "h264"),
            StreamInfo(1, "audio", "aac"),
            StreamInfo(2, "audio", "aac"),
            StreamInfo(3, "subtitle", "ass"),
            StreamInfo(4, "attachment", "ttf"),
        ),
        chapter_count=2,
    )


class PresetAndPlanTests(unittest.TestCase):
    def test_all_presets_have_the_documented_encoder_settings(self) -> None:
        self.assertEqual(
            set(PRESETS),
            {
                "anime_x265_max",
                "anime_x265_balanced",
                "anime_av1_nvenc",
                "anime_hevc_nvenc",
                "mmd_x265_balanced",
                "mmd_svtav1",
                "mmd_av1_nvenc",
                "mmd_hevc_nvenc",
                "film_x265_max",
                "film_x265_balanced",
                "film_x265_grain",
                "film_svtav1",
                "film_av1_nvenc",
                "film_hevc_nvenc",
                "game_x265_balanced",
                "game_svtav1",
                "game_av1_nvenc",
                "game_hevc_nvenc",
                "video_x265_compact",
                "video_hevc_nvenc_fast",
            },
        )
        for preset_id, preset in PRESETS.items():
            self.assertEqual(preset.preset_id, preset_id)
            self.assertEqual(preset.category, preset_id.split("_", 1)[0])
            self.assertEqual(preset.hardware, preset.encoder.endswith("_nvenc"))
            start = preset.video_args.index("-c:v")
            self.assertEqual(preset.video_args[start : start + 2], ("-c:v", preset.encoder))
            self.assertTrue(preset.usage, f"{preset_id} has no help text")
        self.assertIn(
            ("-crf", "20"),
            list(zip(PRESETS["anime_x265_max"].video_args[::2], PRESETS["anime_x265_max"].video_args[1::2])),
        )
        self.assertIn(
            ("-crf", "22"),
            list(zip(PRESETS["anime_x265_balanced"].video_args[::2], PRESETS["anime_x265_balanced"].video_args[1::2])),
        )
        self.assertIn("fullres", PRESETS["anime_av1_nvenc"].video_args)
        self.assertEqual(PRESETS["anime_hevc_nvenc"].encoder, "hevc_nvenc")
        # Live-action presets keep 10 bits everywhere, including NVENC, so
        # skies and dark gradients do not band and 10-bit sources survive.
        for preset_id in ("film_x265_max", "film_svtav1", "film_av1_nvenc", "film_hevc_nvenc"):
            self.assertIn(PRESETS[preset_id].video_args[-1], {"yuv420p10le", "p010le"})
        self.assertIn("film-grain=8", " ".join(PRESETS["film_svtav1"].video_args))
        self.assertIn("grain", PRESETS["film_x265_grain"].video_args)
        # Game footage is clean render: no grain to synthesize, and the frame
        # rate is never forced, so 60/120 fps recordings stay smooth.
        for preset_id in ("game_x265_balanced", "game_svtav1", "game_av1_nvenc", "game_hevc_nvenc"):
            args = PRESETS[preset_id].video_args
            self.assertNotIn("-r", args)
            self.assertNotIn("film-grain", " ".join(args))
            self.assertIn(args[-1], {"yuv420p10le", "p010le"})
        # MMD renders: same clean-render rules as games, plus an explicit
        # BT.709 conversion so RGB AVI exports keep their colours (pure red
        # otherwise plays back as 255,23,0), with all three colour tags set.
        for preset_id in ("mmd_x265_balanced", "mmd_svtav1", "mmd_av1_nvenc", "mmd_hevc_nvenc"):
            args = PRESETS[preset_id].video_args
            self.assertNotIn("-r", args)
            self.assertNotIn("film-grain", " ".join(args))
            self.assertIn(args[-1], {"yuv420p10le", "p010le"})
            video_filter = args[args.index("-vf") + 1]
            self.assertIn("out_color_matrix=bt709", video_filter)
            for tag in ("color_primaries=bt709", "color_trc=bt709", "colorspace=bt709"):
                self.assertIn(tag, video_filter)

    def test_each_preset_is_included_verbatim_in_its_command(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "source.mkv"
            source.write_bytes(b"source")
            for preset in PRESETS.values():
                plan = build_plan(
                    media(source),
                    root / f"{preset.preset_id}.mkv",
                    preset,
                    ffmpeg=sys.executable,
                )
                first = preset.video_args[0]
                start = plan.command.index(first, plan.command.index("-map_chapters"))
                self.assertEqual(plan.command[start : start + len(preset.video_args)], preset.video_args)

    def test_plan_preserves_streams_metadata_and_uses_unique_temporary_mkv(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "вхідне відео.mkv"
            source.write_bytes(b"source")
            output = root / "результат.mkv"
            plan = build_plan(media(source), output, PRESETS["anime_x265_balanced"], ffmpeg=sys.executable)
            command = plan.command
            self.assertEqual(plan.input_path, source.resolve())
            self.assertEqual(plan.output_path, output.resolve())
            self.assertNotEqual(plan.temporary_path, plan.output_path)
            self.assertTrue(plan.temporary_path.name.endswith(".part.mkv"))
            for mapping in ("0:V?", "0:a?", "0:s?", "0:t?"):
                self.assertIn(mapping, command)
            self.assertIn("-map_metadata", command)
            self.assertIn("-map_chapters", command)
            self.assertIn("copy", command)

    def test_cover_art_is_extracted_and_reattached_instead_of_encoded(self) -> None:
        """A 423x600 cover.jpg fed to libx265 at 4:2:0 failed every 86 episode."""
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "episode.mkv"
            source.write_bytes(b"source")
            info = MediaInfo(
                path=source,
                size=1000,
                duration=60.0,
                format_name="matroska",
                streams=(
                    StreamInfo(0, "video", "h264"),
                    StreamInfo(1, "audio", "aac"),
                    StreamInfo(2, "attachment", "ttf"),
                    StreamInfo(3, "attachment", "ttf"),
                    StreamInfo(4, "video", "mjpeg", 423, 600, attached_pic=True, filename="cover.jpg"),
                ),
            )
            plan = build_plan(info, root / "out.mkv", PRESETS["anime_x265_balanced"], ffmpeg=sys.executable)
            command = plan.command
            self.assertIn("0:V?", command, "cover art must not reach the video encoder")
            self.assertNotIn("0:v?", command)
            self.assertEqual(len(plan.preparation_commands), 1)
            extract = plan.preparation_commands[0]
            self.assertIn("0:4", extract)
            self.assertEqual(extract[extract.index("-c") + 1], "copy")
            self.assertEqual(len(plan.scratch_paths), 1)
            cover = plan.scratch_paths[0]
            self.assertEqual(cover.suffix, ".jpg")
            self.assertEqual(cover.parent, plan.output_path.parent)
            self.assertEqual(str(cover), extract[-1])
            attach = command.index("-attach")
            self.assertEqual(command[attach + 1], str(cover))
            # Two input attachments come first, so the cover is attachment #2.
            self.assertEqual(
                command[attach + 2 : attach + 6],
                ("-metadata:s:t:2", "mimetype=image/jpeg", "-metadata:s:t:2", "filename=cover.jpg"),
            )
            self.assertLess(attach, command.index("-progress"))

    def test_plan_without_cover_art_has_no_preparation(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "episode.mkv"
            source.write_bytes(b"source")
            plan = build_plan(media(source), root / "out.mkv", PRESETS["anime_x265_balanced"], ffmpeg=sys.executable)
            self.assertEqual(plan.preparation_commands, ())
            self.assertEqual(plan.scratch_paths, ())
            self.assertNotIn("-attach", plan.command)

    def test_cover_art_in_an_unknown_codec_is_refused_up_front(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "episode.mkv"
            source.write_bytes(b"source")
            info = MediaInfo(
                path=source,
                size=1000,
                duration=60.0,
                format_name="matroska",
                streams=(StreamInfo(0, "video", "h264"), StreamInfo(1, "video", "tiff", attached_pic=True)),
            )
            with self.assertRaisesRegex(PlanError, "Cover art"):
                build_plan(info, root / "out.mkv", PRESETS["anime_x265_balanced"], ffmpeg=sys.executable)

    def test_plan_rejects_existing_output_source_overwrite_and_non_mkv(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "source.mkv"
            source.write_bytes(b"source")
            info = media(source)
            with self.assertRaises(PlanError):
                build_plan(info, source, PRESETS["anime_x265_max"], ffmpeg=sys.executable)
            existing = root / "existing.mkv"
            existing.write_bytes(b"keep")
            with self.assertRaises(PlanError):
                build_plan(info, existing, PRESETS["anime_x265_max"], ffmpeg=sys.executable)
            with self.assertRaises(PlanError):
                build_plan(info, root / "output.mp4", PRESETS["anime_x265_max"], ffmpeg=sys.executable)


class OutputLayoutTests(unittest.TestCase):
    def test_beside_layout_keeps_the_preset_suffix_and_flat_output_folder(self) -> None:
        from dedupe.transcode.models import OutputLayout

        source = Path("S:/library/show/s01/episode.mkv")
        self.assertEqual(
            default_output_path(source, "anime_x265_balanced", layout=OutputLayout.BESIDE),
            Path("S:/library/show/s01/episode.anime_x265_balanced.mkv"),
        )
        self.assertEqual(
            default_output_path(source, "anime_x265_balanced", Path("F:/out"), layout=OutputLayout.BESIDE),
            Path("F:/out/episode.anime_x265_balanced.mkv"),
        )

    def test_mirror_layout_rebuilds_the_tree_and_keeps_original_names(self) -> None:
        from dedupe.transcode.models import OutputLayout

        root = Path("S:/library")
        for relative in ("show/s01/episode.mkv", "show/s02/episode.mkv", "other.mp4"):
            with self.subTest(relative=relative):
                self.assertEqual(
                    default_output_path(
                        root / relative,
                        "anime_x265_balanced",
                        Path("F:/out"),
                        layout=OutputLayout.MIRROR,
                        source_root=root,
                    ),
                    Path("F:/out") / Path(relative).parent / f"{Path(relative).stem}.mkv",
                )

    def test_mirror_layout_stays_flat_for_a_file_outside_the_loaded_root(self) -> None:
        from dedupe.transcode.models import OutputLayout

        self.assertEqual(
            default_output_path(
                Path("R:/elsewhere/stray.mkv"),
                "anime_x265_balanced",
                Path("F:/out"),
                layout=OutputLayout.MIRROR,
                source_root=Path("S:/library"),
            ),
            Path("F:/out/stray.mkv"),
        )

    def test_replace_layout_stages_beside_the_source_and_targets_its_own_path(self) -> None:
        from dedupe.transcode.command_builder import replacement_target
        from dedupe.transcode.models import OutputLayout

        for name, target_name in (("episode.mkv", "episode.mkv"), ("episode.avi", "episode.mkv")):
            with self.subTest(name=name):
                source = Path("S:/library/show") / name
                staged = default_output_path(source, "anime_x265_balanced", layout=OutputLayout.REPLACE)
                self.assertEqual(staged, Path("S:/library/show/episode.samesame-new.mkv"))
                self.assertNotEqual(staged, source, "the staging name must never collide with the source")
                self.assertEqual(replacement_target(source), Path("S:/library/show") / target_name)

    def test_mirroring_onto_the_source_itself_falls_back_to_the_suffixed_name(self) -> None:
        from dedupe.transcode.models import OutputLayout

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "episode.mkv"
            source.write_bytes(b"video")

            output = default_output_path(
                source, "anime_x265_balanced", root, layout=OutputLayout.MIRROR, source_root=root
            )

            self.assertNotEqual(output.resolve(), source.resolve())
            self.assertEqual(output.name, "episode.anime_x265_balanced.mkv")


class ProbeAndCapabilityTests(unittest.TestCase):
    @patch("dedupe.transcode.probe.resolve_binary", return_value="ffmpeg")
    @patch("dedupe.transcode.probe.subprocess.run")
    def test_encoder_listing(self, run_mock, _resolve_mock) -> None:
        run_mock.return_value = subprocess.CompletedProcess(
            [], 0, " V....D libx265 H.265\n V..... hevc_nvenc NVIDIA\n", ""
        )
        self.assertEqual(list_encoders(), {"libx265", "hevc_nvenc"})

    @patch("dedupe.transcode.capabilities.list_encoders", return_value={"libx265"})
    def test_missing_encoder_is_reported_before_running(self, _encoders_mock) -> None:
        capability = check_encoder_capability(PRESETS["anime_av1_nvenc"], sys.executable)
        self.assertFalse(capability.available)
        self.assertFalse(capability.listed)

    @patch("dedupe.transcode.probe.resolve_binary", return_value="ffprobe")
    @patch("dedupe.transcode.probe.subprocess.run")
    def test_probe_collects_streams_chapters_and_metadata(self, run_mock, _resolve_mock) -> None:
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "show.mkv"
            source.write_bytes(b"media")
            payload = {
                "format": {"duration": "24.5", "format_name": "matroska"},
                "streams": [
                    {"index": 0, "codec_type": "video", "codec_name": "h264", "width": 1920, "height": 1080},
                    {"index": 1, "codec_type": "audio", "codec_name": "aac", "tags": {"language": "jpn"}},
                    {"index": 2, "codec_type": "subtitle", "codec_name": "ass", "tags": {"language": "eng"}},
                    {"index": 3, "codec_type": "attachment", "codec_name": "ttf"},
                ],
                "chapters": [{}, {}],
            }
            run_mock.return_value = subprocess.CompletedProcess([], 0, json.dumps(payload), "")
            info = probe_media(source)
            self.assertEqual(info.duration, 24.5)
            self.assertEqual(info.stream_count("audio"), 1)
            self.assertEqual(info.stream_count("subtitle"), 1)
            self.assertEqual(info.stream_count("attachment"), 1)
            self.assertEqual(info.chapter_count, 2)


class RunnerAndValidationTests(unittest.TestCase):
    def _plan(self, root: Path, command: tuple[str, ...]) -> TranscodePlan:
        source = root / "source.mkv"
        source.write_bytes(b"source")
        return TranscodePlan(
            job_id="job",
            input_path=source,
            output_path=root / "output.mkv",
            temporary_path=root / ".output.part.mkv",
            log_path=root / "output.log",
            preset_id="anime_x265_balanced",
            input_info=media(source, size=100, duration=10),
            command=command,
        )

    def test_runner_parses_machine_progress(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            script = "print('out_time=00:00:05.000000');print('speed=2x');print('progress=end')"
            plan = self._plan(root, (sys.executable, "-c", script))
            events = []
            result = run_transcode(plan, progress_callback=events.append)
            self.assertEqual(result.status, JobStatus.COMPLETED)
            self.assertEqual(len(events), 1)
            self.assertEqual(events[0].percent, 50.0)

    def test_runner_runs_preparation_first_and_always_removes_scratch_files(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            cover = root / ".cover0.jpg"
            make_cover = (sys.executable, "-c", f"open({str(cover)!r}, 'wb').write(b'jpg')")
            check_cover = (
                sys.executable,
                "-c",
                f"import os,sys; sys.exit(0 if os.path.exists({str(cover)!r}) else 3)",
            )
            plan = replace(
                self._plan(root, check_cover),
                preparation_commands=(make_cover,),
                scratch_paths=(cover,),
            )
            result = run_transcode(plan)
            self.assertEqual(result.status, JobStatus.COMPLETED, result.message)
            self.assertFalse(cover.exists(), "the extracted cover must not be left behind")

    def test_runner_fails_without_encoding_when_preparation_fails(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            marker = root / "encoded"
            failing = (sys.executable, "-c", "import sys; sys.stderr.write('bad cover'); sys.exit(1)")
            encode = (sys.executable, "-c", f"open({str(marker)!r}, 'w').close()")
            plan = replace(self._plan(root, encode), preparation_commands=(failing,))
            result = run_transcode(plan)
            self.assertEqual(result.status, JobStatus.FAILED)
            self.assertIn("Cannot extract cover art: bad cover", result.message)
            self.assertFalse(marker.exists(), "the encode must not run after a failed preparation")
            self.assertIn("bad cover", plan.log_path.read_text(encoding="utf-8"))

    def test_runner_honours_pre_cancelled_token(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            token = CancellationToken()
            token.cancel()
            root = Path(directory)
            plan = self._plan(root, (sys.executable, "-c", "import time; time.sleep(10)"))
            result = run_transcode(plan, cancellation=token)
            self.assertEqual(result.status, JobStatus.CANCELLED)
            self.assertLess(result.elapsed_seconds, 6)

    def test_runner_reports_ffmpeg_failure_and_keeps_log(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            script = "import sys; print('encoder failed', file=sys.stderr); raise SystemExit(3)"
            plan = self._plan(root, (sys.executable, "-c", script))
            result = run_transcode(plan)
            self.assertEqual(result.status, JobStatus.FAILED)
            self.assertEqual(result.return_code, 3)
            self.assertIn("encoder failed", plan.log_path.read_text(encoding="utf-8"))

    @patch("dedupe.transcode.validation.resolve_binary", return_value="ffmpeg")
    @patch("dedupe.transcode.validation.subprocess.run")
    @patch("dedupe.transcode.validation.probe_media")
    def test_validation_accepts_preserved_tracks_and_warns_when_larger(
        self, probe_mock, run_mock, _resolve_mock
    ) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            plan = self._plan(root, (sys.executable, "-c", ""))
            plan.temporary_path.write_bytes(b"x" * 200)
            probe_mock.return_value = MediaInfo(
                path=plan.temporary_path,
                size=200,
                duration=10.2,
                format_name="matroska",
                streams=plan.input_info.streams,
                chapter_count=2,
            )
            run_mock.return_value = subprocess.CompletedProcess([], 0, "", "")
            result = validate_output(plan)
            self.assertTrue(result.valid)
            self.assertTrue(result.warnings)

    @patch("dedupe.transcode.validation.resolve_binary", return_value="ffmpeg")
    @patch("dedupe.transcode.validation.subprocess.run")
    @patch("dedupe.transcode.validation.probe_media")
    def test_validation_rejects_missing_tracks_bad_duration_and_decode(
        self, probe_mock, run_mock, _resolve_mock
    ) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            plan = self._plan(root, (sys.executable, "-c", ""))
            plan.temporary_path.write_bytes(b"broken")
            probe_mock.return_value = MediaInfo(
                path=plan.temporary_path,
                size=10,
                duration=20,
                format_name="matroska",
                streams=(StreamInfo(0, "video"),),
            )
            run_mock.return_value = subprocess.CompletedProcess([], 1, "", "decode failed")
            result = validate_output(plan)
            self.assertFalse(result.valid)
            self.assertGreaterEqual(len(result.errors), 5)


class QueueTests(unittest.TestCase):
    def test_an_output_that_is_not_smaller_is_discarded_and_the_source_is_kept(self) -> None:
        from dedupe.transcode.models import EncoderCapability, RunnerResult

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "already-efficient.mkv"
            source.write_bytes(b"x" * 1000)
            output = root / "already-efficient.encoded.mkv"

            def encode(plan: TranscodePlan, **_kwargs: object) -> RunnerResult:
                plan.temporary_path.write_bytes(b"y" * 4000)
                return RunnerResult(JobStatus.COMPLETED, 0, 1.0)

            queue = TranscodeQueue(ffmpeg=sys.executable, ffprobe=sys.executable)
            with (
                patch.object(queue, "capability", return_value=EncoderCapability("libx265", True, True)),
                patch("dedupe.transcode.queue.probe_media", return_value=media(source, size=1000)),
                patch("dedupe.transcode.queue.run_transcode", side_effect=encode),
                patch(
                    "dedupe.transcode.queue.validate_output",
                    side_effect=lambda plan, **_k: ValidationResult(
                        True,
                        warnings=("Output is not smaller than the source",),
                        output_info=media(plan.temporary_path, size=4000),
                    ),
                ),
            ):
                result = queue._run_one(
                    TranscodeRequest(source, output, "anime_x265_balanced"),
                    CancellationToken(),
                )

            self.assertEqual(result.status, JobStatus.SKIPPED)
            self.assertIn("not smaller than the source", result.message)
            self.assertEqual((result.input_size, result.output_size), (1000, 4000))
            self.assertTrue(source.is_file(), "a discarded encode must never touch its source")
            self.assertFalse(output.exists(), "an output larger than the source must never be committed")
            self.assertFalse(any(root.glob("*.part.mkv")), "the temporary encode must be removed")

    def test_source_cleanup_refuses_every_job_that_did_not_complete(self) -> None:
        from dedupe.actions import FileAction

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "source.mkv"
            source.write_bytes(b"original video")
            stat = source.stat()
            for status in (JobStatus.SKIPPED, JobStatus.FAILED, JobStatus.CANCELLED):
                result = TranscodeResult(
                    "job",
                    status,
                    source,
                    root / "source.encoded.mkv",
                    None,
                    "anime_x265_balanced",
                    input_size=stat.st_size,
                    output_size=stat.st_size * 4,
                    validation=ValidationResult(True, output_info=media(source, size=stat.st_size * 4)),
                    input_sha256=hashlib.sha256(source.read_bytes()).hexdigest(),
                    input_modified_at=stat.st_mtime,
                )
                with self.subTest(status=status), self.assertRaises(ValueError):
                    cleanup_transcode_source(
                        result,
                        action=FileAction.QUARANTINE,
                        journal_path=root / "journal.sqlite3",
                        quarantine_root=root / "quarantine",
                        collection_root=root,
                    )
                self.assertTrue(source.is_file())

    def test_validated_transcode_uses_reversible_quarantine_in_safe_mode(self) -> None:
        from dedupe.actions import FileAction, OperationStatus

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "source.mkv"
            output = root / "source.encoded.mkv"
            source.write_bytes(b"original video")
            output.write_bytes(b"encoded video")
            stat = source.stat()
            result = TranscodeResult(
                "job",
                JobStatus.COMPLETED,
                source,
                output,
                None,
                "anime_x265_balanced",
                input_size=stat.st_size,
                output_size=output.stat().st_size,
                validation=ValidationResult(True, output_info=media(output, size=output.stat().st_size)),
                input_sha256=hashlib.sha256(source.read_bytes()).hexdigest(),
                input_modified_at=stat.st_mtime,
            )
            outcome = cleanup_transcode_source(
                result,
                action=FileAction.QUARANTINE,
                journal_path=root / "journal.sqlite3",
                quarantine_root=root / "quarantine",
                collection_root=root,
            )
            self.assertEqual(outcome.status, OperationStatus.COMPLETED)
            self.assertTrue(outcome.reversible)
            self.assertFalse(source.exists())
            self.assertTrue(outcome.destination.exists())  # type: ignore[union-attr]

    def test_cleanup_only_reports_freed_space_when_the_bytes_actually_leave_the_volume(self) -> None:
        from dedupe.actions import FileAction
        from dedupe.transcode.source_cleanup import cleanup_frees_source_space

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            sources = [root / "library" / "episode.mkv"]
            (root / "library").mkdir()
            sources[0].write_bytes(b"video")

            # A quarantine move inside one volume is a rename: nothing is released.
            self.assertFalse(cleanup_frees_source_space(FileAction.QUARANTINE, sources, root / "quarantine"))
            # Recycle and delete release the bytes wherever the quarantine root points.
            for action in (FileAction.RECYCLE, FileAction.DELETE):
                with self.subTest(action=action):
                    self.assertTrue(cleanup_frees_source_space(action, sources, root / "quarantine"))
            with self.assertRaises(ValueError):
                cleanup_frees_source_space(FileAction.KEEP, sources, root / "quarantine")

    def test_validated_transcode_can_permanently_delete_its_source_when_enabled(self) -> None:
        from dedupe.actions import FileAction, FileActionService, OperationStatus

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "source.mkv"
            output = root / "source.encoded.mkv"
            source.write_bytes(b"original video")
            output.write_bytes(b"encoded")
            stat = source.stat()
            result = TranscodeResult(
                "job",
                JobStatus.COMPLETED,
                source,
                output,
                None,
                "anime_x265_balanced",
                input_size=stat.st_size,
                output_size=output.stat().st_size,
                validation=ValidationResult(True, output_info=media(output, size=output.stat().st_size)),
                input_sha256=hashlib.sha256(source.read_bytes()).hexdigest(),
                input_modified_at=stat.st_mtime,
            )
            journal = root / "journal.sqlite3"
            arguments = {
                "action": FileAction.DELETE,
                "journal_path": journal,
                "quarantine_root": root / "quarantine",
                "collection_root": root,
            }

            refused = cleanup_transcode_source(result, **arguments)  # type: ignore[arg-type]
            self.assertEqual(refused.status, OperationStatus.FAILED)
            self.assertTrue(source.exists(), "delete must stay blocked without the explicit opt-in")

            outcome = cleanup_transcode_source(result, allow_permanent_delete=True, **arguments)  # type: ignore[arg-type]

            self.assertEqual(outcome.status, OperationStatus.COMPLETED)
            self.assertFalse(source.exists())
            self.assertFalse(outcome.reversible)
            self.assertTrue(output.is_file(), "the encoded output must survive its source cleanup")
            self.assertEqual(
                FileActionService(journal, root / "quarantine").recent_operations()[0].action, FileAction.DELETE
            )

    def test_validated_transcode_can_identity_check_and_recycle_its_source(self) -> None:
        from dedupe.actions import FileAction, FileActionService, OperationStatus

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "source.mkv"
            output = root / "source.encoded.mkv"
            source.write_bytes(b"original video")
            output.write_bytes(b"encoded video")
            stat = source.stat()
            output_info = media(output, size=output.stat().st_size)
            result = TranscodeResult(
                "job",
                JobStatus.COMPLETED,
                source,
                output,
                None,
                "anime_x265_balanced",
                input_size=stat.st_size,
                output_size=output.stat().st_size,
                validation=ValidationResult(True, output_info=output_info),
                input_sha256=hashlib.sha256(source.read_bytes()).hexdigest(),
                input_modified_at=stat.st_mtime,
            )
            journal = root / "journal.sqlite3"
            outcome = recycle_transcode_source(
                result,
                journal_path=journal,
                quarantine_root=root / "quarantine",
                collection_root=root,
                recycle=lambda path: Path(path).unlink(),
                allow_unsafe_recycle=True,
            )
            self.assertEqual(outcome.status, OperationStatus.COMPLETED)
            self.assertFalse(source.exists())
            operation = FileActionService(journal, root / "quarantine").recent_operations()[0]
            self.assertEqual(operation.action, FileAction.RECYCLE)

    def test_queue_accepts_request_scoped_custom_preset(self) -> None:
        from dedupe.events import CancellationToken
        from dedupe.transcode.models import EncoderCapability
        from dedupe.transcode.presets import TranscodePreset

        custom = TranscodePreset(
            "custom_test",
            "Custom test",
            "libx265",
            ("-c:v", "libx265", "-crf", "24", "-preset", "medium", "-pix_fmt", "yuv420p10le"),
        )
        request = TranscodeRequest(Path("source.mkv"), Path("output.mkv"), custom.preset_id, custom)
        queue = TranscodeQueue()
        capability = EncoderCapability(custom.encoder, False, False, "custom encoder unavailable")
        with patch.object(queue, "_capability_for_preset", return_value=capability) as check_mock:
            result = queue._run_one(request, CancellationToken())
        self.assertEqual(result.status, JobStatus.FAILED)
        self.assertIn("custom encoder unavailable", result.message)
        check_mock.assert_called_once_with(custom)

    def test_queue_runs_jobs_in_order_and_continues_after_a_failure(self) -> None:
        requests = [
            TranscodeRequest(Path("first.mkv"), Path("first.out.mkv"), "anime_x265_balanced"),
            TranscodeRequest(Path("second.mkv"), Path("second.out.mkv"), "anime_x265_balanced"),
        ]
        produced = [
            TranscodeResult(
                "one",
                JobStatus.FAILED,
                requests[0].input_path,
                requests[0].output_path,
                None,
                requests[0].preset_id,
            ),
            TranscodeResult(
                "two",
                JobStatus.COMPLETED,
                requests[1].input_path,
                requests[1].output_path,
                None,
                requests[1].preset_id,
            ),
        ]
        queue = TranscodeQueue()
        with patch.object(queue, "_run_one", side_effect=produced) as run_mock:
            results = queue.run(requests)
        self.assertEqual(results, produced)
        self.assertEqual([call.args[0] for call in run_mock.call_args_list], requests)

    def test_queue_reports_each_result_to_callback_in_order(self) -> None:
        requests = [
            TranscodeRequest(Path("first.mkv"), Path("first.out.mkv"), "anime_x265_balanced"),
            TranscodeRequest(Path("second.mkv"), Path("second.out.mkv"), "anime_x265_balanced"),
        ]
        produced = [
            TranscodeResult(
                "one", JobStatus.FAILED, requests[0].input_path, requests[0].output_path, None, requests[0].preset_id
            ),
            TranscodeResult(
                "two", JobStatus.COMPLETED, requests[1].input_path, requests[1].output_path, None, requests[1].preset_id
            ),
        ]
        callbacks: list[TranscodeResult] = []
        queue = TranscodeQueue(result_callback=callbacks.append)
        with patch.object(queue, "_run_one", side_effect=produced):
            queue.run(requests)
        self.assertEqual(callbacks, produced)


if __name__ == "__main__":
    unittest.main()
