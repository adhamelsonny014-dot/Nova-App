"""Gesture logic, independent of the camera so it can be tested on its own.

- PoseTracker turns the 21 MediaPipe hand landmarks into a stable hand shape:
  palm, point, pinch or fist (the four gestures in the NOVA gesture guide).
- StrokeDetector records the path of an open palm while it moves and classifies the
  path with DollarPy ($P point-cloud recognizer): a horizontal line, a vertical line or a
  circle. $P ignores stroke direction, so the direction of a line comes from its start
  and end points.
- The DollarPy templates come from the dataset you record with `record_dataset.py`
  (04_data/gesture_dataset/<gesture>/sample_NN.mp4, read by video_dataset.py), as in Lab 5. A shape with no recorded samples falls
  back to a template drawn in code.

Run `python gestures.py` to execute the self-test.
"""
import math

from dollarpy import Point, Recognizer, Template

# Recorded gesture -> DollarPy shape. Left and right are the same point cloud for $P,
# so they share one shape and the direction is read from the start and end points.
GESTURE_SHAPES = {"swipe_right": "line_h", "swipe_left": "line_h",
                  "swipe_down": "line_v", "swipe_up": "line_v", "circle": "circle"}

# MediaPipe hand landmark indices
WRIST, THUMB_TIP, INDEX_MCP, INDEX_TIP, MIDDLE_MCP = 0, 4, 5, 8, 9
FINGERS = ((8, 6), (12, 10), (16, 14), (20, 18))  # (tip, pip) for index, middle, ring, pinky


def _dist(a, b):
    return math.hypot(a[0] - b[0], a[1] - b[1])


def to_stroke(p):
    """Like to_screen, but not cut off at the screen edges: cutting would flatten a circle or bend a swipe."""
    return (p[0] - 0.18) / 0.64, (p[1] - 0.12) / 0.56


def to_screen(p):
    """Map the comfortable middle of the camera image onto the whole screen (shorter reach)."""
    x, y = to_stroke(p)
    return min(max(x, 0.0), 1.0), min(max(y, 0.0), 1.0)


def straightness(world, finger):
    """How straight a finger (0 index .. 3 pinky) is in real space: 1 straight, about 0.5 or less curled.

    Unlike lengths in the picture, this does not change when the finger points at the camera.
    """
    mcp = 5 + 4 * finger
    bones = sum(math.dist(world[i], world[i + 1]) for i in range(mcp, mcp + 3))
    return math.dist(world[mcp], world[mcp + 3]) / (bones or 1e-6)


def raw_pose(lm, pinching=False, world=None):
    """Classify one frame of landmarks [(x, y), ...] into a hand shape.

    world: the same points in real space. With it, a finger pointing at the camera (which looks short,
    like a curled one) is not taken for a fist or a pinch.
    """
    size = _dist(lm[WRIST], lm[MIDDLE_MCP]) or 1e-6
    extended = [_dist(lm[WRIST], lm[tip]) > _dist(lm[WRIST], lm[pip]) * 1.12 for tip, pip in FINGERS]
    gap = _dist(lm[THUMB_TIP], lm[INDEX_TIP]) / size
    index_curled = _dist(lm[WRIST], lm[INDEX_TIP]) < _dist(lm[WRIST], lm[INDEX_MCP]) * 1.3
    pinch_ok = True
    if world:
        index, others = straightness(world, 0), sum(straightness(world, f) for f in (1, 2, 3)) / 3
        gap_3d = math.dist(world[THUMB_TIP], world[INDEX_TIP]) / (math.dist(world[WRIST], world[MIDDLE_MCP]) or 1e-6)
        pinch_ok = gap_3d < (0.6 if pinching else 0.45)
        # Not "extended": seen end-on, curled fingers can look long in the picture.
        if not pinch_ok and index > 0.85 and others < 0.8:
            return "point"
        index_curled = index_curled and index < 0.75 and index - others < 0.2  # a fist curls the index like the rest
    if not any(extended) and index_curled:
        return "fist"
    # Hysteresis: a pinch starts below 0.30 hand sizes and ends above 0.45, so it does not flicker.
    if pinch_ok and gap < (0.45 if pinching else 0.30):
        return "pinch"
    if extended[0] and not any(extended[1:]):
        return "point"
    if all(extended):
        return "palm"
    return "other"


