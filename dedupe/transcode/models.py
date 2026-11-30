from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path

from .presets import TranscodePreset


class JobStatus(str, Enum):
    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"
    SKIPPED = "skipped"


class OutputLayout(str, Enum):
    """Where a finished encode ends up, and under what name."""

    #: Take over the source's own path and name. The encode is staged beside the
    #: source and moved into place only after the source has been cleaned up, so
    #: this layout requires a cleanup action.
    REPLACE = "replace"
    #: Rebuild the source tree under a chosen output folder, keeping every
    #: original filename. The only layout that can put outputs on another drive.
    MIRROR = "mirror"
    #: Write `<stem>.<preset_id>.mkv` next to the source (or into a single flat
    #: output folder). Keeps both files side by side for comparison.
    BESIDE = "beside"


@dataclass(frozen=True, slots=True)
class TranscodeRequest:
    input_path: Path
    output_path: Path
    preset_id: str
    preset: TranscodePreset | None = None


@dataclass(frozen=True, slots=True)
class StreamInfo:
    index: int
    kind: str
    codec: str | None = None
    width: int | None = None
    height: int | None = None
    channels: int | None = None
    language: str | None = None
    title: str | None = None
    frame_rate: float | None = None
    bit_rate: int | None = None
    #: A still image carried as a video stream: Matroska cover art (`cover.jpg`
    #: attachments) or an MP4 thumbnail. It is part of the file, not the video.
    attached_pic: bool = False
    #: Attachment name and MIME type from the stream tags (Matroska attachments).
    filename: str | None = None
    mimetype: str | None = None
    #: The stream's ENCODER tag, e.g. "Lavc62.36.101 libx265" when FFmpeg wrote it.
    encoder: str | None = None


@dataclass(frozen=True, slots=True)
class MediaInfo:
    path: Path
    size: int
    duration: float
    format_name: str | None
    streams: tuple[StreamInfo, ...]
    chapter_count: int = 0

    def stream_count(self, kind: str) -> int:
        return sum(stream.kind == kind for stream in self.streams)


@dataclass(frozen=True, slots=True)
class EncoderCapability:
    encoder: str
    listed: bool
    initialized: bool
    message: str = ""

    @property
    def available(self) -> bool:
        return self.listed and self.initialized


@dataclass(frozen=True, slots=True)
class TranscodePlan:
    job_id: str
    input_path: Path
    output_path: Path
    temporary_path: Path
    log_path: Path
    preset_id: str
    input_info: MediaInfo
    command: tuple[str, ...]
    #: Commands that must succeed before `command` runs (cover-art extraction).
    preparation_commands: tuple[tuple[str, ...], ...] = ()
    #: Scratch files the preparation commands create; removed after the encode.
    scratch_paths: tuple[Path, ...] = ()


@dataclass(frozen=True, slots=True)
class TranscodeProgress:
    job_id: str
    input_path: Path
    seconds: float
    duration: float
    percent: float
    speed: str | None = None
    fps: float | None = None
    message: str = ""


@dataclass(frozen=True, slots=True)
class ValidationResult:
    valid: bool
    errors: tuple[str, ...] = ()
    warnings: tuple[str, ...] = ()
    output_info: MediaInfo | None = None


@dataclass(frozen=True, slots=True)
class RunnerResult:
    status: JobStatus
    return_code: int | None
    elapsed_seconds: float
    message: str = ""


@dataclass(frozen=True, slots=True)
class TranscodeResult:
    job_id: str
    status: JobStatus
    input_path: Path
    output_path: Path
    log_path: Path | None
    preset_id: str
    message: str = ""
    input_size: int = 0
    output_size: int = 0
    elapsed_seconds: float = 0.0
    validation: ValidationResult | None = None
    warnings: tuple[str, ...] = field(default_factory=tuple)
    input_info: MediaInfo | None = None
    output_sha256: str | None = None
    input_modified_at: float | None = None
    input_sha256: str | None = None
    output_modified_at: float | None = None

    @property
    def saved_bytes(self) -> int:
        return self.input_size - self.output_size

    @property
    def savings_percent(self) -> float:
        if self.input_size <= 0:
            return 0.0
        return 100.0 * self.saved_bytes / self.input_size
