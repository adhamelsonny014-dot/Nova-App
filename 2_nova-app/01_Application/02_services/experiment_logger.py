"""Experiment logger: saves the results of the user tests (Phase II: record experiments with 10 users).

The page runs the test (experiment mode, keys X / N / F / K, see 02_Documentation/07_Experiments) and sends one
`exp_task` message per task with its result, time and gesture counts. This service appends each one to
04_data/experiments/results.csv (open it in Excel and paste it into the results sheet) and to <participant>.jsonl,
then answers `exp_saved` so the facilitator sees that the row is on disk.

Only participant codes (P01, P02, ...) are stored, never names. The folder is kept out of git.

Usage: python experiment_logger.py          run the service
       python experiment_logger.py --test   self-test
"""
import csv
import json
import re
import sys
import threading
import time

from bus import BusClient
from paths import DATA

FOLDER = DATA / "experiments"
FIELDS = ["participant", "session", "task_no", "task", "result", "seconds", "errors", "gestures", "pinches",
          "pinch_nothing", "fists", "swipes", "circles", "unrecognized", "signin", "gaze_error", "ended_at"]
RESULTS = ("success", "failed", "skipped", "timeout")
CODE = re.compile(r"^P\d{2,3}$")  # participant codes only: a name can never end up in the file


def clean(msg):
    """The CSV row for an exp_task message, or None if it is not a valid one."""
    row = {k: msg.get(k, "") for k in FIELDS}
    if not CODE.match(str(row["participant"])) or row["result"] not in RESULTS:
        return None
    for k, v in row.items():
        if isinstance(v, str) and v[:1] in ("=", "+", "-", "@"):
            row[k] = "'" + v  # a spreadsheet must not run a cell as a formula
    return row


class ExperimentLogger:
    def __init__(self, folder=FOLDER, bus=None):
        self.folder = folder
        self.bus = bus or BusClient("experiment", on_message=self.on_message)
        self._lock = threading.Lock()
        self._saved = set()  # message ids already on disk: a resent message is only answered again

    def on_message(self, msg):
        kind = msg.get("type")
        if kind not in ("exp_start", "exp_task", "exp_end"):
            return
        answer = {"type": "exp_saved", "id": msg.get("id")}
        if not CODE.match(str(msg.get("participant", ""))):
            return self.bus.send({**answer, "ok": False, "error": "participant code must be like P01"})
        row = clean(msg) if kind == "exp_task" else None
        if kind == "exp_task" and row is None:
            return self.bus.send({**answer, "ok": False, "error": "not a valid task result"})
        if msg.get("id") and msg["id"] in self._saved:
            return self.bus.send({**answer, "ok": True})
        try:
            with self._lock:
                self.folder.mkdir(parents=True, exist_ok=True)
                with open(self.folder / f"{msg['participant']}.jsonl", "a", encoding="utf-8") as f:
                    f.write(json.dumps({**msg, "saved_at": time.strftime("%Y-%m-%d %H:%M:%S")}) + "\n")
                if row:
                    path = self.folder / "results.csv"
                    new = not path.exists()
                    with open(path, "a", newline="", encoding="utf-8-sig") as f:  # utf-8-sig: Excel reads it right
                        writer = csv.DictWriter(f, FIELDS)
                        if new:
                            writer.writeheader()
                        writer.writerow(row)
        except OSError as exc:
            print(f"[experiment] could not save: {exc}")
            return self.bus.send({**answer, "ok": False, "error": str(exc)[:200]})
        if msg.get("id"):
            self._saved.add(msg["id"])
        print(f"[experiment] {msg['participant']} {kind} {msg.get('task', '')} {msg.get('result', '')}".rstrip())
        self.bus.send({**answer, "ok": True})

    def run(self):
        self.bus.start()
        while True:
            time.sleep(3600)


def _self_test():
    import tempfile
    from pathlib import Path
    sent = []
    with tempfile.TemporaryDirectory() as tmp:
        log = ExperimentLogger(Path(tmp), bus=type("Bus", (), {"send": lambda self, m: sent.append(m)})())
        task = {"type": "exp_task", "participant": "P01", "session": "s1", "task_no": 1, "task": "T1 Sign in",
                "result": "success", "seconds": 12.4, "errors": 1, "gestures": 5, "signin": "=HYPERLINK(1)"}
        log.on_message({"type": "exp_start", "participant": "P01", "session": "s1"})
        log.on_message(task)
        log.on_message({**task, "task_no": 2, "task": "T2 Open the headphones", "result": "timeout", "id": "P01-s1-2"})
        log.on_message({**task, "task_no": 2, "task": "T2 Open the headphones", "result": "timeout", "id": "P01-s1-2"})  # sent again
        log.on_message({**task, "participant": "Adham"})        # a name: refused
        log.on_message({**task, "result": "great"})             # not a result: refused
        log.on_message({"type": "frame"})                       # not for this service: ignored
        rows = list(csv.DictReader(open(Path(tmp) / "results.csv", encoding="utf-8-sig")))
        assert [r["task"] for r in rows] == ["T1 Sign in", "T2 Open the headphones"] and rows[1]["result"] == "timeout"
        assert rows[0]["signin"] == "'=HYPERLINK(1)" and rows[0]["seconds"] == "12.4"
        assert len((Path(tmp) / "P01.jsonl").read_text(encoding="utf-8").splitlines()) == 3  # the repeat is not saved twice
        assert not (Path(tmp) / "Adham.jsonl").exists()
        assert [m["ok"] for m in sent] == [True, True, True, True, False, False] and sent[3]["id"] == "P01-s1-2"
    print("experiment self-test passed")


if __name__ == "__main__":
    if "--test" in sys.argv:
        _self_test()
    else:
        try:
            ExperimentLogger().run()
        except KeyboardInterrupt:
            pass