class PoseTracker:
    """Debounces raw poses and turns pinch and fist into one-shot events."""

    STABLE_FRAMES = 3
    SLOW_FRAME = 0.09  # with a slow camera (dim room) two pictures are enough, or every action would feel late
    FIST_HOLD = 0.35  # seconds a fist must be held before it counts as "back"
    FIST_HOLD_AFTER_POINT = 0.7  # longer right after pointing, so a wobbling finger does not go back
    POINT_MEMORY = 1.0  # seconds since the last point that count as "right after"

    def __init__(self):
        self.pose = "none"
        self._candidate, self._count, self._before = "none", 0, None
        self._fist_since, self._fist_fired = None, False
        self._last_point, self._fist_hold = -10.0, self.FIST_HOLD

    def update(self, lm, t, world=None):
        """Returns (stable_pose, event) where event is 'pinch', 'fist' or None."""
        raw = raw_pose(lm, pinching=self.pose == "pinch", world=world) if lm else "none"
        if raw == self._candidate:
            self._count += 1
        else:
            self._candidate, self._count = raw, 1
        slow = self._before is not None and t - self._before > self.SLOW_FRAME
        self._before = t
        needed = 2 if slow else self.STABLE_FRAMES
        event = None
        if raw == "point":
            self._last_point = t
        if self._count >= needed and raw != self.pose:
            if raw == "pinch":
                event = "pinch"
            self.pose = raw
            if raw == "fist":
                after_point = t - self._last_point < self.POINT_MEMORY
                self._fist_hold = self.FIST_HOLD_AFTER_POINT if after_point else self.FIST_HOLD
            self._fist_since, self._fist_fired = (t if raw == "fist" else None), False
        if self.pose == "fist" and not self._fist_fired and t - self._fist_since >= self._fist_hold:
            self._fist_fired = True
            event = "fist"
        return self.pose, event


class SmoothCursor:
    """Smooth when the hand is slow, quick when it is fast (a One Euro filter), at any camera speed.

    The cursor follows the palm or the fingertip. Switching between them, or letting go of a pinch,
    glides over instead of jumping.
    """

    MIN_CUTOFF, SPEED_GAIN = 1.2, 4.0  # lower cutoff: steadier; higher gain: less lag in fast movements
    GLIDE = 0.2  # seconds

    def __init__(self):
        self.pos = None
        self._raw = self._t = self._anchor = None
        self._speed, self._offset = 0.0, (0.0, 0.0)

    def hold(self):
        """Stay here; the next move glides on from this place."""
        self._anchor = None

    def move(self, target, anchor, t):
        if self.pos is None:
            self.pos, self._raw, self._t, self._anchor = target, target, t, anchor
            return
        dt = max(t - self._t, 1e-3)
        if anchor != self._anchor:
            self._offset = (self.pos[0] - target[0], self.pos[1] - target[1])
            self._raw, self._speed, self._anchor = target, 0.0, anchor
        else:
            fade = math.exp(-dt / self.GLIDE)
            self._offset = (self._offset[0] * fade, self._offset[1] * fade)
        self._speed += self._alpha(1.5, dt) * (_dist(target, self._raw) / dt - self._speed)
        self._raw, self._t = target, t
        a = self._alpha(self.MIN_CUTOFF + self.SPEED_GAIN * self._speed, dt)
        self.pos = tuple(p + a * (g + o - p) for p, g, o in zip(self.pos, target, self._offset))

    @staticmethod
    def _alpha(cutoff, dt):
        return 1 / (1 + 1 / (2 * math.pi * cutoff * dt))


