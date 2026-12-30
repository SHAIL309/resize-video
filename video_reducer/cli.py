"""Command-line interface for video-reducer."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .compressor import (
    PRESET_CRF,
    RESOLUTION_HEIGHTS,
    VIDEO_EXTENSIONS,
    CompressionOptions,
    compress_video,
)


def _format_size(num_bytes: int) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if abs(num_bytes) < 1024.0:
            return f"{num_bytes:.2f} {unit}"
        num_bytes /= 1024.0  # type: ignore[assignment]
    return f"{num_bytes:.2f} TB"


def _collect_inputs(target: Path) -> list[Path]:
    if target.is_file():
        return [target]
    if target.is_dir():
        files = [
            p
            for p in sorted(target.iterdir())
            if p.is_file()
            and p.suffix.lower() in VIDEO_EXTENSIONS
            and not p.stem.endswith("_reduced")
        ]
        return files
    raise FileNotFoundError(f"Path not found: {target}")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="reduce-video",
        description="Reduce video file size locally using FFmpeg.",
    )
    parser.add_argument(
        "input",
        type=Path,
        help="Path to a video file or a directory of videos.",
    )
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        default=None,
        help="Output file (for single input) or output directory (for batch).",
    )
    parser.add_argument(
        "-p",
        "--preset",
        choices=list(PRESET_CRF.keys()),
        default="balanced",
        help="Quality/size preset (default: balanced).",
    )
    parser.add_argument(
        "-c",
        "--codec",
        choices=["h264", "h265"],
        default="h264",
        help="Video codec (default: h264; h265 gives smaller files).",
    )
    parser.add_argument(
        "-r",
        "--resolution",
        choices=["original", *RESOLUTION_HEIGHTS.keys()],
        default="original",
        help="Max output height, preserving aspect ratio (default: original).",
    )
    parser.add_argument(
        "-t",
        "--target-size",
        type=float,
        default=None,
        metavar="MB",
        help="Target output file size in MB (uses 2-pass encoding).",
    )
    parser.add_argument(
        "--audio-bitrate",
        type=int,
        default=128,
        metavar="KBPS",
        help="AAC audio bitrate in kbps (default: 128).",
    )
    parser.add_argument(
        "--no-audio",
        action="store_true",
        help="Strip audio track completely.",
    )
    parser.add_argument(
        "--speed",
        choices=["ultrafast", "fast", "medium", "slow"],
        default="medium",
        help="FFmpeg encoding speed/efficiency tradeoff (default: medium).",
    )
    parser.add_argument(
        "-y",
        "--overwrite",
        action="store_true",
        help="Overwrite existing output files.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        inputs = _collect_inputs(args.input)
    except FileNotFoundError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    if not inputs:
        print("No supported video files found.", file=sys.stderr)
        return 1

    options = CompressionOptions(
        preset=args.preset,
        codec=args.codec,
        resolution=args.resolution,
        target_size_mb=args.target_size,
        audio_bitrate_kbps=args.audio_bitrate,
        no_audio=args.no_audio,
        speed_preset=args.speed,
        overwrite=args.overwrite,
    )

    is_batch = args.input.is_dir()
    total_original = 0
    total_compressed = 0

    for idx, src in enumerate(inputs, start=1):
        if is_batch and args.output is not None:
            dst = args.output / f"{src.stem}_reduced.mp4"
        elif not is_batch:
            dst = args.output
        else:
            dst = None

        print(f"[{idx}/{len(inputs)}] Compressing {src.name}...")
        try:
            result = compress_video(
                src,
                dst,
                options,
                progress_callback=lambda msg: print(f"  {msg}"),
            )
        except Exception as exc:
            print(f"  Failed: {exc}", file=sys.stderr)
            continue

        total_original += result.original_bytes
        total_compressed += result.compressed_bytes
        print(
            f"  Done in {result.elapsed_seconds:.1f}s: "
            f"{_format_size(result.original_bytes)} -> {_format_size(result.compressed_bytes)} "
            f"({result.reduction_percent:.1f}% smaller) -> {result.output_path}"
        )

    if len(inputs) > 1 and total_original > 0:
        saved_pct = ((total_original - total_compressed) / total_original) * 100.0
        print(
            f"\nBatch total: {_format_size(total_original)} -> {_format_size(total_compressed)} "
            f"({saved_pct:.1f}% smaller)"
        )

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
