"""Learns to recognize your own products from short videos of them (recorded by 03_tools/teach_products.py).

YOLO describes each small patch of the picture as a list of numbers. The patches of a new picture are compared
with the patches seen in the videos: a product wins when many patches look like its videos and NOT like the
"nothing" videos. So your face, hands and room, which are in every video, cancel out.

Clips: 04_data/product_dataset/<product>/sample_NN.mp4, where "nothing" is the empty room and empty hands.
The patches read from the videos are kept in 04_data/product_patches_cache.npz. That file is only a speed-up.
"""
import cv2
import numpy as np

from paths import DATA, YOLO_MODEL

DATASET = DATA / "product_dataset"
CACHE = DATA / "product_patches_cache.npz"
PRODUCTS = ["phone", "laptop", "mouse", "watch", "tv", "headphones", "charger", "cable"]
NOTHING = "nothing"
GUIDE = 0.9  # the product goes in a square this much of the picture's height, in the middle
LAYERS = ["output0", "/model.6/cv2/act/Mul_output_0", "/model.9/cv2/act/Mul_output_0"]  # outputs of the ONNX file
CELLS = 20                 # the picture is 20 x 20 patches ...
TOP, LEFT = 1, 2           # ... without this many at the edges
EVERY = 4                  # use every 4th picture of a clip, also mirrored
PATCHES, PATCHES_NOTHING = 3500, 8000  # patches kept from each clip
UNUSUAL = 0.6              # of a product's patches, keep this share: the ones least like "nothing"
BEST = 12                  # a product is judged by its 12 best patches
ENOUGH = 0.075             # below this it is "nothing"


def load_net():
    if not YOLO_MODEL.exists():
        raise FileNotFoundError(f"The model file {YOLO_MODEL.name} is missing from 04_data/models.")
    return cv2.dnn.readNetFromONNX(str(YOLO_MODEL))


def guide(frame):
    """The guide square in a picture: (left, top, size) in pixels."""
    h, w = frame.shape[:2]
    size = round(h * GUIDE)
    return (w - size) // 2, (h - size) // 2, size


def look(net, frame):
    """The guide square -> (YOLO's raw output, one description per patch)."""
    x, y, s = guide(frame)
    net.setInput(cv2.dnn.blobFromImage(cv2.resize(frame[y:y + s, x:x + s], (640, 640)), 1 / 255, swapRB=True))
    out, a, b = net.forward(LAYERS)
    a = a[0].reshape(256, CELLS, 2, CELLS, 2).mean((2, 4))  # 40 x 40 -> 20 x 20
    parts = [m / (np.linalg.norm(m, axis=0) + 1e-6) for m in (a, b[0])]
    cells = np.concatenate(parts).transpose(1, 2, 0)[TOP:CELLS - TOP, LEFT:CELLS - LEFT]
    return out, cells.reshape(-1, cells.shape[2]).astype(np.float32)


def clips(name):
    return sorted((DATASET / name).glob("sample_*.mp4"))


def pictures(video, every=EVERY):
    cap, i = cv2.VideoCapture(str(video)), 0
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        if i % every == 0:
            yield frame
        i += 1
    cap.release()


def clip_patches(net, video, keep):
    cells = [look(net, f)[1] for p in pictures(video) for f in (p, cv2.flip(p, 1))]
    if not cells:
        return np.zeros((0, 0), np.float16)
    cells = np.concatenate(cells)
    pick = np.random.default_rng(0).choice(len(cells), min(keep, len(cells)), replace=False)
    return cells[pick].astype(np.float16)


def load(net):
    """{product: [patches of clip 1, patches of clip 2, ...]} for everything taught so far."""
    try:
        with np.load(CACHE) as f:
            cache = dict(f)
    except Exception:  # missing or damaged: rebuild it from the videos
        cache = {}
    before, data, used = set(cache), {}, {}
    for name in [NOTHING, *PRODUCTS]:
        for video in clips(name):
            stat = video.stat()
            key = f"{name}|{video.stem}|{stat.st_mtime_ns}|{stat.st_size}"
            if key not in cache:
                print(f"[products] learning {name}/{video.name}")
                cache[key] = clip_patches(net, video, PATCHES_NOTHING if name == NOTHING else PATCHES)
            if len(cache[key]):
                used[key] = cache[key]
                data.setdefault(name, []).append(cache[key])
    if used and set(used) != before:
        np.savez(CACHE, **used)
    return data