class PinchGuard:
    """Notices the thumb and index closing, before the pinch itself is recognized.

    Closing the hand pulls it down, which would move the cursor and could count as a swipe down. While
    update() returns True the cursor must stay where it was and swipes do not count. It looks for the gap
    getting smaller, not just small, because the gap also looks small when pointing at the camera.
    """

    CLOSING, OPEN, DROP = 0.65, 0.80, 0.20  # thumb-index gap in hand sizes
    WINDOW = 0.8   # seconds in which the gap has to shrink by DROP
    TIMEOUT = 0.8  # stop waiting if no pinch follows

    def __init__(self):
        self._gaps, self._since = [], None

    def update(self, lm, pose, t):
        if not lm:
            self._gaps, self._since = [], None
            return False
        gap = _dist(lm[THUMB_TIP], lm[INDEX_TIP]) / (_dist(lm[WRIST], lm[MIDDLE_MCP]) or 1e-6)
        self._gaps = [(g, at) for g, at in self._gaps if t - at <= self.WINDOW] + [(gap, t)]
        if self._since is not None:
            if pose == "pinch":
                self._since = t
            elif gap > self.OPEN or t - self._since > self.TIMEOUT:
                self._gaps, self._since = [(gap, t)], None
        elif pose == "pinch" or (gap < self.CLOSING and max(g for g, _ in self._gaps) - gap > self.DROP):
            self._since = t
        return self._since is not None


def _line(x0, y0, x1, y1, n=24, bend=0.0):
    pts = []
    for i in range(n):
        t = i / (n - 1)
        off = bend * math.sin(math.pi * t)  # a swipe made by turning the arm is a shallow arc
        dx, dy = x1 - x0, y1 - y0
        length = math.hypot(dx, dy)
        nx, ny = -dy / length, dx / length
        pts.append(Point(1 + x0 + dx * t + nx * off, 1 + y0 + dy * t + ny * off, 1))
    return pts


def _circle(n=32):
    return [Point(1.5 + 0.5 * math.cos(2 * math.pi * i / n), 1.5 + 0.5 * math.sin(2 * math.pi * i / n), 1)
            for i in range(n + 1)]


SYNTHETIC_TEMPLATES = [
    *(Template("line_h", _line(0, 0, 1, s, bend=b)) for s in (0, 0.12, -0.12) for b in (0, 0.1, -0.1)),
    *(Template("line_v", _line(0, 0, s, 1, bend=b)) for s in (0, 0.12, -0.12) for b in (0, 0.1, -0.1)),
    Template("circle", _circle()),
]


def to_points(points):
    """[(x, y), ...] in screen coordinates -> DollarPy Points (one stroke), as in Lab 5."""
    return [Point(1 + x, 1 + y, 1) for x, y in points]


def build_templates(samples):
    """DollarPy templates from recorded samples, plus code-drawn ones for shapes nobody recorded."""
    templates = [Template(GESTURE_SHAPES[g], to_points(pts)) for g, runs in samples.items() for pts in runs]
    recorded = {GESTURE_SHAPES[g] for g in samples}
    templates += [t for t in SYNTHETIC_TEMPLATES if t.name not in recorded]
    return templates


