from __future__ import annotations

import os
from dataclasses import dataclass

from dotenv import load_dotenv

load_dotenv()


def _int(name: str, default: int) -> int:
    """Parse os.getenv(name) as int; use str(default) when the variable is unset."""
    return int(os.getenv(name, str(default)))


def _float(name: str, default: float) -> float:
    """Parse os.getenv(name) as float; use str(default) when the variable is unset."""
    return float(os.getenv(name, str(default)))


@dataclass(frozen=True)
class Settings:
    """Runtime configuration loaded from the environment (.env via load_dotenv in this module)."""
    bot_token: str
    allowed_chat_id: int
    camera_index: int
    frame_width: int
    frame_height: int
    target_fps: int
    pre_motion_seconds: float
    post_motion_seconds: float
    motion_min_area: int
    motion_threshold: int
    cooldown_seconds: float
    manual_clip_seconds: float
    video_dir: str


def load_settings() -> Settings:
    """Build Settings from environment variables; raises if BOT_TOKEN is missing."""
    token = os.getenv("BOT_TOKEN")
    if not token:
        raise RuntimeError("BOT_TOKEN missing in .env")
    return Settings(
        bot_token=token,
        allowed_chat_id=_int("ALLOWED_CHAT_ID", 0),
        camera_index=_int("CAMERA_INDEX", 0),
        frame_width=_int("FRAME_WIDTH", 1280),
        frame_height=_int("FRAME_HEIGHT", 720),
        target_fps=_int("TARGET_FPS", 15),
        pre_motion_seconds=_float("PRE_MOTION_SECONDS", 3.0),
        post_motion_seconds=_float("POST_MOTION_SECONDS", 7.0),
        motion_min_area=_int("MOTION_MIN_AREA", 2500),
        motion_threshold=_int("MOTION_THRESHOLD", 25),
        cooldown_seconds=_float("COOLDOWN_SECONDS", 5.0),
        manual_clip_seconds=_float("MANUAL_CLIP_SECONDS", 5.0),
        video_dir=os.getenv("VIDEO_DIR", "./clips"),
    )
