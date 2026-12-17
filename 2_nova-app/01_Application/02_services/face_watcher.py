"""Face watcher (Lab 6): who is in front of the camera, and how they feel about what they see.

It runs inside the gesture service, which owns the webcam, in its own thread. Face ID is heavy and slows hand
tracking down, so each part runs only while the page asks for it (`face_mode` command): Face ID on the "Sign in with
your face" screen, expressions on product pages, gaze on Home and product pages once it is calibrated. Otherwise
the watcher does nothing.

  Face ID     face_recognition, as in Lab 6: the face is compared with the saved faces of registered users.
              dlib's work runs in its own process (FaceIdProcess): Python lets only one thread of a process run at a
              time (the GIL), so in a thread it held hand tracking up; a separate process uses another CPU core. A steady match signs that user in with the same `user` message the Bluetooth
              sign-in sends. A user who signed in with their phone saves their face with the `face_enroll` command.
              Only the 128 numbers that describe a face are saved (04_data/faces.json), never a picture.
  Expression  MediaPipe Face Landmarker blendshapes: happy (smile), unhappy (frown) or neutral, sent as a `face`
              message when it changes. It only adapts what is shown; it never selects or buys anything.

  Gaze        gaze.py (Lab 7): the iris points and eye blendshapes of the same Face Landmarker, mapped to the screen
              after a 9-dot calibration (`gaze_point` / `gaze_fit` commands), sent as `gaze` messages about 10
              times a second.

Camera: the laptop webcam by default (pictures handed over by the gesture service), or the phone's camera when NOVA
is started with --face-camera (PhoneCamera: the Android app IP Webcam). Then the laptop camera only follows the hands,
and the phone, on a stand near the screen at eye level, sees the face closer and sharper.

`latest` holds the newest 478 face points (x, y from 0 to 1) and their time while the Face Landmarker runs.

Self-test: python face_watcher.py --test
"""
import importlib.util
import json
import os
import pickle
import subprocess
import sys
import threading
import time
import types

import cv2
import numpy as np

from gaze import Gaze, features
from paths import APP, FACE_MODEL, FACES_FILE

if importlib.util.find_spec("pkg_resources") is None:
    # face_recognition_models still imports pkg_resources, which setuptools 81+ no longer ships.
    _shim = types.ModuleType("pkg_resources")
    _shim.resource_filename = lambda pkg, path: os.path.join(os.path.dirname(importlib.util.find_spec(pkg).origin), path)
    sys.modules["pkg_resources"] = _shim

MATCH = 0.5          # face distance below this is the same person (face_recognition's own default is 0.6)
SAME_FOR = 3         # the same person must be recognized this many times in a row
ID_EVERY = 0.4       # seconds between face ID checks
ID_SCALE = 0.5       # face ID reads a half-size picture, as Lab 6 does, to stay fast
ENROLL_SAMPLES = 3   # face descriptions saved per enrollment
KEEP = 6             # descriptions kept per user (newest)
MOOD_EVERY = 0.1     # seconds between expression checks
MOOD_HOLD = 1.0      # a new expression must last this long before it is reported
SMILE, FROWN, BROWS = 0.5, 0.3, 0.55  # blendshape scores (0 to 1)


def expression(blend):
    """Blendshape scores -> 'happy', 'unhappy' or 'neutral'."""
    both = lambda name: (blend.get(name + "Left", 0) + blend.get(name + "Right", 0)) / 2
    if both("mouthSmile") > SMILE:
        return "happy"
    if both("mouthFrown") > FROWN or both("browDown") > BROWS:
        return "unhappy"
    return "neutral"


class MoodTracker:
    """Reports an expression only after it has lasted MOOD_HOLD seconds, so a blink or a word does not count."""

    def __init__(self):
        self.mood, self.candidate, self.since = "neutral", "neutral", 0.0

    def update(self, mood, now):
        """Returns the new mood when it changes, else None."""
        if mood != self.candidate:
            self.candidate, self.since = mood, now
        if self.candidate != self.mood and now - self.since >= MOOD_HOLD:
            self.mood = self.candidate
            return self.mood
        return None


def load_faces():
    try:
        return json.loads(FACES_FILE.read_text(encoding="utf-8")).get("faces", [])
    except (OSError, ValueError):
        return []