class StrokeDetector:
    """Segments open-palm movements into strokes and classifies them with DollarPy."""

    START_SPEED = 1.1   # screen widths per second to start a stroke
    STOP_SPEED = 0.35   # below this speed for STOP_TIME the stroke ends
    STOP_TIME = 0.08
    MIN_LENGTH = 0.22   # shorter paths are hand jitter, not gestures
    MAX_DURATION = 1.4
    MIN_SCORE = 0.80
    # $P scores two hand-drawn circles far lower than two lines, while a line against a circle scores about 0.
    MIN_SCORE_CIRCLE = 0.35
    COOLDOWN = 0.5

    def __init__(self, templates=None):
        self.templates = templates if templates is not None else SYNTHETIC_TEMPLATES
        self._path, self._prev, self._slow_since = None, None, None
        self._cooldown_until = 0.0

    def update(self, pos, pose, t):
        """pos: (x, y) of the palm in screen coordinates (0..1). Returns a gesture dict or None."""
        prev, self._prev = self._prev, (pos, t) if pos else None
        if pose != "palm" or pos is None:
            if pos and pose in ("pinch", "point", "fist"):  # the hand was changing shape, not swiping
                return self.cancel()
            return self._finish(t) if self._path else None
        if prev is None or t <= prev[1]:
            return None
        speed = _dist(pos, prev[0]) / (t - prev[1])
        if self._path is None:
            if speed > self.START_SPEED and t >= self._cooldown_until:
                self._path = [(prev[0], prev[1]), (pos, t)]
            return None
        self._path.append((pos, t))
        if speed < self.STOP_SPEED:
            self._slow_since = self._slow_since or t
            if t - self._slow_since >= self.STOP_TIME:
                return self._finish(t)
        else:
            self._slow_since = None
        if t - self._path[0][1] > self.MAX_DURATION:
            return self._finish(t)
        return None

    def cancel(self):
        """Forget the movement in progress."""
        self._path, self._slow_since = None, None

    def _finish(self, t):
        path, self._path, self._slow_since = self._path, None, None
        self._cooldown_until = t + self.COOLDOWN
        return self.on_stroke([p for p, _ in path])

    def on_stroke(self, points):
        """Called with each finished stroke. The recorder overrides this to save the points."""
        return self.classify(points)

    def classify(self, points):
        length = sum(_dist(a, b) for a, b in zip(points, points[1:]))
        if len(points) < 4 or length < self.MIN_LENGTH:
            return None
        # dollarpy adds points to the templates it is given, so without copies it gets slower every time.
        templates = [Template(t.name, list(t)) for t in self.templates]
        shape, score = Recognizer(templates).recognize(to_points(points))
        if shape is None or score < (self.MIN_SCORE_CIRCLE if shape == "circle" else self.MIN_SCORE):
            # Only a large deliberate movement is reported as "not recognized"; small ones are ignored.
            return {"name": "unrecognized", "score": round(score, 2)} if length > 0.4 else None
        dx, dy = points[-1][0] - points[0][0], points[-1][1] - points[0][1]
        if shape == "line_h":
            name = "swipe_right" if dx > 0 else "swipe_left"
        elif shape == "line_v":
            name = "swipe_down" if dy > 0 else "swipe_up"
        else:
            name = "circle"
        return {"name": name, "shape": shape, "score": round(score, 2)}


