# NOVA · Smart Electronics Store (HCI Project, Phase II)

A desktop web store controlled with hand gestures in front of a webcam. MediaPipe tracks your
hand skeleton from the first screen, you point at your phone to sign in over Bluetooth, and DollarPy classifies hand movements. All parts talk to each other through a socket hub.

## Where each Phase II item lives

| Rubric item | Code |
|---|---|
| Implementation of Figma interface | `01_Application/01_interface/` — a simple 8-product store (`simple.js`, `simple.css`, products in `data.js`). `app.js` still holds the detailed Figma screens ("NOVA — Redesign"); the simple ones replace those of the same name |
| Track human skeleton (MediaPipe) and classify movement (DollarPy) | `01_Application/02_services/gesture_service.py` (camera + MediaPipe Hand Landmarker, 21 points) and `01_Application/02_services/gestures.py` (hand shapes + DollarPy stroke recognizer), with templates recorded by `01_Application/03_tools/record_dataset.py` |
| Bluetooth: capture user ID and discover | `01_Application/02_services/bluetooth_service.py` — classic + BLE discovery, matches devices to user IDs in `01_Application/04_data/users.json` |
| Socket programming between parts | `01_Application/02_services/hub.py` (TCP server for Python services + WebSocket server for the browser) and `01_Application/02_services/bus.py` (TCP client) |
| Find a physical product with the camera (YOLO, Lab 8) | `01_Application/02_services/object_finder.py` — YOLOv8s (Open Images V7) finds phones, laptops, mice, watches, TVs, headphones and plugs on the "Show me a product" screen (it cannot find charger cables) |
| 3D products and girls / boys / neutral styles | `01_Application/01_interface/nova3d.js` (models + WebGL), `features.js`, `themes.css` |
| Capture user ID with face identification (Lab 6) | `01_Application/02_services/face_watcher.py` — face_recognition, in its own process so it does not slow the hand down, compares the face with the saved faces in `04_data/faces.json` and signs that user in; a phone-signed-in user saves their face on the "Session ready" screen |
| Facial expression + adaptive interface (Lab 6) | `face_watcher.py` (MediaPipe Face Landmarker blendshapes: happy / unhappy / neutral) → the product page reacts (lights up "Add to cart" on a smile, offers other products on a frown) and `context_service.py` remembers it |
| Load different content based on context | `01_Application/02_services/context_service.py` — who signed in (and what they viewed or bought), what the camera saw, the time of day and the chosen style decide the greeting, the order of the products and the reason shown on them |

## Folder layout

```
2_nova-app/
├─ START_NOVA.bat                 start the store (the only launcher)
├─ RECORD_GESTURES.bat            record + train/test the gesture dataset
├─ README.md
├─ 01_Application/                everything that runs
│  ├─ 01_interface/               the web store: index.html, styles.css, app.js, data.js, assets/
│  ├─ 02_services/                run.py, hub.py, bus.py, gesture_service.py, gestures.py, video_dataset.py,
│  │                              camera.py,
│  │                              bluetooth_service.py, context_service.py, paths.py
│  ├─ 03_tools/                   record_dataset.py
│  ├─ 04_data/
│  │  ├─ models/                  hand_landmarker.task, face_landmarker.task (MediaPipe), yolov8s-oiv7.onnx (YOLO products)
│  │  ├─ gesture_dataset/         your recorded gesture videos (made by RECORD_GESTURES.bat)
│  │  ├─ users.json               phones registered over Bluetooth (made on first sign-in)
│  │  └─ users.example.json       what users.json looks like
│  ├─ 05_python-env/              bundled Python 3.10 with all libraries
│  └─ requirements.txt
├─ 02_Documentation/
│  ├─ 01_Requirements/            HCI Project (Phase II) brief
│  ├─ 02_Survey_and_Critique/
│  ├─ 03_PACT_Analysis_and_User_Scenario/
│  ├─ 04_Application_Design_and_HCI_Principles/
│  ├─ 05_App_Design_Screens/      the 15 Figma screens, 01.png – 15.png
│  └─ 06_Project_Report_Phase_I/  report (.docx + .pdf)
└─ 03_Course_Materials/
   ├─ 01_Labs/                    Lab 1 – Lab 8 (slides, notebooks, code)
   ├─ 02_Lab_Tasks/               Task 1 – Task 3
   └─ 03_Lectures/                lecture PDFs (PACT, scenarios, Norman, thinking aloud…)
```

## Setup (Windows)

**Nothing to install:** `01_Application/05_python-env/` is a complete Python 3.10 with every library already
installed (packed with conda-pack). Copy the whole `2_nova-app` folder to any Windows 10/11 laptop.

**Rebuild `05_python-env/` (only if it is missing)**, in Anaconda Prompt:

```
conda create -n hci python=3.10 -y
conda activate hci
pip install -r 01_Application/requirements.txt conda-pack
pip install --no-deps -r 01_Application/requirements-face.txt
conda-pack -n hci -o nova-env.zip --format zip
```

Unzip `nova-env.zip` into `01_Application/05_python-env/`, then run `01_Application\05_python-env\Scripts\conda-unpack.exe` once.

## Run

Double-click **`START_NOVA.bat`**. It starts the hub, the gesture service and the Bluetooth
service, and opens http://localhost:8000. Close the window to stop everything.
`START_NOVA.bat --preview` shows the camera with the skeleton drawn on it (nothing is recorded);
`START_NOVA.bat --camera 1` uses another camera.

Session flow:
1. Choose **girl, boy or neutral** (point and pinch), then **With my phone** or **With my face**. With the phone, **Welcome**: the camera is already on. Open your phone's Bluetooth settings and keep that page open so it is
   visible, point at it in the list of nearby devices, and pinch. It is saved to
   `01_Application/04_data/users.json`; next time a registered phone signs you in automatically.