def save_face(faces, user, encodings):
    """Add a user's new face descriptions (newest KEEP kept) and write the file."""
    entry = next((f for f in faces if f["userId"] == user["userId"]), None)
    if entry is None:
        entry = {"userId": user["userId"], "name": user["name"], "encodings": []}
        faces.append(entry)
    entry["name"] = user["name"]
    entry["encodings"] = (entry["encodings"] + [[round(float(v), 5) for v in e] for e in encodings])[-KEEP:]
    FACES_FILE.write_text(json.dumps({"faces": faces}), encoding="utf-8")


def identify(encoding, faces):
    """The saved face closest to this one, if it is close enough: (entry, distance) or (None, distance)."""
    best, best_d = None, 1.0
    for entry in faces:
        if entry["encodings"]:
            d = float(np.linalg.norm(np.array(entry["encodings"]) - encoding, axis=1).min())
            if d < best_d:
                best, best_d = entry, d
    return (best, best_d) if best_d < MATCH else (None, best_d)


class FaceIdProcess:
    """Face ID in a separate process (this file run with --worker). Pictures go in and face descriptions come back
    as pickles through the process's stdin and stdout, as in Lab 4. Waiting for the answer does not block other threads."""

    def __init__(self):
        self.proc = subprocess.Popen([sys.executable, __file__, "--worker"], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        if pickle.load(self.proc.stdout) != "ready":  # loading dlib's models takes 1-2 s
            raise RuntimeError("the face ID process did not start")

    def encodings(self, rgb):
        """The 128-number description of every face in an RGB picture."""
        pickle.dump(rgb, self.proc.stdin)
        self.proc.stdin.flush()
        return pickle.load(self.proc.stdout)

    def close(self):
        try:
            self.proc.stdin.close()  # the worker stops at the end of its input
            self.proc.wait(timeout=3)
        except (OSError, subprocess.TimeoutExpired):
            self.proc.kill()


def _worker():
    """The face ID process: reads pictures from stdin until it closes, answers with their face descriptions."""
    inp, out = sys.stdin.buffer, sys.stdout.buffer
    sys.stdout = sys.stderr  # only pickles may go into the pipe
    import face_recognition
    pickle.dump("ready", out)
    out.flush()
    while True:
        try:
            rgb = pickle.load(inp)
        except EOFError:
            return
        pickle.dump(face_recognition.face_encodings(rgb, face_recognition.face_locations(rgb)), out)
        out.flush()


def camera_source(text):
    """What --face-camera means: '1' is a camera on this computer, '192.168.1.5' or '192.168.1.5:8080' or a full URL
    is IP Webcam on a phone (its stream is http://<phone>:8080/video)."""
    text = text.strip()
    if text.isdigit():
        return int(text)
    if "://" not in text:
        text = f"http://{text}{'' if ':' in text else ':8080'}/video"
    return text


class PhoneCamera:
    """Reads the phone's camera for the face watcher, only while the watcher wants pictures."""

    WIDTH = 960      # bigger pictures only cost time; the eyes are big enough at this size
    IDLE = 10        # seconds without a wish before the stream is closed (opening it again takes a second)
    RETRY = 3

    def __init__(self, source, watcher):
        self.source, self.watcher = camera_source(source), watcher

    def start(self):
        threading.Thread(target=self._run, name="phone-camera", daemon=True).start()

    def _run(self):
        cap, unwanted_since, warned = None, None, False
        while True:
            if not self.watcher.wanted():
                unwanted_since = unwanted_since or time.monotonic()
                if cap is not None and time.monotonic() - unwanted_since > self.IDLE:
                    cap = cap.release()
                time.sleep(0.1)
                continue
            unwanted_since = None
            if cap is None:
                cap = cv2.VideoCapture(self.source) if isinstance(self.source, int) else cv2.VideoCapture(
                    self.source, cv2.CAP_FFMPEG, [cv2.CAP_PROP_OPEN_TIMEOUT_MSEC, 3000, cv2.CAP_PROP_READ_TIMEOUT_MSEC, 3000])
                if not cap.isOpened():
                    cap = cap.release()
                    if not warned:
                        print(f"[faces] cannot open the phone camera {self.source}")
                        self.watcher.send({"type": "face_camera", "state": "error", "message":
                                           "I can't reach the phone camera. In IP Webcam tap Start server, and keep the "
                                           "phone on the same Wi-Fi as this laptop."})
                    warned = True
                    time.sleep(self.RETRY)
                    continue
                print(f"[faces] reading the phone camera {self.source}")
                if warned:
                    self.watcher.send({"type": "face_camera", "state": "on"})
                warned = False
            ok, frame = cap.read()  # reading as fast as it comes keeps only fresh pictures in the stream's buffer
            if not ok:
                cap = cap.release()
                continue
            h, w = frame.shape[:2]
            if w > self.WIDTH:
                frame = cv2.resize(frame, (self.WIDTH, round(h * self.WIDTH / w)))
            self.watcher.offer(cv2.flip(frame, 1))  # mirrored, like the laptop camera


class FaceWatcher:
    def __init__(self, send):
        self.send = send
        self.latest = None   # (time, [[x, y] * 478])
        self.user = None     # the signed-in user, from the hub
        self.enroll = False
        self.want_id = self.want_mood = self.want_gaze = False  # set by the page with the face_mode command
        self.gaze = Gaze()
        self.moods = MoodTracker()
        self._frame = None
        self._lock = threading.Lock()
        self._wake = threading.Event()

    def start(self):
        threading.Thread(target=self._run, name="faces", daemon=True).start()

    def wanted(self):
        return self.want_id or self.want_mood or self.want_gaze or self.enroll

    def offer(self, frame):
        """Called with every camera picture; only the newest one is kept, and only while something is wanted."""
        if not self.wanted():
            return
        with self._lock:
            self._frame = frame
        self._wake.set()

    def on_message(self, msg):
        if msg.get("type") == "user" and msg.get("state") == "signed_in":
            self.user = msg
        elif msg.get("type") == "command" and msg.get("cmd") == "face_mode":
            if msg.get("mood") and not self.want_mood:
                self.moods = MoodTracker()  # each product page starts neutral
            self.want_id, self.want_mood, self.want_gaze = bool(msg.get("id")), bool(msg.get("mood")), bool(msg.get("gaze"))
            if self.want_id and not load_faces():
                self.send({"type": "face_id", "state": "failed", "message": "No saved face yet. Sign in with your phone, then save your face."})
        elif msg.get("type") == "command" and msg.get("cmd") == "gaze_start":
            self.gaze.start()
        elif msg.get("type") == "command" and msg.get("cmd") == "gaze_point":  # the dot the user looks at, or None
            self.gaze.target = (msg["x"], msg["y"]) if msg.get("x") is not None else None
        elif msg.get("type") == "command" and msg.get("cmd") == "gaze_fit":
            self.gaze.target = None
            error = self.gaze.fit()
            print(f"[faces] gaze calibration: {'error %.3f' % error if error is not None else 'not enough samples'}")
            self.send({"type": "gaze_calibrated", "ok": error is not None, "error": round(error, 3) if error is not None else None})
        elif msg.get("type") == "command" and msg.get("cmd") == "face_enroll":
            if not self.user or self.user.get("userId") == "GUEST":
                self.send({"type": "face_id", "state": "failed", "message": "Sign in with your phone first."})
            else:
                self.enroll = True
        self._wake.set()  # so the loop can start or stop the face ID process

    def _run(self):
        import mediapipe as mp
        from mediapipe.tasks import python as mp_python
        from mediapipe.tasks.python import vision

        options = vision.FaceLandmarkerOptions(base_options=mp_python.BaseOptions(model_asset_path=str(FACE_MODEL)),
                                               output_face_blendshapes=True, num_faces=1)
        faces = load_faces()
        print(f"[faces] saved faces: {', '.join(f['name'] for f in faces) or 'none yet'}")
        streak, samples, worker = (None, 0), [], None
        next_id = next_mood = 0.0
        with vision.FaceLandmarker.create_from_options(options) as landmarker:
            while True:
                self._wake.wait()
                self._wake.clear()
                need_id = self.enroll or (self.want_id and not self.user and faces)
                if worker and not need_id:  # left the face screen: free the process and its memory
                    worker = worker.close()
                with self._lock:
                    frame, self._frame = self._frame, None
                if frame is None:
                    continue
                now = time.monotonic()
                rgb = None
                if (self.want_mood or self.want_gaze) and now >= next_mood:
                    next_mood = now + MOOD_EVERY
                    rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                    found = landmarker.detect(mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb))
                    if found.face_landmarks:
                        self.latest = (now, [[p.x, p.y] for p in found.face_landmarks[0]])
                        blend = {c.category_name: c.score for c in found.face_blendshapes[0]}
                        changed = self.want_mood and self.moods.update(expression(blend), now)
                        if changed and self.user:
                            self.send({"type": "face", "mood": changed})
                        if self.want_gaze:
                            feats = features(self.latest[1], blend)
                            if self.gaze.target is not None:
                                self.gaze.add(feats)
                            elif (point := self.gaze.predict(feats)):
                                self.send({"type": "gaze", "x": point[0], "y": point[1]})
                if need_id and now >= next_id:
                    small = cv2.resize(rgb if rgb is not None else cv2.cvtColor(frame, cv2.COLOR_BGR2RGB), None, fx=ID_SCALE, fy=ID_SCALE)
                    try:
                        worker = worker or FaceIdProcess()
                        encodings = worker.encodings(small)
                    except (OSError, EOFError, RuntimeError, pickle.UnpicklingError) as exc:
                        print(f"[faces] face ID process failed: {exc}")
                        self.send({"type": "face_id", "state": "failed", "message": "Face ID is not available right now."})
                        self.want_id = self.enroll = False
                        worker = worker and worker.close()
                        continue
                    next_id = time.monotonic() + ID_EVERY
                    if self.enroll:
                        if len(encodings) == 1:
                            samples.append(encodings[0])
                        if len(samples) >= ENROLL_SAMPLES:
                            save_face(faces, self.user, samples)
                            self.enroll, samples = False, []
                            print(f"[faces] saved the face of {self.user['name']}")
                            self.send({"type": "face_id", "state": "saved", "name": self.user["name"]})
                        continue
                    entry = identify(encodings[0], faces)[0] if len(encodings) == 1 else None
                    who = entry["userId"] if entry else None
                    streak = (who, streak[1] + 1 if who and who == streak[0] else 1)
                    if who and streak[1] >= SAME_FOR and not self.user:
                        self.user = {"type": "user", "state": "signed_in", "userId": entry["userId"],
                                     "name": entry["name"], "device": "Face ID"}
                        print(f"[faces] {entry['name']} signed in with Face ID")
                        self.send(self.user)


