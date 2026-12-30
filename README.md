# Video Reducer

A local Python tool to reduce video file sizes using FFmpeg—no cloud uploads required.

## Features

- **Quality presets**: `high` (CRF 20), `balanced` (CRF 24), `compact` (CRF 28), `tiny` (CRF 32)
- **Target file size mode**: 2-pass encoding to hit a specific MB target (e.g. for Discord, email, or WhatsApp)
- **Codec support**: `h264` (broadest compatibility) and `h265` (smaller files)
- **Resolution scaling**: Downscale to `1080p`, `720p`, `480p`, or `360p` while preserving aspect ratio
- **Batch processing**: Compress a single video or an entire folder
- **Zero-setup FFmpeg**: Uses system `ffmpeg` if installed, or falls back to `imageio-ffmpeg`

## Setup

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
```

## Usage

```bash
# Balanced compression (default)
reduce-video input.mov

# Target a specific file size (e.g. 10 MB)
reduce-video input.mp4 --target-size 10

# Smaller file with H.265 and 720p downscaling
reduce-video input.mp4 -p compact -c h265 -r 720p

# Batch compress all videos in a folder
reduce-video ./videos -o ./compressed
```
