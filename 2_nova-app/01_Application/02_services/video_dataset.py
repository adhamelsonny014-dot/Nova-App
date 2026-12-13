"""The gesture dataset: video clips -> MediaPipe hand skeleton -> DollarPy points (like Lab 5's getPoints).

Clips are 04_data/gesture_dataset/<gesture>/sample_NN.mp4, made by 03_tools/record_dataset.py. They are
already mirrored, so moving right in the clip is moving right on the screen.

Reading the skeleton out of a clip takes about a second, so the points are kept in
04_data/gesture_points_cache.npz. That file is only a speed-up: it is rebuilt from the videos when missing.
"""
import cv2
import mediapipe as mp
import numpy as np
from mediapipe.tasks import python as mp_python
from mediapipe.tasks.python import vision

from gestures import (GESTURE_SHAPES, MIDDLE_MCP, SYNTHETIC_TEMPLATES, StrokeDetector, _dist,
                      build_templates, to_stroke)
from paths import DATA, GESTURE_DATASET as DATASET, HAND_MODEL as MODEL

CACHE = DATA / "gesture_points_cache.npz"


def create_landmarker():
    return vision.HandLandmarker.create_from_options(vision.HandLandmarkerOptions(
        base_options=mp_python.BaseOptions(model_asset_path=str(MODEL)),
        running_mode=vision.RunningMode.VIDEO, num_hands=1,
        min_hand_detection_confidence=0.5, min_hand_presence_confidence=0.5, min_tracking_confidence=0.5))


def detect(landmarker, frame, ts):
    """One BGR frame -> 21 hand landmarks [(x, y), ...], or None without a hand. ts: milliseconds, increasing."""
    return detect_3d(landmarker, frame, ts)[0]


def detect_3d(landmarker, frame, ts):
    """Like detect, plus the same 21 points in real space [(x, y, z), ...] in metres: (landmarks, world)."""
    image = mp.Image(image_format=mp.ImageFormat.SRGB, data=cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
    result = landmarker.detect_for_video(image, ts)
    if not result.hand_landmarks:
        return None, None
    return ([(p.x, p.y) for p in result.hand_landmarks[0]],
            [(p.x, p.y, p.z) for p in result.hand_world_landmarks[0]])


def direction_ok(gesture, points):
    """A swipe must go the way its name says; a circle must be round (either way), not a straight line."""
    dx, dy = points[-1][0] - points[0][0], points[-1][1] - points[0][1]
    if gesture.startswith("swipe"):
        name = ("swipe_right" if dx > 0 else "swipe_left") if abs(dx) > abs(dy) else \
               ("swipe_down" if dy > 0 else "swipe_up")
        return name == gesture
    xs, ys = zip(*points)
    sides = sorted((max(xs) - min(xs), max(ys) - min(ys)))
    return sides[0] > 0.4 * sides[1]


class _StrokeCollector(StrokeDetector):
    """The live service's stroke segmentation, but returns the raw path instead of a label. More forgiving,
    because a clip is known to contain a gesture: slower movements count too."""

    COOLDOWN = 0.0
    START_SPEED = 0.6
    MAX_DURATION = 2.2

    def __init__(self):
        super().__init__(SYNTHETIC_TEMPLATES)

    def on_stroke(self, points):
        length = sum(_dist(a, b) for a, b in zip(points, points[1:]))
        return points if len(points) >= 4 and length >= self.MIN_LENGTH else None


def get_points(video, gesture):
    """The palm path of the gesture in a clip, or None if the clip does not show one."""
    cap = cv2.VideoCapture(str(video))
    fps = cap.get(cv2.CAP_PROP_FPS) or 30
    strokes, found, i = _StrokeCollector(), [], 0
    with create_landmarker() as landmarker:
        while True:
            ok, frame = cap.read()
            if not ok:
                break
            t = i / fps
            lm = detect(landmarker, frame, int(t * 1000) + i)
            if lm:  # a blurred frame can lose the hand or its shape for a moment; the movement goes on
                found.append(strokes.update(to_stroke(lm[MIDDLE_MCP]), "palm", t))
            i += 1
    cap.release()
    if strokes._path:  # still moving when the clip ended
        found.append(strokes._finish(i / fps))
    found = [p for p in found if p and direction_ok(gesture, p)]
    # The biggest movement is the gesture; smaller ones are the hand getting into position.
    return max(found, key=lambda p: sum(_dist(a, b) for a, b in zip(p, p[1:])), default=None)


def clips(gesture, dataset=DATASET):
    return sorted((dataset / gesture).glob("sample_*.mp4"))


def load_samples(dataset=DATASET, cache_file=CACHE):
    """Points of every clip: {gesture: [[(x, y), ...], ...]} sorted by file name."""
    try:
        with np.load(cache_file) as f:
            cache = dict(f)
    except Exception:  # missing or damaged: rebuild it from the videos
        cache = {}
    samples, used = {}, {}
    for gesture in GESTURE_SHAPES:
        for video in clips(gesture, dataset):
            stat = video.stat()
            key = f"{gesture}|{video.stem}|{stat.st_mtime_ns}|{stat.st_size}"
            if key not in cache:
                print(f"[dataset] reading {gesture}/{video.name}")
                cache[key] = np.array(get_points(video, gesture) or [], dtype=float)
            used[key] = cache[key]
            if len(used[key]):
                samples.setdefault(gesture, []).append([tuple(map(float, p)) for p in used[key]])
            else:
                print(f"[dataset] no clear {gesture} in {video.name}, skipped")
    if used:
        np.savez(cache_file, **used)
    else:
        cache_file.unlink(missing_ok=True)
    return samples


def load_templates(dataset=DATASET):
    samples = load_samples(dataset)
    return build_templates(samples), {g: len(runs) for g, runs in samples.items()}
