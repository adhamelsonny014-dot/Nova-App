# NOVA · Smart Electronics Store

A desktop web store you control with **hand gestures in front of a webcam**: no mouse, no touch.
University HCI course project (Fall 2026).

![NOVA design](2_nova-app/02_Documentation/05_App_Design_Screens/01.png)
*Figma design of the home screen. The running app uses a simpler version of these screens.*

## What it does

- **Hand gestures** (MediaPipe + DollarPy): point to highlight, pinch to select, open palm to move, closed fist to go back.
  Only a pinch ever confirms anything.
- **Sign in with your phone** over Bluetooth, or **with your face** (face_recognition, as in Lab 6).
- **Reads your expression** (MediaPipe Face Landmarker): a smile lights up "Add to cart", a frown suggests other products.
- **Finds products with the camera** (YOLOv8): hold up a phone, mouse or watch and NOVA shows matching products.
- **Context-aware content**: who you are, what you opened or liked, the time of day and your chosen style decide
  what the store shows first.
- **3D products** you can turn with your hand, and girl / boy / neutral styles.
- All parts are separate Python services that talk through a **socket hub** to the browser.

## Repository layout

```
├─ 2_nova-app/                 the project
│  ├─ START_NOVA.bat           run the store
│  ├─ RECORD_GESTURES.bat      record the hand-gesture dataset (Lab 5)
│  ├─ TEACH_PRODUCTS.bat       teach NOVA your own products
│  ├─ README.md                full technical guide: rubric map, gestures, hub messages, tests
│  ├─ TEAM_GUIDE.md            Phase II work split between teammates
│  ├─ 01_Application/          interface, services, tools, data and models
│  ├─ 02_Documentation/        requirements, survey, PACT, design, Phase I report
│  └─ 03_Course_Materials/     labs, lab tasks, lectures
└─ 4_Backups/                  old copies and original downloads (not needed to run anything)
```

**Read [`2_nova-app/README.md`](2_nova-app/README.md) next.** It has the details.

## Getting started (Windows 10/11)

The bundled Python environment (`01_Application/05_python-env/`) is **not in this repository**: it is 650 MB.
Build it once with [Anaconda or Miniconda](https://docs.conda.io/en/latest/miniconda.html):

```
git clone https://github.com/adhamelsonny014-dot/Nova-App.git
cd Nova-App/2_nova-app
conda create -n hci python=3.10 -y
conda activate hci
pip install -r 01_Application/requirements.txt conda-pack
pip install --no-deps -r 01_Application/requirements-face.txt
conda-pack -n hci -o nova-env.zip --format zip
```

Unzip `nova-env.zip` into `01_Application/05_python-env/`, run `01_Application\05_python-env\Scripts\conda-unpack.exe`
once, then double-click **`START_NOVA.bat`**. It opens http://localhost:8000.

You need a webcam. Bluetooth is optional: press **S** on the Welcome screen to sign in as a guest.

`4_Backups/Labs (copy).rar` is stored with [Git LFS](https://git-lfs.com) (it is over GitHub's 100 MB limit).
Git for Windows includes Git LFS.

## Privacy

Face pictures are never saved: only a 128-number face description, in `04_data/faces.json`.
That file, the registered phones (`users.json`) and the shopping history (`context.json`) stay on the laptop and
are kept out of git by `2_nova-app/.gitignore`. Please never commit them.

## Tests

```
01_Application\05_python-env\python.exe 01_Application\02_services\gestures.py
01_Application\05_python-env\python.exe 01_Application\02_services\context_service.py --test
01_Application\05_python-env\python.exe 01_Application\02_services\face_watcher.py
```

Run them from `2_nova-app/`. Each one prints "... self-test passed".