def _self_test():
    import random
    random.seed(4)
    det = StrokeDetector(SYNTHETIC_TEMPLATES)  # fixed templates, so the test does not depend on the dataset

    def noisy(pts, amount=0.012):
        return [(x + random.uniform(-amount, amount), y + random.uniform(-amount, amount)) for x, y in pts]

    def line(x0, y0, x1, y1, n=14):
        return [(x0 + (x1 - x0) * i / (n - 1), y0 + (y1 - y0) * i / (n - 1)) for i in range(n)]

    cases = {
        "swipe_right": line(0.2, 0.5, 0.7, 0.53),
        "swipe_left": line(0.75, 0.4, 0.25, 0.45),
        "swipe_down": line(0.5, 0.2, 0.47, 0.7),
        "swipe_up": line(0.4, 0.8, 0.43, 0.35),
        "circle": [(0.5 + 0.2 * math.cos(a / 10), 0.5 + 0.2 * math.sin(a / 10)) for a in range(64)],
    }
    for expected, pts in cases.items():
        got = det.classify(noisy(pts))
        assert got and got["name"] == expected, (expected, got)
    assert det.classify(line(0.5, 0.5, 0.55, 0.5)) is None, "jitter must be ignored"

    # Stroke segmentation from timed samples: a fast right swipe of an open palm.
    det, out = StrokeDetector(SYNTHETIC_TEMPLATES), None
    samples = [(0.2, 0.5)] * 3 + line(0.2, 0.5, 0.75, 0.5, 12) + [(0.75, 0.5)] * 6
    for i, p in enumerate(samples):
        out = det.update(p, "palm", i / 30) or out
    assert out and out["name"] == "swipe_right", out

    # Poses from simple synthetic hands (y grows downwards, wrist at the bottom).
    def hand(tips_out, thumb=(0.38, 0.62)):
        lm = [(0.5, 0.9)] * 21
        lm[WRIST], lm[MIDDLE_MCP], lm[THUMB_TIP] = (0.5, 0.9), (0.5, 0.65), thumb
        for k, ((tip, pip), x) in enumerate(zip(FINGERS, (0.44, 0.5, 0.56, 0.62))):
            lm[tip - 3] = (x, 0.66)       # mcp
            lm[pip] = (x, 0.55)
            lm[tip] = (x, 0.38) if tips_out[k] else (x, 0.7)
        return lm

    assert raw_pose(hand([1, 1, 1, 1])) == "palm"
    assert raw_pose(hand([1, 0, 0, 0])) == "point"
    assert raw_pose(hand([0, 0, 0, 0])) == "fist"
    assert raw_pose(hand([1, 1, 1, 1], thumb=(0.445, 0.40))) == "pinch"

    # The same fist-like picture, told apart by the real-space finger shapes.
    def hand_3d(tips_out):
        w = [(0.0, 0.0, 0.0)] * 21
        w[THUMB_TIP] = (-0.03, -0.07, -0.02)
        for k in range(4):
            x, m = 0.02 * k - 0.03, 5 + 4 * k
            joints = ((0, 0), (0, -0.04), (0, -0.065), (0, -0.085)) if tips_out[k] else \
                     ((0, 0), (0, -0.04), (0.02, -0.035), (0.02, -0.015))
            for j, (dy, dz) in enumerate(joints):
                w[m + j] = (x, -0.09 + dy, dz)
        return w

    flat = hand([0, 0, 0, 0])
    assert raw_pose(flat, world=hand_3d([0, 0, 0, 0])) == "fist"
    assert raw_pose(flat, world=hand_3d([1, 0, 0, 0])) == "point"
    assert raw_pose(hand([0, 0, 0, 0], thumb=(0.44, 0.69)), world=hand_3d([1, 0, 0, 0])) == "point", "not a pinch"
    # A real fist after pointing still goes back, only a little later; a short flicker does not.
    for frames, expected in ((8, 0), (30, 1)):
        tracker, events = PoseTracker(), []
        for i in range(10 + frames):
            shape = [1, 0, 0, 0] if i < 10 else [0, 0, 0, 0]
            events.append(tracker.update(flat, i / 30, hand_3d(shape))[1])
        assert events.count("fist") == expected, (frames, events)

    tracker, events = PoseTracker(), []
    for i in range(6):
        events.append(tracker.update(hand([1, 1, 1, 1], thumb=(0.445, 0.40)), i / 30)[1])
    assert events.count("pinch") == 1, events

    # Closing an open palm while it sinks: the guard starts before the pinch, and it is not a swipe down.
    guard, poses, strokes, first, pinch_at = PinchGuard(), PoseTracker(), StrokeDetector(SYNTHETIC_TEMPLATES), None, None
    for i in range(14):
        k = min(max(i - 4, 0) / 5, 1)
        t, lm = i / 10, [(x, y + 0.3 * k) for x, y in hand([1, 1, 1, 1], thumb=(0.2 + 0.235 * k, 0.6 - 0.2 * k))]
        pose, event = poses.update(lm, t)
        closing = guard.update(lm, pose, t)
        if closing and first is None:
            first = i
        if event == "pinch":
            pinch_at = i
        got = strokes.cancel() if closing else strokes.update(to_stroke(lm[MIDDLE_MCP]), pose, t)
        assert got is None, got
    assert first is not None and pinch_at is not None and first < pinch_at, (first, pinch_at)
    print("gestures self-test passed")


if __name__ == "__main__":
    _self_test()
