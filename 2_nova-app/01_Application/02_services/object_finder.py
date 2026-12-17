"""Finds store products in the camera picture with YOLO (Lab 8), for the "Show me a product" screen.

It runs only while that screen is open (hub commands scan_start / scan_stop), in its own thread so
hand tracking keeps its speed. It sends `scan` messages with the boxes it found, the product category
and a small live picture. The picture goes only to the page on this computer and is never saved.

Products you taught it (see product_learner.py) come first; YOLO's own classes cover the others.

$1 for objects: ObjectMoves follows the centre of the held product's box and classifies its path with the same
DollarPy recognizer as the palm (gestures.StrokeDetector): drawing a circle with the product opens its page, and
lines left / right / up / down are recognized too. They are sent as `object_gesture` messages.
The model is YOLOv8s trained on Open Images V7, converted to ONNX, so only OpenCV is needed to run it.
"""
import base64
import threading
import time
from collections import deque

import cv2
import numpy as np

import product_learner as learner
from gestures import StrokeDetector

# Open Images class number -> (name shown, store category)
CLASS_IDS = {339: ("Phone", "phone"), 526: ("Phone", "phone"), 304: ("Laptop", "laptop"), 129: ("Mouse", "mouse"),
             577: ("Watch", "watch"), 527: ("TV", "tv"), 128: ("TV", "tv"),  # 128 is "Computer monitor"
             244: ("Headphones", "headphones"), 405: ("Charger head", "charger")}  # 405 is "Power plugs and sockets"
# YOLO itself does not know charger cables: teach them with TEACH_PRODUCTS.bat.
LABELS = {"phone": "Phone", "laptop": "Laptop", "mouse": "Mouse", "watch": "Watch", "tv": "TV",
          "headphones": "Headphones", "charger": "Charger head", "cable": "Charger cable"}
MIN_SCORE = 0.20  # low, because AGREE filters out one-off mistakes
CLEAR = 0.45      # YOLO must be this sure of a product nobody taught
AGREE, WINDOW = 3, 5  # a category counts once it is seen in 3 of the last 5 pictures
MAX_FPS = 10
IMAGE_WIDTH = 480


def decode(out):
    """YOLO's raw output -> products, best first: [{label, cat, score, box in the guide square 0..1}]."""
    out, ids = out[0].T, list(CLASS_IDS)  # one row per candidate: centre x, centre y, width, height, class scores
    scores = out[:, [4 + i for i in ids]]
    best, score = scores.argmax(1), scores.max(1)
    keep = score >= MIN_SCORE
    if not keep.any():
        return []
    out, best, score = out[keep], best[keep], score[keep]
    boxes = [[float(x - w / 2), float(y - h / 2), float(w), float(h)] for x, y, w, h in out[:, :4]]
    found = []
    for i in np.array(cv2.dnn.NMSBoxes(boxes, score.tolist(), MIN_SCORE, 0.45)).flatten():
        x, y, w, h = boxes[i]
        label, cat = CLASS_IDS[ids[best[i]]]
        found.append({"label": label, "cat": cat, "score": round(float(score[i]), 2),
                      "box": [x / 640, y / 640, (x + w) / 640, (y + h) / 640]})
    return sorted(found, key=lambda f: -f["score"])[:4]


def find(net, tracker, taught, frame):
    """Products in the guide square of one BGR picture, best first, with boxes in the whole picture (0..1).

    tracker: follows the taught products (product_learner.Tracker), or None. taught: their names.
    """
    out, cells = learner.look(net, frame)
    found = decode(out)
    if tracker:
        name, sure, box = tracker.update(cells)
        others = [f for f in found if f["cat"] not in taught]
        if others and others[0]["score"] >= CLEAR and not name:
            found = others
        else:
            found = [{"label": LABELS[name], "cat": name, "score": round(sure, 2), "box": box}] if name else []
    x, y, s = learner.guide(frame)
    h, w = frame.shape[:2]
    for f in found:
        a, b, c, d = (min(max(float(v), 0), 1) for v in f["box"])
        f["box"] = [round(v, 4) for v in ((x + a * s) / w, (y + b * s) / h, (x + c * s) / w, (y + d * s) / h)]
    return found


