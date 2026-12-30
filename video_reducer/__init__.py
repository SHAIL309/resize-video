"""Local video file size reducer."""

from .compressor import CompressionOptions, CompressionResult, compress_video, find_ffmpeg

__all__ = [
    "CompressionOptions",
    "CompressionResult",
    "compress_video",
    "find_ffmpeg",
]
