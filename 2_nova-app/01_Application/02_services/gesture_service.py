"""Gesture service: webcam -> MediaPipe hand skeleton -> poses and DollarPy movements -> hub.

The camera starts right away, so the user can point and pinch to choose their phone and
sign in. Only the 21 landmark points, the hand shape and recognized gestures are sent to the
hub. While the "Find a product" screen is open, a small live picture is sent to the page on this
computer too (see object_finder.py), and so is it on the "Try it on" screen, with where the 3D watch or phone goes
on the hand (tryon.py). Nothing is saved.

Usage: python gesture_service.py [--camera 0] [--preview]
"""
import argparse
import base64
import time

from camera import open_camera  # before cv2: it sets an option cv2 reads when it loads
import cv2

from bus import BusClient
from face_watcher import FaceWatcher, PhoneCamera
from gestures import INDEX_TIP, MIDDLE_MCP, PinchGuard, PoseTracker, SmoothCursor, StrokeDetector, to_screen, to_stroke
from object_finder import ObjectFinder
from tryon import Smoother, poses
from video_dataset import create_landmarker, detect_3d, load_templates

from paths import HAND_MODEL as MODEL
PINCH_REWIND = 0.25  # seconds the cursor goes back when the hand starts to pinch
NO_HAND_AFTER = 0.5  # seconds without a hand before the status becomes "no hand"
TRYON_WIDTH = 560    # the try-on picture; the hub reads at most 64 KB per message
CONNECTIONS = [(0, 1), (1, 2), (2, 3), (3, 4), (0, 5), (5, 6), (6, 7), (7, 8), (5, 9), (9, 10), (10, 11),
               (11, 12), (9, 13), (13, 14), (14, 15), (15, 16), (13, 17), (0, 17), (17, 18), (18, 19), (19, 20)]


