# NOVA team guide

For each teammate and their AI assistant. Read this file, then `README.md`, before changing any code.

## How to use this with an AI assistant

Give it the whole `2_nova-app` folder (without `01_Application/05_python-env/`) and say:

> Read TEAM_GUIDE.md and README.md. I am doing package __. Follow the "Rules for everyone" section. Explain your plan before changing code.

## The project

**NOVA: Smart Electronics Store** (HCI course, Fall 2026). A desktop web store controlled with hand gestures in front of a webcam.

- Flow: choose a style (girl / boy / neutral), sign in by pointing at your phone and pinching, browse 8 products (phone, laptop, mouse, watch, TV, headphones, charger, cable).
- Gestures: open palm swipe = move focus, open palm circle = Home, point = highlight, pinch = select / confirm, held fist = back / cancel. Mouse and keyboard also work.

## Run it

Double-click `START_NOVA.bat` (Windows). It uses the bundled Python 3.10 in `01_Application/05_python-env/` and opens http://localhost:8000. Close the window to stop. `--preview` shows the camera with the hand skeleton. No phone: press **S** on the Welcome screen.

## How the parts connect

```
gesture_service ─┐
bluetooth_service ├─ TCP 5050 ──> hub.py <── WebSocket 8765 ──> browser (served on HTTP 8000)
context_service ─┘
```

Every message is a JSON object with a `type`. The hub forwards it to all other parts. The full message table is in `README.md`.

| Where | What it does |
|---|---|
| `02_services/hub.py` | The hub. `STICKY` types are replayed to late joiners; `QUIET` types are not printed |
| `02_services/bus.py` | `BusClient(name, on_message)`: how a Python service connects |
| `02_services/run.py` | Starts all services. A new service goes in its `commands` list |
| `02_services/gesture_service.py` | **The only program that opens the webcam.** `run()` reads each frame; `process()` handles the hand |
| `02_services/gestures.py` | Hand shapes and the DollarPy stroke recognizer (`StrokeDetector`, `to_points`) |
| `02_services/object_finder.py` | YOLO product finding and tracking, sends `scan` messages with boxes |
| `02_services/context_service.py` | Greeting, product order and reasons; history in `04_data/context.json` |
| `01_interface/app.js` | `handle()` receives hub messages; `send()` sends them; screens and actions |
| `01_interface/simple.js` | The simple screens (`SIMPLE_SCREENS`), which replace screens of the same name in `app.js` |
| `01_interface/features.js`, `nova3d.js` | Styles, 3D product models, product camera page |

## Rubric and current state (12 points)

| Item | Pts | State | Owner |
|---|---|---|---|
| YOLO object detection and tracking | 1 | Done | — |
| Context awareness service from scenario | 1 | Done, check against the scenario | D |
| CRUD content based on context | 2 | Create / read / update done, delete missing | C |
| Display AR object | 2 | Not started | AR |
| $1 recognition for objects and skeleton | 1 | Skeleton done, objects missing | C |
| User ID by face identification | 1 | Done (`face_watcher.py`) | A |
| Facial expression + adaptive interface | 1 | Done (`face_watcher.py`, product page, context) | A |
| Gaze tracking heatmap + adaptive interface | 2 | Not started | B |
| Record experiments with 10 users | 1 | Not started | D |

## Work packages

Write your name next to your package.

### AR: virtual try-on (2 pts). Owner: ______
Show a watch on the wrist and a phone in the palm, live in the camera picture.
- Add `tryon_start` / `tryon_stop` commands in `gesture_service.py`. While on, add the mirrored camera picture (small JPEG, under 40 KB, as `object_finder.py` does) and the hand's 3D rotation to the `frame` message.
- `nova3d.js` already has the watch and phone models; add a function that sets their rotation from outside.
- New try-on screen and a "Try it on" button on the product page.

### A: face (2 pts). Owner: ______
1. **Face ID sign-in.** Recognize a registered face and publish the same `user` message Bluetooth sends (`state: signed_in`, `userId`, `name`, `device`), so context and history work unchanged. Keep Bluetooth sign-in as the backup.
2. **Facial expression → adaptive interface.** Detect smile / frown / neutral and send it to `context_service.py` or the page to change what is shown. It must never select or buy anything.
- Course reference: Lab 6 (`03_Course_Materials/01_Labs/Lab 6...`), which uses `face_recognition` and DeepFace. These are **not installed** in the bundled Python. MediaPipe Face Landmarker (needs a model file) is the lighter option. Agree with the team before choosing.
- **Done.** `02_services/face_watcher.py` runs inside the gesture service. Face ID: face_recognition (Lab 6), faces in `04_data/faces.json` (no pictures). Expression: MediaPipe Face Landmarker blendshapes (`04_data/models/face_landmarker.task`). Libraries: `01_Application/requirements-face.txt` (install with `--no-deps`).