def _self_test():
    blend = lambda **k: {f"{n}{s}": v for n, v in k.items() for s in ("Left", "Right")}
    assert expression(blend(mouthSmile=0.86)) == "happy"
    assert expression(blend(mouthFrown=0.4)) == "unhappy" and expression(blend(browDown=0.7)) == "unhappy"
    assert expression(blend(mouthSmile=0.2, browDown=0.1)) == "neutral"
    m = MoodTracker()
    assert m.update("happy", 0.0) is None and m.update("happy", 0.5) is None and m.update("happy", 1.0) == "happy"
    assert m.update("neutral", 1.1) is None and m.update("happy", 1.2) is None  # a short change is ignored
    me, other = np.zeros(128), np.full(128, 0.1)  # distance 1.13
    faces = [{"userId": "U001", "name": "Adham", "encodings": [list(me)]}]
    assert identify(me + 0.01, faces)[0]["userId"] == "U001" and identify(other, faces)[0] is None
    assert camera_source("1") == 1 and camera_source("192.168.1.5") == "http://192.168.1.5:8080/video"
    assert camera_source(" 10.0.0.7:4747 ") == "http://10.0.0.7:4747/video" and camera_source("http://x/y") == "http://x/y"
    worker = FaceIdProcess()  # the real face ID process, through its pipe
    try:
        assert worker.encodings(np.zeros((240, 320, 3), np.uint8)) == []
        photo = APP.parent / "03_Course_Materials/01_Labs/Lab 6 - Face Detection and Recognition/Face Recognition/people/Mazen.jpg"
        if photo.exists():
            rgb = cv2.cvtColor(cv2.imread(str(photo)), cv2.COLOR_BGR2RGB)
            found = worker.encodings(cv2.resize(rgb, (480, round(480 * rgb.shape[0] / rgb.shape[1]))))
            assert len(found) == 1 and len(found[0]) == 128
    finally:
        worker.close()
    print("face self-test passed")


if __name__ == "__main__":
    _worker() if "--worker" in sys.argv else _self_test()