class Classifier:
    def __init__(self, data):
        """data: {product: [patches, ...]}"""
        self.names = [n for n in data if n != NOTHING]
        nothing = np.concatenate(data[NOTHING]).astype(np.float32).T
        self._banks = [nothing]
        for name in self.names:
            cells = np.concatenate(data[name]).astype(np.float32)
            order = np.argsort((cells @ nothing).max(1))
            self._banks.append(cells[order[:round(len(cells) * UNUSUAL)]].T)

    def scores(self, cells):
        """How well each product matches one picture, and where: (one number per product, one per product and patch)."""
        like = np.array([(cells @ bank).max(1) for bank in self._banks])
        gain = np.clip(like[1:] - like[0], 0, None)  # looks like the product and not like "nothing"
        return np.sort(gain, 1)[:, -BEST:].mean(1), gain

    def predict(self, cells):
        """The product in one picture, or "nothing"."""
        top, _ = self.scores(cells)
        return self.names[int(top.argmax())] if top.max() >= ENOUGH else NOTHING


class Tracker:
    """Follows the product from picture to picture, so one blurred or hidden view does not lose it."""

    BLEND = 0.25        # how much a new picture counts against the ones before
    FOUND, GONE = 0.08, 0.05  # it appears above the first and disappears below the second
    LEAD = 0.02         # it must beat the next best product by this much
    PATIENCE = 4        # pictures below GONE before it is dropped

    def __init__(self, model):
        self._model, self._average, self._now, self._weak = model, None, None, 0

    def update(self, cells):
        """(product or None, how sure 0..1, box in the guide square 0..1) after one more picture."""
        top, gain = self._model.scores(cells)
        first = self._average is None
        self._average = top if first else self._average + self.BLEND * (top - self._average)
        e = self._average
        order = np.argsort(e)
        best, lead = int(order[-1]), e[order[-1]] - (e[order[-2]] if len(e) > 1 else 0)
        if self._now is None:
            if e[best] >= self.FOUND and lead >= self.LEAD and not first:
                self._now, self._weak = best, 0
        else:
            if best != self._now and e[best] >= self.FOUND and e[best] - e[self._now] >= self.LEAD * 1.5:
                self._now, self._weak = best, 0
            self._weak = self._weak + 1 if e[self._now] < self.GONE else 0
            if self._weak > self.PATIENCE:
                self._now = None
        if self._now is None:
            return None, 0.0, None
        p = np.exp((e - e.max()) / 0.025)
        grid = gain[self._now].reshape(CELLS - 2 * TOP, CELLS - 2 * LEFT)
        rows, cols = np.where(grid >= max(grid.max() * 0.7, 0.03))
        box = (0.15, 0.15, 0.85, 0.85) if not len(rows) else \
            ((cols.min() + LEFT) / CELLS, (rows.min() + TOP) / CELLS, (cols.max() + 1 + LEFT) / CELLS, (rows.max() + 1 + TOP) / CELLS)
        return self._model.names[self._now], float(p[self._now] / p.sum()), box


def train(net):
    """A classifier for what has been taught, or None. It needs "nothing" and at least one product."""
    data = load(net)
    return Classifier(data) if NOTHING in data and len(data) > 1 else None


def evaluate(net):
    """Learn from all clips but one and test on that one, for every clip. Returns (right, total) clips."""
    data, right, total = load(net), 0, 0
    for name, runs in data.items():
        for i, video in enumerate(clips(name)[:len(runs)]):
            rest = {n: [r for j, r in enumerate(rs) if (n, j) != (name, i)] for n, rs in data.items()}
            if not all(rest.values()) or len(rest) < 2:
                continue  # its only clip: nothing to learn it from
            model, got = Classifier(rest), []
            for picture in pictures(video, 5):
                got.append(model.predict(look(net, picture)[1]))
            best = max(set(got), key=got.count)
            right, total = right + (best == name), total + 1
            print(f"  {'OK ' if best == name else 'BAD'} {name:11s} clip {i + 1}: {got.count(name)}/{len(got)} pictures right"
                  + ("" if best == name else f", taken for {best}"), flush=True)
    if total:
        print(f"Products recognized: {right}/{total} clips = {100 * right / total:.0f}%")
    return right, total