### B: eyes (2 pts). Owner: ______
1. **Gaze tracking** with a short calibration screen (look at dots).
2. **Heatmap** of where the user looked, and an interface that adapts to it (for example, move ignored products).
- Course reference: Lab 7 (facial landmarks, gaze, heatmaps). Use the face points from package A; don't build a second face pipeline: `FaceWatcher.latest` in `face_watcher.py` holds `(time, 478 face points [x, y] from 0 to 1)` from MediaPipe Face Landmarker, updated about 10 times a second. Points 468–477 are the irises. Add the gaze code in the same thread (`FaceWatcher._run`) or read `latest` from `gesture_service.py`.
- Webcam gaze is only accurate to about a product card, so don't use it for small buttons.

### C: the phone (3 pts). Owner: ______
This package runs on the **mobile phone**: the phone is the product camera, and the history screen opens on the phone. The laptop webcam stays for hands (and faces).
1. **Phone as the product camera + $1 on a held product.** The phone streams its camera over Wi-Fi with a free app (DroidCam or IP Webcam); OpenCV opens it by URL (`cv2.VideoCapture("http://<phone-ip>:<port>/video")`) or as a second camera index. While "Show me a product" is open (`scan_start` / `scan_stop`), YOLO (`object_finder.py`) reads the **phone** picture instead of the laptop one. Then feed the path of the YOLO box centre into DollarPy and map a shape to an action (for example circle = add to cart). Reuse `to_points` / `StrokeDetector` in `gestures.py`. Confirm with a pinch or an open palm before anything changes the cart. If the phone stream is missing, fall back to the laptop camera.
2. **Finish CRUD on the phone.** Delete and edit of the history in `context_service.py`, sent as hub messages, plus a "My history" page opened in the phone's browser. Today the hub listens only on `127.0.0.1` (`hub.py`) and `app.js` connects to `ws://127.0.0.1:8765`, so the phone cannot reach it: make the hub listen on the Wi-Fi address and the page connect to `location.hostname`. Do this only on a private Wi-Fi or a phone hotspot: anyone on the same network could open the store.

### D: testing (2 pts). Owner: ______
1. **Logging.** A small service (`BusClient("logger")`, added to `run.py`) that saves every hub message except `frame` and `scan` to one file per session, with timestamps. Start early so all features get recorded.
2. **Experiments with 10 users**: task list, consent, sessions, results table (time, errors, success, satisfaction). Also check that the context service follows the scenario in `02_Documentation/03_PACT_Analysis_and_User_Scenario/`.

If the team has 6 people, split D: one does logging, one runs the experiments.

## Rules for everyone

1. **Two cameras, one owner each.** The **laptop webcam** is opened only by `gesture_service.py` (Windows allows one program per camera): hands, and faces for A and B. New laptop-camera features receive frames from its `run()` loop, or run in their own thread like `ObjectFinder`, so hand tracking stays fast. The **phone camera** belongs to package C (products). Don't open either camera anywhere else.
2. **Talk through the hub.** New data = a new message `type`. Don't call another service directly. Messages must stay under 64 KB.
3. **Only a pinch confirms.** Camera detection, gaze or expression can highlight or reorder, never select or buy.
4. **Privacy.** Camera pictures and face data stay on this computer and the team's own phone. Never commit face images, `users.json`, `context.json` or experiment data with real names.
5. **Libraries:** install into `01_Application/05_python-env/` and add them, with versions, to `01_Application/requirements.txt`. Tell the team first.
6. **Test before sharing:**
   ```
   01_Application\05_python-env\python.exe 01_Application\02_services\gestures.py
   01_Application\05_python-env\python.exe 01_Application\02_services\context_service.py --test
   ```
7. **Share changes with git.** The project is not a repository yet; create one (GitHub and a Trello board are required) before splitting the work, and keep each package on its own branch.
