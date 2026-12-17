"""Gaze tracking (Lab 7): where on the screen the user is looking, from the face points of MediaPipe Face Landmarker.

No extra library or model: FaceWatcher already finds 478 face points, including both irises (468 and 473).
features() turns one face into 6 numbers: where each iris sits between the eye corners and lids, the eye-look
blendshapes, and where the head is. A short calibration (the user looks at 9 dots) fits a ridge regression from
those numbers to the screen; after that every face gives a gaze point (x, y from 0 to 1 of the browser window).

A webcam is not an eye tracker: expect the point to be right to about a tenth of the screen, which is enough to
tell which product card someone is looking at. Gaze only adapts what is shown; it never selects anything.

Self-test: python gaze.py
"""
import numpy as np

# MediaPipe face mesh points: (outer corner, inner corner, upper lid, lower lid, iris centre) for each eye
EYES = ((33, 133, 159, 145, 468), (263, 362, 386, 374, 473))
NOSE = 1
BLINK = 0.6       # eyeBlink above this: the iris is hidden (open eyes score about 0.3, more when looking down)
MIN_DOTS = 6      # calibration dots that must have samples
MIN_SAMPLES = 3   # samples per dot
RIDGE = 0.05      # keeps the fit steady when two features move together (head and eyes)
SMOOTH = 0.35     # weight of the newest point; lower is steadier but slower


def features(points, blend):
    """points: 478 face points [x, y] (0..1). blend: blendshape scores. -> 6 numbers, or None during a blink."""
    both = lambda name: (blend.get(name + "Left", 0) + blend.get(name + "Right", 0)) / 2
    if both("eyeBlink") > BLINK:
        return None
    p = np.asarray(points, dtype=float)
    across, down = [], []
    for outer, inner, top, bottom, iris in EYES:
        across.append((p[iris, 0] - p[outer, 0]) / (p[inner, 0] - p[outer, 0] or 1e-6))
        down.append((p[iris, 1] - p[top, 1]) / (p[bottom, 1] - p[top, 1] or 1e-6))
    # Looking to one side turns one eye out and the other in.
    side = (blend.get("eyeLookOutLeft", 0) - blend.get("eyeLookInLeft", 0)
            + blend.get("eyeLookInRight", 0) - blend.get("eyeLookOutRight", 0)) / 2
    up = both("eyeLookUp") - both("eyeLookDown")
    return np.array([np.mean(across), np.mean(down), side, up, p[NOSE, 0], p[NOSE, 1]])


class Gaze:
    """Calibration samples, the fitted regression and the smoothed gaze point."""

    def __init__(self):
        self.samples = []      # (features, (x, y)) while calibrating
        self.target = None     # the dot being looked at now, or None
        self.model = None      # (mean, scale, weights)
        self.point = None

    def start(self):
        self.samples, self.target, self.model, self.point = [], None, None, None

    def add(self, feats):
        if self.target is not None and feats is not None:
            self.samples.append((feats, self.target))

    def fit(self):
        """Fit the regression to the calibration. Returns the average error (share of the screen) or None."""
        samples, dots = list(self.samples), {}
        for _, target in samples:
            dots[target] = dots.get(target, 0) + 1
        if sum(n >= MIN_SAMPLES for n in dots.values()) < MIN_DOTS:
            return None
        x = np.array([f for f, _ in samples])
        y = np.array([t for _, t in samples])
        mean, scale = x.mean(0), x.std(0) + 1e-6
        a = np.hstack([np.ones((len(x), 1)), (x - mean) / scale])
        penalty = RIDGE * len(x) * np.eye(a.shape[1])
        penalty[0, 0] = 0  # the middle of the screen is not penalised
        weights = np.linalg.solve(a.T @ a + penalty, a.T @ y)
        self.model, self.point = (mean, scale, weights), None
        return float(np.sqrt(((a @ weights - y) ** 2).sum(1).mean()))

    def predict(self, feats):
        """The smoothed gaze point (x, y) for one face, or None before calibration."""
        if self.model is None or feats is None:
            return None
        mean, scale, weights = self.model
        raw = np.clip(np.concatenate([[1], (feats - mean) / scale]) @ weights, 0, 1)
        self.point = raw if self.point is None else SMOOTH * raw + (1 - SMOOTH) * self.point
        return round(float(self.point[0]), 4), round(float(self.point[1]), 4)


def _self_test():
    rng = np.random.default_rng(1)
    # A made-up face whose eyes and head move with the gaze, plus noise.
    mix = rng.normal(size=(2, 6))
    face = lambda x, y: np.array([x, y]) @ mix + rng.normal(scale=0.03, size=6)
    gaze = Gaze()
    gaze.start()
    dots = [(x, y) for y in (0.1, 0.5, 0.9) for x in (0.1, 0.5, 0.9)]
    for dot in dots[:4]:
        gaze.target = dot
        for _ in range(10):
            gaze.add(face(*dot))
    assert gaze.fit() is None  # 4 dots are too few
    for dot in dots[4:]:
        gaze.target = dot
        for _ in range(10):
            gaze.add(face(*dot))
    gaze.target = None
    assert gaze.fit() < 0.08
    for x, y in ((0.3, 0.7), (0.8, 0.2)):
        gaze.point = None
        for _ in range(10):
            got = gaze.predict(face(x, y))
        assert abs(got[0] - x) < 0.1 and abs(got[1] - y) < 0.1, got
    # The real feature function on a face looking straight ahead, and during a blink.
    points = np.full((478, 2), 0.5)
    for outer, inner, top, bottom, iris in EYES:
        points[[outer, inner, top, bottom, iris]] = [[0.40, 0.5], [0.46, 0.5], [0.43, 0.48], [0.43, 0.52], [0.43, 0.5]]
    f = features(points.tolist(), {})
    assert np.allclose(f[:2], [0.5, 0.5]) and features(points.tolist(), {"eyeBlinkLeft": 0.9, "eyeBlinkRight": 0.9}) is None
    print("gaze self-test passed")


if __name__ == "__main__":
    _self_test()
