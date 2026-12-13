"""The webcam, set up for hand tracking.

In a dim room the camera's automatic mode holds each picture for about 1/8 second: only 8 pictures per
second, and a moving hand is blurred. Then NOVA uses a shorter exposure and brightens the picture itself,
if the room has enough light for that. (Media Foundation claims 30 per second here, but most of those are copies.)

The short exposure stays in the camera after a program closes, so it is put back when NOVA stops, and
again at the next start if it was killed. By hand: python camera.py --restore
"""
import os

os.environ.setdefault("OPENCV_VIDEOIO_MSMF_ENABLE_HW_TRANSFORMS", "0")  # Media Foundation opens in 1 s, not 7

import sys  # noqa: E402
import time  # noqa: E402

import cv2  # noqa: E402

from paths import DATA  # noqa: E402

CHANGED = DATA / "camera_changed.tmp"  # exists only while the camera's own settings are changed
GOOD_FPS = 20                  # automatic mode is fine if it reaches this
SHORT_EXPOSURE = -4            # 1/16 second
ENOUGH_LIGHT = 9               # the short picture must be at least this bright (0-255)
TARGET_BRIGHTNESS, MAX_GAIN = 105, 12


def restore(index=0):
    """Put the camera back to its own automatic settings, if NOVA changed them."""
    if not CHANGED.exists():
        return
    cap = cv2.VideoCapture(index, cv2.CAP_MSMF)  # DirectShow cannot switch automatic exposure back on
    done = cap.isOpened() and cap.set(cv2.CAP_PROP_AUTO_EXPOSURE, 1)
    cap.release()
    time.sleep(0.4)
    if done:
        CHANGED.unlink(missing_ok=True)


class Camera:
    def __init__(self, cap, index):
        self._cap, self._index, self._gain = cap, index, 1.0
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
        self.mode = self._choose()

    def _measure(self):
        """(pictures per second, brightness) once the picture has settled: it starts fast, then slows down."""
        mean, settle = 0.0, time.monotonic() + 1.5
        while time.monotonic() < settle and self._cap.read()[0]:
            pass
        start = time.monotonic()
        for _ in range(8):
            ok, frame = self._cap.read()
            if not ok:
                return 0.0, 0.0
            mean = float(frame.mean())
        return 8 / max(time.monotonic() - start, 1e-3), mean

    def _choose(self):
        fps, _ = self._measure()
        if fps >= GOOD_FPS:
            return f"automatic, {fps:.0f} pictures per second"
        CHANGED.touch()
        self._cap.set(cv2.CAP_PROP_EXPOSURE, SHORT_EXPOSURE)
        faster, mean = self._measure()
        if faster > fps * 1.15 and mean >= ENOUGH_LIGHT:
            return f"dim room, {faster:.0f} pictures per second (automatic gave {fps:.0f})"
        self._cap.release()
        time.sleep(0.4)
        restore(self._index)
        self._cap.open(self._index, cv2.CAP_DSHOW)
        self._cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
        self._cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
        return f"automatic, only {fps:.0f} pictures per second: turn on a light"

    def read(self):
        ok, frame = self._cap.read()
        if ok:
            want = min(max(TARGET_BRIGHTNESS / max(float(frame[::8, ::8].mean()), 1.0), 1.0), MAX_GAIN)
            self._gain += 0.2 * (want - self._gain)  # follow the light slowly, so the picture does not flicker
            if self._gain > 1.15:
                frame = cv2.convertScaleAbs(cv2.GaussianBlur(frame, (3, 3), 0), alpha=self._gain)
        return ok, frame

    def release(self):
        self._cap.release()
        time.sleep(0.4)
        restore(self._index)


def open_camera(index=0):
    """The camera, or None if there is none or another program is using it."""
    restore(index)  # left over from a NOVA that was killed
    cap = cv2.VideoCapture(index, cv2.CAP_DSHOW)
    if not cap.isOpened():
        return None
    camera = Camera(cap, index)
    print(f"[camera] {camera.mode}")
    return camera


if __name__ == "__main__" and "--restore" in sys.argv:
    restore()
