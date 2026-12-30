"""Core video compression engine powered by FFmpeg."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Literal

PresetName = Literal["high", "balanced", "compact", "tiny"]
CodecName = Literal["h264", "h265"]

PRESET_CRF: dict[PresetName, int] = {
    "high": 20,
    "balanced": 24,
    "compact": 28,
    "tiny": 32,
}

RESOLUTION_HEIGHTS: dict[str, int] = {
    "1080p": 1080,
    "720p": 720,
    "480p": 480,
    "360p": 360,
}

VIDEO_EXTENSIONS = {".mp4", ".mov", ".mkv", ".avi", ".webm", ".m4v"}


@dataclass(slots=True)
class CompressionOptions:
    """Configuration for compressing a video file."""

    preset: PresetName = "balanced"
    codec: CodecName = "h264"
    resolution: str = "original"
    target_size_mb: float | None = None
    audio_bitrate_kbps: int = 128
    no_audio: bool = False
    speed_preset: str = "medium"
    overwrite: bool = False


@dataclass(slots=True)
class CompressionResult:
    """Outcome of a single video compression run."""

    input_path: Path
    output_path: Path
    original_bytes: int
    compressed_bytes: int
    elapsed_seconds: float

    @property
    def saved_bytes(self) -> int:
        return self.original_bytes - self.compressed_bytes

    @property
    def reduction_percent(self) -> float:
        if self.original_bytes <= 0:
            return 0.0
        return (self.saved_bytes / self.original_bytes) * 100.0


def find_ffmpeg() -> str:
    """Locate an ffmpeg binary on PATH or via imageio-ffmpeg."""
    system_ffmpeg = shutil.which("ffmpeg")
    if system_ffmpeg:
        return system_ffmpeg

    try:
        import imageio_ffmpeg

        return imageio_ffmpeg.get_ffmpeg_exe()
    except ImportError as exc:
        raise RuntimeError(
            "FFmpeg not found. Install system ffmpeg or `pip install imageio-ffmpeg`."
        ) from exc


def get_video_duration(input_path: Path, ffmpeg_bin: str) -> float:
    """Return video duration in seconds by parsing ffmpeg stderr."""
    cmd = [ffmpeg_bin, "-i", str(input_path)]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    match = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", proc.stderr)
    if not match:
        raise RuntimeError(f"Could not determine duration for {input_path}")
    hours, minutes, seconds = map(float, match.groups())
    return hours * 3600 + minutes * 60 + seconds


def _build_scale_filter(resolution: str) -> list[str]:
    if resolution == "original":
        return []
    if resolution not in RESOLUTION_HEIGHTS:
        valid = ", ".join(["original", *RESOLUTION_HEIGHTS.keys()])
        raise ValueError(f"Unsupported resolution '{resolution}'. Choose from: {valid}")
    height = RESOLUTION_HEIGHTS[resolution]
    # Keep aspect ratio and ensure width is divisible by 2 for yuv420p.
    return ["-vf", f"scale=-2:'min({height},ih)'"]


def _codec_args(codec: CodecName) -> list[str]:
    if codec == "h264":
        return ["-c:v", "libx264", "-pix_fmt", "yuv420p"]
    if codec == "h265":
        return ["-c:v", "libx265", "-tag:v", "hvc1", "-pix_fmt", "yuv420p"]
    raise ValueError(f"Unsupported codec: {codec}")


def _audio_args(options: CompressionOptions) -> list[str]:
    if options.no_audio:
        return ["-an"]
    return ["-c:a", "aac", "-b:a", f"{options.audio_bitrate_kbps}k"]


def _run_ffmpeg(cmd: list[str]) -> None:
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"FFmpeg failed:\n{proc.stderr.strip()}")


def compress_video(
    input_path: Path,
    output_path: Path | None = None,
    options: CompressionOptions | None = None,
    progress_callback: Callable[[str], None] | None = None,
) -> CompressionResult:
    """Compress a single video file and return size/timing metrics."""
    options = options or CompressionOptions()
    input_path = Path(input_path).expanduser().resolve()
    if not input_path.is_file():
        raise FileNotFoundError(f"Input file not found: {input_path}")

    if output_path is None:
        output_path = input_path.with_name(f"{input_path.stem}_reduced.mp4")
    else:
        output_path = Path(output_path).expanduser().resolve()

    if output_path.exists() and not options.overwrite:
        raise FileExistsError(
            f"Output file already exists: {output_path}. Use overwrite=True to replace."
        )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    ffmpeg_bin = find_ffmpeg()
    original_bytes = input_path.stat().st_size
    start = time.monotonic()

    common_flags = [
        ffmpeg_bin,
        "-y" if options.overwrite else "-n",
        "-hide_banner",
        "-loglevel",
        "error",
        "-i",
        str(input_path),
        *_build_scale_filter(options.resolution),
        *_codec_args(options.codec),
        "-preset",
        options.speed_preset,
        "-movflags",
        "+faststart",
    ]

    if options.target_size_mb is not None:
        duration = get_video_duration(input_path, ffmpeg_bin)
        if duration <= 0:
            raise RuntimeError("Video duration must be positive for target-size mode.")

        total_bits = options.target_size_mb * 8 * 1024 * 1024
        audio_bps = 0 if options.no_audio else options.audio_bitrate_kbps * 1000
        # Reserve a 3% container overhead margin.
        video_bps = max(int((total_bits * 0.97 / duration) - audio_bps), 100_000)

        with tempfile.TemporaryDirectory() as tmp_dir:
            passlog = str(Path(tmp_dir) / "ffmpeg2pass")
            if progress_callback:
                progress_callback(
                    f"Pass 1/2 (target {options.target_size_mb:.1f} MB, {video_bps // 1000} kbps)..."
                )
            pass1_cmd = [
                *common_flags,
                "-b:v",
                str(video_bps),
                "-pass",
                "1",
                "-passlogfile",
                passlog,
                "-an",
                "-f",
                "mp4",
                os.devnull,
            ]
            _run_ffmpeg(pass1_cmd)

            if progress_callback:
                progress_callback("Pass 2/2 encoding...")
            pass2_cmd = [
                *common_flags,
                "-b:v",
                str(video_bps),
                "-pass",
                "2",
                "-passlogfile",
                passlog,
                *_audio_args(options),
                str(output_path),
            ]
            _run_ffmpeg(pass2_cmd)
    else:
        crf = PRESET_CRF[options.preset]
        if progress_callback:
            progress_callback(f"Encoding ({options.codec}, preset={options.preset}, CRF={crf})...")
        cmd = [
            *common_flags,
            "-crf",
            str(crf),
            *_audio_args(options),
            str(output_path),
        ]
        _run_ffmpeg(cmd)

    elapsed = time.monotonic() - start
    compressed_bytes = output_path.stat().st_size
    return CompressionResult(
        input_path=input_path,
        output_path=output_path,
        original_bytes=original_bytes,
        compressed_bytes=compressed_bytes,
        elapsed_seconds=elapsed,
    )