class ObjectMoves:
    """$1 (DollarPy) for objects: the path of the held product's box centre, classified like the palm's."""

    LOST = 0.3  # YOLO misses a fast-moving product now and then; only a longer gap ends the movement

    def __init__(self):
        self.strokes = StrokeDetector()
        # Pictures come 10 times a second, not 30, and a held product moves slower than an empty hand.
        self.strokes.START_SPEED, self.strokes.STOP_SPEED, self.strokes.STOP_TIME = 0.6, 0.2, 0.25
        self.lost = None

    def update(self, box, t):
        """box: [x0, y0, x1, y1] of the product (0..1, mirrored like the screen) or None. Returns a gesture or None."""
        if box:
            self.lost = None
            move = self.strokes.update(((box[0] + box[2]) / 2, (box[1] + box[3]) / 2), "palm", t)
        else:
            self.lost = self.lost or t
            move = self.strokes.update(None, "palm", t) if t - self.lost > self.LOST else None
        return move if move and move["name"] != "unrecognized" else None


class ObjectFinder:
    def __init__(self, send):
        self.send = send
        self.active = threading.Event()
        self._frame, self._lock = None, threading.Lock()
        self._net = None
        threading.Thread(target=self._run, name="object-finder", daemon=True).start()

    def start(self):
        self.active.set()

    def stop(self):
        self.active.clear()

    def offer(self, frame):
        """Called with every camera picture; only the newest one is kept."""
        if self.active.is_set():
            with self._lock:
                self._frame = frame

    def _run(self):
        while True:
            self.active.wait()
            try:
                if self._net is None:
                    self._net = learner.load_net()
                    self._model = learner.train(self._net)
                    taught = set(self._model.names) if self._model else set()
                    self._taught = taught
                    print(f"[finder] taught products: {', '.join(sorted(taught)) or 'none yet (TEACH_PRODUCTS.bat)'}")
                self._scan()
            except Exception as exc:
                print(f"[finder] {exc}")
                self.send({"type": "scan", "error": str(exc)[:200]})
                self.active.clear()

    def _scan(self):
        recent, moves, held = deque(maxlen=WINDOW), ObjectMoves(), None
        tracker = learner.Tracker(self._model) if self._model else None
        while self.active.is_set():
            with self._lock:
                frame, self._frame = self._frame, None
            if frame is None:
                time.sleep(0.01)
                continue
            began = time.monotonic()
            boxes = find(self._net, tracker, self._taught, frame)
            recent.append(boxes[0]["cat"] if boxes else None)
            seen = [c for c in recent if c]
            cat = max(set(seen), key=seen.count) if seen else None
            if cat and seen.count(cat) < AGREE:
                cat = None
            if boxes and boxes[0]["cat"] in self._taught:
                cat = boxes[0]["cat"]  # the tracker is steady by itself
            held = cat or held
            move = moves.update(boxes[0]["box"] if boxes else None, time.monotonic())
            if move and held:
                print(f"[finder] {held}: {move['name']} ({move['score']})")
                self.send({"type": "object_gesture", "name": move["name"], "cat": held, "score": move["score"]})
            h, w = frame.shape[:2]
            small = cv2.resize(frame, (IMAGE_WIDTH, round(h * IMAGE_WIDTH / w)))
            ok, jpg = cv2.imencode(".jpg", small, [cv2.IMWRITE_JPEG_QUALITY, 60])
            if not self.active.is_set():
                break
            # The hub reads at most 64 KB per message; this picture is about 20 KB.
            image = base64.b64encode(jpg).decode() if ok and len(jpg) < 40000 else None
            self.send({"type": "scan", "boxes": boxes, "cat": cat, "image": image})
            time.sleep(max(0, 1 / MAX_FPS - (time.monotonic() - began)))
        with self._lock:
            self._frame = None


def _self_test():
    """A product carried round in a circle, then left to right, as YOLO boxes 10 times a second."""
    import math
    moves, got, t = ObjectMoves(), [], 0.0
    def carry(points):
        nonlocal t
        for x, y in points:
            t += 0.1
            got.append(moves.update([x - 0.1, y - 0.1, x + 0.1, y + 0.1], t))
        for _ in range(4):  # held still, then put down
            t += 0.1
            got.append(moves.update([x - 0.1, y - 0.1, x + 0.1, y + 0.1], t))
        for _ in range(5):
            t += 0.1
            got.append(moves.update(None, t))
        t += 1  # the cooldown
    carry([(0.5 + 0.18 * math.cos(a * math.pi / 7), 0.5 + 0.18 * math.sin(a * math.pi / 7)) for a in range(16)])
    carry([(0.2 + 0.06 * i, 0.5) for i in range(11)])
    carry([(0.5, 0.5)] * 10)  # held still: no movement
    names = [g["name"] for g in got if g]
    assert names == ["circle", "swipe_right"], names
    print("object self-test passed")


if __name__ == "__main__":
    _self_test()
