from __future__ import annotations

import asyncio
import logging
import threading
import time

import cv2

log = logging.getLogger(__name__)


class CameraProducer:
    """Read frames in a worker thread and push (timestamp, frame) pairs to an asyncio queue."""

    def __init__(
        self,
        index: int,
        width: int,
        height: int,
        target_fps: int,
        loop: asyncio.AbstractEventLoop,
        queue: asyncio.Queue,
    ) -> None:
        """index: OpenCV camera device; queue receives latest frame only (drops if full)."""
        self.index = index
        self.width = width
        self.height = height
        self.target_fps = max(1, target_fps)
        self.loop = loop
        self.queue = queue
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        """Start the background capture thread if it is not already running."""
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="camera", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        """Signal the capture thread to exit and wait briefly for it to finish."""
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=2)
            self._thread = None

    def _run(self) -> None:
        """Open the camera and loop: read frames at target_fps and schedule _enqueue on the asyncio loop."""
        cap = cv2.VideoCapture(self.index)
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, self.width)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self.height)
        cap.set(cv2.CAP_PROP_FPS, self.target_fps)
        if not cap.isOpened():
            log.error("Cannot open camera index %s", self.index)
            return
        period = 1.0 / self.target_fps
        try:
            while not self._stop.is_set():
                t0 = time.monotonic()
                ok, frame = cap.read()
                if not ok or frame is None:
                    time.sleep(0.05)
                    continue
                ts = time.monotonic()
                self.loop.call_soon_threadsafe(self._enqueue, ts, frame)
                dt = time.monotonic() - t0
                if dt < period:
                    time.sleep(period - dt)
        finally:
            cap.release()

    def _enqueue(self, ts: float, frame) -> None:
        """Put one frame on the queue from the event loop thread; drop oldest if the queue is full."""
        if self.queue.full():
            try:
                self.queue.get_nowait()
            except asyncio.QueueEmpty:
                pass
        try:
            self.queue.put_nowait((ts, frame))
        except asyncio.QueueFull:
            pass
