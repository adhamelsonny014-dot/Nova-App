"""AR virtual try-on: where the 3D watch and phone go on the user's hand, and how they are turned.

The gesture service already finds the hand's 21 points twice: on the picture (x, y from 0 to 1) and in real space
(world points, metres, from MediaPipe Hand Landmarker). From the real-space points the hand gets three axes:

  along    wrist -> middle knuckle (the way the fingers point; the forearm continues the other way)
  across   index knuckle -> little-finger knuckle
  out      square to both: out of the back of the hand or the palm

The watch sits on the wrist with its strap round the forearm (model x = along) and the phone lies in the palm with its
long side along the fingers (model y = along). Each model's face is turned to whichever side of the hand faces the
camera, so it is always visible. The page draws the model with the store's own WebGL renderer (nova3d.js) over the
live camera picture; nothing is saved.

Self-test: python tryon.py
"""
import numpy as np

WRIST, INDEX_MCP, MIDDLE_MCP, PINKY_MCP = 0, 5, 9, 17
PALM = (0, 5, 9, 13, 17)
SIZE = {"watch": 1.5, "phone": 2.7}  # the model's square, in hand lengths (wrist to middle knuckle on the picture)
WATCH_BACK = 0.2                     # the watch sits this many hand lengths from the wrist point, up the forearm
SMOOTH = 0.5                         # weight of the newest picture: lower is steadier but lags


def _unit(v):
    n = np.linalg.norm(v)
    return v / n if n > 1e-9 else v


def hand_axes(world):
    """(along, across) unit vectors in the page's 3D space: x right, y up, z toward the viewer."""
    w = np.asarray(world, dtype=float) * [1, -1, -1]  # MediaPipe: y points down, z away from the camera
    along = _unit(w[MIDDLE_MCP] - w[WRIST])
    across = w[PINKY_MCP] - w[INDEX_MCP]
    return along, _unit(across - along * (across @ along))


def rotation(x, y, flip):
    """The rotation (9 numbers, row by row) that turns the model's x and y axes into x and y, with the model's front
    (+z) toward the viewer: if it would face away, the axis named `flip` is reversed."""
    z = np.cross(x, y)
    if z[2] < 0:
        x, y = (-x, y) if flip == "x" else (x, -y)
        z = -z
    return np.column_stack([x, y, z]).flatten()


def poses(points, world, width, height):
    """Where the watch and the phone go: {key: {"x", "y", "size", "R"}}, x/y the centre on the picture (0..1), size
    the side of the model's square as a share of the picture's width."""
    p = np.asarray(points, dtype=float) * [width, height]  # pixels, so lengths are true on a wide picture
    length = np.linalg.norm(p[MIDDLE_MCP] - p[WRIST])
    along, across = hand_axes(world)
    wrist = p[WRIST] + (p[WRIST] - p[MIDDLE_MCP]) * WATCH_BACK
    palm = p[list(PALM)].mean(0)
    at = {"watch": (wrist, rotation(along, across, "y")), "phone": (palm, rotation(across, along, "x"))}
    return {key: {"x": c[0] / width, "y": c[1] / height, "size": SIZE[key] * length / width, "R": r}
            for key, (c, r) in at.items()}


class Smoother:
    """Steadies the poses from one picture to the next; a rotation stays a clean rotation."""

    def __init__(self):
        self.last = None

    def update(self, new):
        new = new and {key: dict(v) for key, v in new.items()}  # the caller's poses stay as they were
        if new is None or self.last is None:
            self.last = new
        else:
            for key, now in new.items():
                old = self.last[key]
                for k in ("x", "y", "size"):
                    now[k] = SMOOTH * now[k] + (1 - SMOOTH) * old[k]
                m = (SMOOTH * now["R"] + (1 - SMOOTH) * old["R"]).reshape(3, 3)
                u, _, vt = np.linalg.svd(m)  # the nearest rotation to the blend
                now["R"] = (u @ vt).flatten()
            self.last = new
        if new is None:
            return None
        return {key: {"x": round(v["x"], 4), "y": round(v["y"], 4), "size": round(v["size"], 4),
                      "R": [round(float(a), 4) for a in v["R"]]} for key, v in new.items()}


def _self_test():
    # A flat right hand, fingers up, palm to the camera (MediaPipe axes: y down, z away from the camera).
    world = np.zeros((21, 3))
    world[[WRIST, INDEX_MCP, MIDDLE_MCP, 13, PINKY_MCP]] = [[0, 0.08, 0], [-0.025, 0, 0], [0, 0, 0], [0.02, 0.002, 0], [0.04, 0.006, 0]]
    points = 0.5 + world[:, :2] * [2.5, 2.5 * 4 / 3]
    got = poses(points, world, 640, 480)
    phone, watch = (np.array(got[k]["R"]).reshape(3, 3) for k in ("phone", "watch"))
    for r in (phone, watch):
        assert np.allclose(r @ r.T, np.eye(3), atol=1e-6) and np.isclose(np.linalg.det(r), 1)  # a real rotation
        assert r[2, 2] > 0.99  # the front faces the viewer
    assert np.allclose(phone[:, 1], [0, 1, 0], atol=0.1)  # the phone stands up along the fingers
    assert np.allclose(watch[:, 0], [0, 1, 0], atol=0.1)  # the strap goes round the upright forearm
    assert got["watch"]["y"] > points[WRIST][1] > got["phone"]["y"]  # the watch below the wrist, the phone in the palm
    # The same hand turned to point right: the phone lies on its side.
    turn = np.array([[0, -1, 0], [1, 0, 0], [0, 0, 1]])
    assert np.allclose(np.array(poses(points, world @ turn.T, 640, 480)["phone"]["R"]).reshape(3, 3)[:, 1], [1, 0, 0], atol=0.1)
    # The back of the hand to the camera: the faces still turn to the viewer.
    back = poses(points, world * [-1, 1, 1], 640, 480)
    assert all(np.array(back[k]["R"]).reshape(3, 3)[2, 2] > 0.99 for k in back)
    s = Smoother()
    first = s.update(poses(points, world, 640, 480))
    moved = poses(points + [0.1, 0], world, 640, 480)
    second = s.update(moved)
    assert first["phone"]["x"] < second["phone"]["x"] < moved["phone"]["x"]  # halfway there
    assert s.update(None) is None and s.update(poses(points, world, 640, 480))["phone"]["x"] == first["phone"]["x"]
    print("try-on self-test passed")


if __name__ == "__main__":
    _self_test()
