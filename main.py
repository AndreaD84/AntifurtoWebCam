from __future__ import annotations

import asyncio
import logging
import os
import time
from collections import deque

from bot import BotState, build_application
from camera import CameraProducer
from config import Settings, load_settings
from motion import MotionDetector
from recorder import ensure_telegram_compatible, write_clip

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
log = logging.getLogger("main")


async def _finish_manual_clip(
    settings: Settings,
    app,
    state: BotState,
    cam: CameraProducer,
    queue: asyncio.Queue,
    frames: list,
    fps: int,
    size: tuple[int, int],
    temp_cam: bool,
) -> None:
    """Encode and send a /clip recording; stop the camera again if it was started only for this clip."""
    try:
        await _process_event(
            settings,
            app,
            state,
            frames,
            fps,
            size,
            caption="Manual clip",
        )
    finally:
        if temp_cam and not state.armed:
            cam.stop()
            try:
                queue.put_nowait((time.monotonic(), None))
            except asyncio.QueueFull:
                try:
                    queue.get_nowait()
                except asyncio.QueueEmpty:
                    pass
                queue.put_nowait((time.monotonic(), None))


async def consumer_loop(
    settings: Settings,
    queue: asyncio.Queue,
    state: BotState,
    app,
    cam: CameraProducer,
) -> None:
    """Process frames from the camera queue: motion-based clips when armed, manual /clip when requested."""
    fps = settings.target_fps
    pre_n = max(1, int(settings.pre_motion_seconds * fps))
    post_n = max(1, int(settings.post_motion_seconds * fps))
    size = (settings.frame_width, settings.frame_height)

    pre_buffer: deque = deque(maxlen=pre_n)
    detector = MotionDetector(settings.motion_min_area, settings.motion_threshold)

    cooldown_until = 0.0
    recording = False
    pre_snapshot: list = []
    post_frames: list = []
    remaining_post = 0

    while True:
        _ts, frame = await queue.get()
        if frame is None:
            if state.manual_clip_collect > 0:
                state.manual_clip_collect = 0
                state.manual_clip_buffer.clear()
                state.manual_clip_ok = False
                state.manual_clip_done_event.set()
            recording = False
            pre_snapshot = []
            post_frames = []
            remaining_post = 0
            pre_buffer.clear()
            detector.reset()
            continue

        if state.manual_clip_collect > 0:
            state.manual_clip_buffer.append(frame)
            state.manual_clip_collect -= 1
            if state.manual_clip_collect == 0:
                clip_frames = list(state.manual_clip_buffer)
                state.manual_clip_buffer.clear()
                temp = state.manual_clip_temp_cam
                state.manual_clip_temp_cam = False
                state.manual_clip_ok = True
                state.manual_clip_done_event.set()
                asyncio.create_task(
                    _finish_manual_clip(
                        settings,
                        app,
                        state,
                        cam,
                        queue,
                        clip_frames,
                        fps,
                        size,
                        temp,
                    )
                )
            continue

        if not state.armed:
            recording = False
            pre_snapshot = []
            post_frames = []
            remaining_post = 0
            pre_buffer.clear()
            detector.reset()
            continue

        if not recording:
            pre_buffer.append(frame)
            if (
                time.monotonic() >= cooldown_until
                and detector.detect(frame)
            ):
                log.info("Motion detected, starting clip")
                pre_snapshot = list(pre_buffer)
                post_frames = []
                remaining_post = post_n
                recording = True
        else:
            post_frames.append(frame)
            remaining_post -= 1
            if remaining_post <= 0:
                cooldown_until = time.monotonic() + settings.cooldown_seconds
                clip_frames = pre_snapshot + post_frames
                pre_snapshot = []
                post_frames = []
                recording = False
                pre_buffer.clear()
                detector.reset()
                asyncio.create_task(
                    _process_event(settings, app, state, clip_frames, fps, size)
                )


async def _process_event(
    settings: Settings,
    app,
    state: BotState,
    frames: list,
    fps: int,
    size: tuple[int, int],
    caption: str = "Motion detected",
) -> None:
    """Write frames to an MP4, optionally transcode for Telegram, send to the group, then delete temp files."""
    if state.allowed_chat_id == 0:
        log.warning("ALLOWED_CHAT_ID not configured; skipping send")
        return
    try:
        path = await write_clip(frames, fps, size, settings.video_dir)
        send_path = await ensure_telegram_compatible(path)
        if send_path != path:
            log.info("Using Telegram-compatible transcoded clip: %s", send_path)
        if not os.path.exists(path):
            raise RuntimeError("Clip file was not created")
        file_size = os.path.getsize(send_path)
        if file_size <= 0:
            raise RuntimeError("Clip file is empty")
        try:
            with open(send_path, "rb") as fh:
                await app.bot.send_video(
                    chat_id=state.allowed_chat_id,
                    video=fh,
                    caption=caption,
                )
        except Exception:
            log.exception("send_video failed, falling back to send_document")
            with open(send_path, "rb") as fh:
                await app.bot.send_document(
                    chat_id=state.allowed_chat_id,
                    document=fh,
                    caption=f"{caption} (video document)",
                )
        try:
            os.remove(path)
        except OSError:
            pass
        if send_path != path:
            try:
                os.remove(send_path)
            except OSError:
                pass
    except Exception:
        log.exception("Failed to write/send motion clip")


async def main() -> None:
    """Load settings, start the Telegram bot, and run the frame consumer until interrupted."""
    settings = load_settings()
    queue: asyncio.Queue = asyncio.Queue(maxsize=1)
    cam = CameraProducer(
        index=settings.camera_index,
        width=settings.frame_width,
        height=settings.frame_height,
        target_fps=settings.target_fps,
        loop=asyncio.get_running_loop(),
        queue=queue,
    )

    async def on_armed() -> None:
        """Start capturing from the webcam when the user arms the alarm via /on."""
        cam.start()
        log.info("Camera started (armed)")

    async def on_disarmed() -> None:
        """Stop the camera and push a sentinel so the consumer clears motion/manual state."""
        cam.stop()
        try:
            queue.put_nowait((time.monotonic(), None))
        except asyncio.QueueFull:
            try:
                queue.get_nowait()
            except asyncio.QueueEmpty:
                pass
            queue.put_nowait((time.monotonic(), None))
        log.info("Camera stopped (disarmed)")

    state = BotState(
        allowed_chat_id=settings.allowed_chat_id,
        on_armed=on_armed,
        on_disarmed=on_disarmed,
        manual_clip_seconds=settings.manual_clip_seconds,
        target_fps=settings.target_fps,
    )
    state.cam = cam
    state.queue = queue
    app = build_application(settings.bot_token, state)

    await app.initialize()
    await app.start()
    await app.updater.start_polling(allowed_updates=["message"])
    log.info("Started; camera is OFF until /on. Set ALLOWED_CHAT_ID in .env for your group.")

    consumer = asyncio.create_task(
        consumer_loop(settings, queue, state, app, cam)
    )

    try:
        await asyncio.Event().wait()
    finally:
        consumer.cancel()
        try:
            await consumer
        except asyncio.CancelledError:
            pass
        cam.stop()
        await app.updater.stop()
        await app.stop()
        await app.shutdown()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