class GestureService:
    def __init__(self, camera_index, preview, face_camera=None):
        self.camera_index = camera_index
        self.face_camera = face_camera  # the phone (IP Webcam) for the face watcher, or None for this camera
        self.preview = preview
        self.want_camera = True
        self.tryon = None  # a Smoother while the "Try it on" screen is open
        self.bus = BusClient("gesture", on_message=self.on_message)
        self.finder = ObjectFinder(self.bus.send)
        self.faces = FaceWatcher(self.bus.send)

    def on_message(self, msg):
        self.faces.on_message(msg)
        if msg.get("type") == "command" and msg.get("cmd") in ("camera_start", "camera_stop"):
            self.want_camera = msg["cmd"] == "camera_start"
        elif msg.get("type") == "command" and msg.get("cmd") == "scan_start":
            self.finder.start()
        elif msg.get("type") == "command" and msg.get("cmd") == "scan_stop":
            self.finder.stop()
        elif msg.get("type") == "command" and msg.get("cmd") in ("tryon_start", "tryon_stop"):
            self.tryon = Smoother() if msg["cmd"] == "tryon_start" else None

    def run(self):
        if not MODEL.exists():
            raise SystemExit(f"Missing model file: {MODEL}\nDownload hand_landmarker.task from the MediaPipe "
                             "Hand Landmarker page and place it there.")
        self.bus.start()
        self.faces.start()
        if self.face_camera:
            PhoneCamera(self.face_camera, self.faces).start()
        with create_landmarker() as landmarker:
            cap = None
            while True:
                if not self.want_camera:
                    if cap is not None:
                        cap.release()
                        cap = None
                        cv2.destroyAllWindows()
                        self.bus.send({"type": "camera", "state": "off"})
                    time.sleep(0.1)
                    continue
                if cap is None:
                    cap = self.open_camera()
                    if cap is None:
                        time.sleep(2)
                        continue
                    self.reset()
                ok, frame = cap.read()
                if not ok:
                    self.bus.send({"type": "camera", "state": "error", "message": "Camera stopped sending frames"})
                    cap.release()
                    cap = None
                    time.sleep(1)
                    continue
                frame = cv2.flip(frame, 1)
                self.finder.offer(frame)
                if not self.face_camera:
                    self.faces.offer(frame)
                self.process(landmarker, frame)  # mirror so moving right moves right on screen

    def open_camera(self):
        cap = open_camera(self.camera_index)
        if cap is None:
            self.bus.send({"type": "camera", "state": "error", "message": "No camera found or it is in use"})
            return None
        self.bus.send({"type": "camera", "state": "on"})
        return cap

    def reset(self):
        templates, counts = load_templates()  # re-read the dataset each time the camera starts
        print(f"[gesture] DollarPy templates from your dataset: {counts or 'none yet (using built-in shapes)'}")
        self.poses = PoseTracker()
        self.strokes = StrokeDetector(templates)
        self.smooth = SmoothCursor()
        self.guard = PinchGuard()
        self.closing = False
        self.trail = []  # recent (time, cursor)
        self.cursor = None
        self.hand_state = None
        self.last_seen = 0.0
        self.last_ts = 0

    def process(self, landmarker, frame):
        now = time.monotonic()
        ts = max(int(now * 1000), self.last_ts + 1)  # MediaPipe needs increasing timestamps
        self.last_ts = ts
        lm, world = detect_3d(landmarker, frame, ts)

        if lm:
            self.last_seen = now
        state = "tracked" if now - self.last_seen < NO_HAND_AFTER else "none"
        if state != self.hand_state:
            self.hand_state = state
            self.bus.send({"type": "hand", "state": state})

        pose, event = self.poses.update(lm, now, world)
        if event:
            self.bus.send({"type": "gesture", "name": event})

        was_closing, self.closing = self.closing, self.guard.update(lm, pose, now)
        if self.closing and not was_closing and self.trail:
            # The hand already sank a little before the closing showed: go back to just before it.
            self.cursor = next((c for at, c in reversed(self.trail) if now - at >= PINCH_REWIND), self.trail[0][1])

        if lm:
            target = to_screen(lm[INDEX_TIP] if pose in ("point", "pinch") else lm[MIDDLE_MCP])
            if self.closing:  # hold the cursor still while pinching so the focus does not slip
                self.smooth.pos = self.cursor
                self.smooth.hold()
            else:
                self.smooth.move(target, "tip" if pose in ("point", "pinch") else "palm", now)
                self.cursor = self.smooth.pos
        elif state == "none":  # the hand left: start fresh where it comes back
            self.smooth, self.cursor = SmoothCursor(), None
        if self.closing:
            swipe = self.strokes.cancel()
        else:
            if lm:
                self.trail = [(at, c) for at, c in self.trail if now - at < 1.0] + [(now, self.cursor)]
            else:
                self.trail = []
            swipe = self.strokes.update(to_stroke(lm[MIDDLE_MCP]) if lm else None, pose, now)
        if swipe:
            self.bus.send({"type": "gesture", **swipe})

        self.bus.send({
            "type": "frame", "pose": pose, "steady": self.closing and was_closing,  # first closing frame re-focuses the rewound spot
            "cursor": [round(c, 4) for c in self.cursor] if lm and self.cursor else None,
            "landmarks": [[round(x, 4), round(y, 4)] for x, y in lm] if lm else None,
        })
        if self.tryon:
            self.send_tryon(frame, lm, world)
        if self.preview:
            self.show_preview(frame, lm, pose)

    def send_tryon(self, frame, lm, world):
        """The camera picture and where the watch and the phone go on the hand (AR try-on)."""
        smoother = self.tryon
        h, w = frame.shape[:2]
        pose = smoother.update(poses(lm, world, w, h) if lm and world else None)
        small = cv2.resize(frame, (TRYON_WIDTH, round(h * TRYON_WIDTH / w)))
        jpg = None
        for quality in (70, 50, 35):  # a busy picture compresses less: lower the quality until it fits
            ok, data = cv2.imencode(".jpg", small, [cv2.IMWRITE_JPEG_QUALITY, quality])
            if ok and len(data) < 40000:
                jpg = base64.b64encode(data).decode()
                break
        self.bus.send({"type": "tryon", "image": jpg, "pose": pose})

    def show_preview(self, frame, lm, pose):
        h, w = frame.shape[:2]
        if lm:
            pts = [(int(x * w), int(y * h)) for x, y in lm]
            for a, b in CONNECTIONS:
                cv2.line(frame, pts[a], pts[b], (255, 144, 161), 2)
            for p in pts:
                cv2.circle(frame, p, 4, (255, 255, 255), -1)
        cv2.putText(frame, pose, (12, 32), cv2.FONT_HERSHEY_SIMPLEX, 1, (56, 178, 255), 2)
        cv2.imshow("NOVA gesture preview (not recorded)", frame)
        cv2.waitKey(1)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--camera", type=int, default=0, help="camera index (default 0)")
    parser.add_argument("--preview", action="store_true", help="show a debug window with the skeleton")
    parser.add_argument("--face-camera", help="camera for Face ID, expressions and gaze: the phone's IP Webcam "
                        "address (192.168.1.5:8080) or a camera number; default: the same camera as the hands")
    args = parser.parse_args()
    try:
        GestureService(args.camera, args.preview, args.face_camera).run()
    except KeyboardInterrupt:
        pass
