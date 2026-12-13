"""Where everything lives in the application. Every service and tool takes its paths from here.

01_Application/
  01_interface/              the web store (HTML, CSS, JS, assets)
  02_services/               the Python parts that talk through the hub
  03_tools/                  record_dataset.py (record + train/test the gesture dataset)
  04_data/models/            hand_landmarker.task, face_landmarker.task (MediaPipe), yolov8s-oiv7.onnx (YOLO)
  04_data/faces.json         saved face descriptions for Face ID (no pictures)
  04_data/gesture_dataset/   your recorded DollarPy samples
  04_data/users.json         phones registered over Bluetooth
  05_python-env/             bundled Python 3.10 with all libraries
"""
from pathlib import Path

APP = Path(__file__).resolve().parent.parent  # 01_Application
INTERFACE = APP / "01_interface"
SERVICES = APP / "02_services"
DATA = APP / "04_data"
HAND_MODEL = DATA / "models" / "hand_landmarker.task"
YOLO_MODEL = DATA / "models" / "yolov8s-oiv7.onnx"
FACE_MODEL = DATA / "models" / "face_landmarker.task"
FACES_FILE = DATA / "faces.json"
GESTURE_DATASET = DATA / "gesture_dataset"
USERS_FILE = DATA / "users.json"