2. **01B Bluetooth sign-in**, then **01C Session ready**.
3. Hold an open palm to enter the store.

No phone available? Press **S** on the Welcome screen to sign in as a guest.

## Gesture dataset (record it with your own hand, as in Lab 5)

The DollarPy templates for the swipes and the circle come from samples you record yourself.
Close NOVA first (the camera can only be used by one program), then double-click
**`RECORD_GESTURES.bat`**:

1. Press **1–9** to choose the gesture: 1 swipe right, 2 swipe left, 3 swipe up, 4 swipe down, 5 circle,
   6 fist, 7 pinch, 8 point up, 9 point at the camera (6–9 are used to check the hand shapes).
2. Hold an open palm still for a second. When the red **RECORDING** text appears, make the movement once,
   then lower your hand and raise it again for the next clip. After 5 clips the recorder moves on to the
   next gesture by itself. The 3.5-second video is saved as `01_Application/04_data/gesture_dataset/<gesture>/sample_NN.mp4`. A clip with no clear
   movement, or a swipe in the wrong direction, is not saved. **U** deletes the last clip.
3. Record about 5 samples of each, then press **Q**. The recorder trains and tests the dataset
   (each sample is tested against all the others) and prints the accuracy and the time taken to
   classify. Run `RECORD_GESTURES.bat --evaluate` to test again without recording.

NOVA reads the dataset every time the camera starts. The hand points read from the videos are kept in
`04_data/gesture_points_cache.npz` so starting stays fast; it is safe to delete. A shape with no samples falls back to a
template drawn in code.

## Teach NOVA your products

Close NOVA and double-click **`TEACH_PRODUCTS.bat`** to record two short videos of each product (and two of
"nothing"). They are saved in `01_Application/04_data/product_dataset/`, and `product_learner.py` learns from them.
On the Camera page the hand does nothing until it shows an open palm, so holding a product is safe.

## Face ID and expressions

1. Sign in once with your phone. On **Session ready**, point at **Save my face for next time** and pinch, then look at the
   camera for a second. Only 128 numbers that describe your face are saved in `01_Application/04_data/faces.json`, never a picture.
2. Next time, choose **With my face** and look at the camera: three matches in a row sign you in. Face ID runs only on
   that screen and expressions only on product pages, because they slow hand tracking down.
3. While you shop, the header shows how you look (happy, unsure, neutral). On a product page a smile lights up
   **Add to cart** and a frown offers two other products. The context service remembers both and moves the products
   on Home. An expression never selects or buys anything; only a pinch does.

## Gestures

| Gesture | How it is recognized | Action |
|---|---|---|
| Open palm + swipe left/right/up/down | MediaPipe hand shape + DollarPy (line) | Move focus |
| Open palm + circle | DollarPy (circle) | Go to Home |
| Point | MediaPipe hand shape | Highlight the item under your fingertip |
| Pinch (thumb + index) | Distance between landmarks 4 and 8 | Select / confirm the highlighted item |
| Closed fist (hold) | MediaPipe hand shape | Back / cancel |

Mouse and keyboard also work: arrow keys, Enter, Esc.

Highlighting never selects, and camera detection never selects. Only a pinch confirms. On
"Show me a product", the camera finds the kind of product. On a product page, pinch the 3D model and drag to turn it,
twist your hand to roll it, and open your fingers to let go. With the mouse: drag, Shift + drag, wheel.

## Messages on the hub

Each message is one JSON object per line (TCP port 5050) or per WebSocket message (port 8765).
The hub forwards every message to all other connected parts.

| type | sent by | fields |
|---|---|---|
| `hello` | any service, first message | `name` |
| `camera` | gesture | `state`: on / off / error, `message` |
| `hand` | gesture | `state`: tracked / none |
| `frame` | gesture (~15–30 per second) | `pose`, `steady` (hand is closing into a pinch), `cursor` [x, y] 0–1, `landmarks` (21 × [x, y]) |
| `gesture` | gesture | `name`: pinch, fist, swipe_left/right/up/down, circle, unrecognized, plus `score` |
| `scan` | gesture, while the product camera is open | `boxes` [{label, cat, score, box}], `cat`, `image` (JPEG, base64) or `error` |
| `bt_scan` | bluetooth | `devices` [{name, address, rssi, kind, userId}], `registered` |
| `user` | bluetooth (or the interface's guest sign-in) | `state`: signed_in, `userId`, `name`, `device` |
| `activity` | interface | `what`: viewed / bought (`products`), or style (`style`) |
| `context` | context | `greeting`, `order` (product IDs), `reasons` {id: text}, `pairs` {id: [ids]} |
| `face` | gesture (face watcher), when the expression changes | `mood`: happy / unhappy / neutral |
| `face_id` | gesture (face watcher) | `state`: saved / failed, `name` or `message` |
| `command` | interface | `cmd`: camera_start, camera_stop, scan_start, scan_stop, bt_scan, bt_choose (`address`, `name`), bt_auto (`on`), face_mode (`id`, `mood`), face_enroll |

### Adding a service (for example, context-aware content)

```python
from bus import BusClient
bus = BusClient("context", on_message=lambda m: print(m))  # receives every hub message
bus.start()
bus.send({"type": "context", "content": "..."})            # forwarded to the interface
```

## Tests

```
01_Application\05_python-env\python.exe 01_Application\02_services\gestures.py     # self-test of the hand-shape and DollarPy logic
01_Application\05_python-env\python.exe 01_Application\02_services\context_service.py --test     # self-test of the context rules
01_Application\05_python-env\python.exe 01_Application\02_services\face_watcher.py     # self-test of the expression and face-matching logic
```
