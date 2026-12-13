"""Teach NOVA your own products with short videos, so the product camera recognizes them.

Close NOVA first (only one program can use the camera), then:  TEACH_PRODUCTS.bat
Follow the big text. SPACE (or a click) starts each 5-second clip after a countdown, so you have time to
pick the product up. Hold it in the square and turn it slowly. Two clips each: move a little for the second.
    SPACE / click  record        N  skip this product        U  delete the last clip        Q / Esc  quit
TEACH_PRODUCTS.bat --evaluate tests what is already recorded.
"""
import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "02_services"))
from camera import open_camera  # noqa: E402
import cv2  # noqa: E402
from product_learner import DATASET, NOTHING, PRODUCTS, clips, evaluate, guide, load_net  # noqa: E402

WINDOW = "NOVA - teach your products"
COUNTDOWN, SECONDS, CLIPS = 3.0, 5.0, 2
NAMES = {NOTHING: "NOTHING: empty hands, move them around", "phone": "PHONE", "laptop": "LAPTOP", "mouse": "MOUSE",
         "watch": "SMART WATCH", "tv": "TV (or a monitor)", "headphones": "HEADPHONES", "charger": "CHARGER HEAD",
         "cable": "CHARGER CABLE"}


def save(name, frames, seconds):
    folder = DATASET / name
    folder.mkdir(parents=True, exist_ok=True)
    files = clips(name)
    path = folder / f"sample_{int(files[-1].stem.split('_')[1]) + 1 if files else 1:02d}.mp4"
    h, w = frames[0].shape[:2]
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), len(frames) / seconds, (w, h))
    if not writer.isOpened():
        raise SystemExit(f"Could not write the video {path}")
    for frame in frames:
        writer.write(frame)
    writer.release()
    return path


def record(camera):
    cap = open_camera(camera)
    if cap is None:
        raise SystemExit("No camera found or it is in use. Close NOVA (or the other program) and try again.")
    todo = [n for n in [NOTHING, *PRODUCTS] for _ in range(CLIPS - min(len(clips(n)), CLIPS))]
    saved, go_at, frames, clicked = [], None, [], []
    cv2.namedWindow(WINDOW)
    cv2.setWindowProperty(WINDOW, cv2.WND_PROP_TOPMOST, 1)
    cv2.setMouseCallback(WINDOW, lambda e, *_: clicked.append(1) if e == cv2.EVENT_LBUTTONDOWN else None)
    font = cv2.FONT_HERSHEY_SIMPLEX
    while True:
        ok, frame = cap.read()
        if not ok:
            print("The camera stopped sending frames.")
            break
        frame = cv2.flip(frame, 1)
        now, color = time.monotonic(), (255, 255, 255)
        name = todo[0] if todo else None
        if name is None:
            status = "All done! Press Q"
        elif go_at is None:
            status = "Press SPACE when ready   (N = skip)"
        elif now < go_at:
            status, color = f"Get ready... {int(go_at - now) + 1}", (0, 220, 255)
        else:
            frames.append(frame)
            status, color = f"RECORDING {max(0, SECONDS - (now - go_at)):.0f}   turn it slowly", (80, 80, 255)
            if now - go_at >= SECONDS:
                saved.append((name, save(name, frames, now - go_at)))
                print(f"Saved {name}/{saved[-1][1].name}")
                todo.pop(0)
                go_at, frames = None, []
        view = frame.copy()
        h, w = view.shape[:2]
        x, y, s = guide(view)
        cv2.rectangle(view, (x, y), (x + s, y + s), color, 2)
        cv2.rectangle(view, (0, 0), (w, 72), (20, 20, 20), -1)
        if name:
            part = CLIPS - todo.count(name) + 1
            cv2.putText(view, f"{NAMES[name]}  ({part}/{CLIPS})", (12, 30), font, 0.8, (56, 178, 255), 2)
        cv2.putText(view, status, (12, 60), font, 0.65, color, 2)
        cv2.imshow(WINDOW, view)
        key = cv2.waitKey(1) & 0xFF
        start = key == ord(" ") or bool(clicked)
        clicked.clear()
        if key in (ord("q"), 27) or cv2.getWindowProperty(WINDOW, cv2.WND_PROP_VISIBLE) < 1:
            break
        if go_at is not None or not (name or saved):
            continue
        if start and name:
            go_at, frames = time.monotonic() + COUNTDOWN, []
        elif key == ord("n") and name:
            todo = [n for n in todo if n != name]
        elif key == ord("u") and saved:
            last, path = saved.pop()
            path.unlink(missing_ok=True)
            todo.insert(0, last)
    cap.release()
    cv2.destroyAllWindows()
    test()


def test():
    if not any(clips(n) for n in PRODUCTS) or not clips(NOTHING):
        print("Nothing to learn yet: record NOTHING and at least one product.")
        return
    print("Learning your products, this takes a minute or two...")
    evaluate(load_net())
    print("Done. Start NOVA and try the Camera page.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Teach NOVA your own products")
    parser.add_argument("--camera", type=int, default=0, help="camera index (default 0)")
    parser.add_argument("--evaluate", action="store_true", help="only test what is already recorded")
    args = parser.parse_args()
    test() if args.evaluate else record(args.camera)
