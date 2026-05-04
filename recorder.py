from __future__ import annotations

import asyncio
import os
import shutil
import subprocess
from datetime import datetime
from typing import Iterable

import cv2


async def write_clip(frames: Iterable, fps: int, size: tuple[int, int], video_dir: str) -> str:
    """Encode BGR frames to a timestamped MP4 under video_dir (blocking work runs in a thread)."""
    os.makedirs(video_dir, exist_ok=True)
    name = datetime.now().strftime("motion_%Y%m%d_%H%M%S.mp4")
    path = os.path.join(video_dir, name)
    return await asyncio.to_thread(_write_sync, list(frames), fps, size, path)


def _write_sync(frames, fps: int, size: tuple[int, int], path: str) -> str:
    """Synchronous OpenCV VideoWriter path used by write_clip."""
    fourcc = cv2.VideoWriter_fourcc(*"mp4v")
    writer = cv2.VideoWriter(path, fourcc, float(fps), size)
    if not writer.isOpened():
        raise RuntimeError(f"Cannot open VideoWriter for output path: {path}")
    try:
        for frame in frames:
            writer.write(frame)
    finally:
        writer.release()
    return path


async def ensure_telegram_compatible(path: str) -> str:
    """Transcode to H.264/AAC MP4 when ffmpeg is available."""
    return await asyncio.to_thread(_ensure_telegram_compatible_sync, path)


def _ensure_telegram_compatible_sync(path: str) -> str:
    """If ffmpeg exists, produce an H.264/yuv420p MP4 suitable for Telegram; otherwise return path."""
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg is None:
        return path

    root, _ext = os.path.splitext(path)
    out_path = f"{root}_tg.mp4"
    cmd = [
        ffmpeg,
        "-y",
        "-i",
        path,
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        "-preset",
        "veryfast",
        "-movflags",
        "+faststart",
        "-c:a",
        "aac",
        "-b:a",
        "128k",
        out_path,
    ]

    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    except OSError:
        return path

    if proc.returncode != 0 or not os.path.exists(out_path) or os.path.getsize(out_path) == 0:
        return path
    return out_path
