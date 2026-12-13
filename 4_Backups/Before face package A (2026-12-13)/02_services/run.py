"""Start the whole NOVA system: hub, gesture service, Bluetooth service, and the browser.

Usage: START_NOVA.bat  (or: python 01_Application/02_services/run.py [--camera 0] [--preview])   Ctrl+C stops everything
"""
import argparse
import subprocess
import sys
import time
import webbrowser
from pathlib import Path

SERVICES = Path(__file__).resolve().parent  # run.py lives in 02_services next to the services

parser = argparse.ArgumentParser(description="Start the NOVA system")
parser.add_argument("--camera", default="0", help="camera index for the gesture service")
parser.add_argument("--preview", action="store_true", help="show the camera debug window")
args = parser.parse_args()

commands = [
    ["hub.py"],
    ["gesture_service.py", "--camera", args.camera] + (["--preview"] if args.preview else []),
    ["bluetooth_service.py"],
    ["context_service.py"],
]
procs = []
try:
    for cmd in commands:
        procs.append(subprocess.Popen([sys.executable, *cmd], cwd=SERVICES))
        time.sleep(0.8 if cmd[0] == "hub.py" else 0)  # let the hub open its ports first
    time.sleep(1.5)
    webbrowser.open("http://localhost:8000")
    while all(p.poll() is None for p in procs):
        time.sleep(0.5)
    print("A service stopped; shutting down.")
except KeyboardInterrupt:
    pass
finally:
    for p in procs:
        p.terminate()
    for p in procs:
        p.wait()
    subprocess.run([sys.executable, "camera.py", "--restore"], cwd=SERVICES)  # the camera's own settings back
