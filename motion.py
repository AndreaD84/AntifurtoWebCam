from __future__ import annotations

import cv2
import numpy as np


class MotionDetector:
    """Frame differencing on blurred grayscale: motion if any contour exceeds min_area."""

    def __init__(self, min_area: int, threshold: int) -> None:
        """min_area: minimum changed region size in pixels; threshold: pixel diff sensitivity."""
        self.min_area = min_area
        self.threshold = threshold
        self._prev_gray: np.ndarray | None = None

    def reset(self) -> None:
        """Clear the previous frame reference (e.g. after disarm or end of a clip)."""
        self._prev_gray = None

    def detect(self, frame: np.ndarray) -> bool:
        """Return True if motion exceeds min_area compared to the previous frame; updates internal state."""
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        gray = cv2.GaussianBlur(gray, (21, 21), 0)
        if self._prev_gray is None:
            self._prev_gray = gray
            return False
        diff = cv2.absdiff(self._prev_gray, gray)
        self._prev_gray = gray
        thresh = cv2.threshold(diff, self.threshold, 255, cv2.THRESH_BINARY)[1]
        thresh = cv2.dilate(thresh, None, iterations=2)
        contours, _ = cv2.findContours(thresh, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        return any(cv2.contourArea(c) >= self.min_area for c in contours)
