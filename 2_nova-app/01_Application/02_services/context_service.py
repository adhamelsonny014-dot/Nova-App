"""Context service: decides what the store shows, from what it knows about the situation.

  who        the user ID from the Bluetooth sign-in, and what that person viewed and bought before
  what       the product the camera saw in the last few minutes
  when       morning, afternoon, evening or night
  style      girl / boy / neutral, chosen at the start

It listens on the hub and answers with a `context` message: a greeting, the products in the best order, a
reason for each of the first ones and the user's history. History is kept on this computer in 04_data/context.json
(not for guests). The user manages it on the "My history" page (CRUD):
  create   activity viewed / bought / liked / disliked / looked adds a product
  read     every context message carries `history`
  update   liked <-> disliked moves a product; opening it again moves it to the newest place
  delete   activity forget removes products from every list; forget_all empties the history

Usage: python context_service.py          run the service
       python context_service.py --test   self-test
"""
import json
import sys
import threading
import time

from bus import BusClient
from paths import DATA

HISTORY = DATA / "context.json"
LISTS = ("viewed", "bought", "liked", "disliked", "looked")
PRODUCTS = ["phone", "laptop", "mouse", "watch", "tv", "headphones", "charger", "cable"]
NAMES = {"phone": "phone", "laptop": "laptop", "mouse": "mouse", "watch": "watch", "tv": "TV",
         "headphones": "headphones", "charger": "charger", "cable": "cable"}
PAIRS = {"phone": ["charger", "cable", "headphones"], "laptop": ["mouse", "headphones", "charger"],
         "mouse": ["laptop", "headphones"], "watch": ["phone", "charger"], "tv": ["headphones", "cable"],
         "headphones": ["phone", "charger"], "charger": ["cable", "phone"], "cable": ["charger", "phone"]}
TIMES = {  # name: (greeting, products, reason)
    "morning": ("Good morning", ["watch", "laptop"], "Start your day"),
    "afternoon": ("Good afternoon", ["laptop", "mouse"], "For work and study"),
    "evening": ("Good evening", ["tv", "headphones"], "Relax tonight"),
    "night": ("Hello, night owl", ["charger", "cable"], "Charge while you sleep"),
}
STYLES = {"girls": ["watch", "headphones"], "boys": ["mouse", "laptop"]}
SEEN_FOR = 300  # seconds the camera's find still counts
SHOW = 4        # products that get a reason


def part_of_day(hour):
    return "morning" if 5 <= hour < 12 else "afternoon" if 12 <= hour < 17 else "evening" if 17 <= hour < 22 else "night"


def person(name):
    """The name to greet, or '' when the phone is only called after its model."""
    name = (name or "").strip()
    model = any(w in name.lower() for w in ("phone", "galaxy", "redmi", "pixel", "guest", "controller", "oppo", "huawei"))
    return "" if model else name


def decide(user=None, history=None, seen=None, hour=12, style=None):
    """The content for one situation. history: {"visits", "viewed": [...], "bought": [...]}, newest last."""
    history = history or {}
    viewed, bought = history.get("viewed", []), history.get("bought", [])
    score, reason = {p: 0.0 for p in PRODUCTS}, {}

    def add(product, points, why):
        score[product] += points
        if points > reason.get(product, (0,))[0]:
            reason[product] = (points, why)

    if seen:
        for i, p in enumerate(PAIRS[seen]):
            add(p, 20 - 6 * i, f"Goes with the {NAMES[seen]} you showed me")
        score[seen] -= 10  # you already have it
    if bought:
        for i, p in enumerate(PAIRS[bought[-1]]):
            add(p, 12 - 4 * i, f"Goes with your {NAMES[bought[-1]]}")
    for i, p in enumerate(reversed(viewed[-3:])):
        if p not in bought:
            add(p, 7 - i, "You opened this before")
    for p in history.get("liked", []):  # the face watcher saw a smile on this product's page
        add(p, 8, "You smiled at this")
    for p in history.get("looked", []):  # the gaze tracker saw the user look at it on Home for 2 seconds
        add(p, 5, "You looked at this")
    for p in history.get("disliked", []):
        score[p] -= 8
    greeting, products, why = TIMES[part_of_day(hour)]
    for i, p in enumerate(products):
        add(p, 4 - i, why)
    for p in STYLES.get(style, []):
        add(p, 2, "Matches your style")
    for p in set(bought):
        score[p] -= 15

    order = sorted(PRODUCTS, key=lambda p: -score[p])  # equal scores keep the catalogue order
    if history.get("visits", 0) > 1:
        greeting = "Welcome back"
    name = person((user or {}).get("name"))
    return {"type": "context", "greeting": f"{greeting}, {name}!" if name else f"{greeting}!", "order": order,
            "reasons": {p: reason[p][1] for p in order[:SHOW] if p in reason and score[p] > 0}, "pairs": PAIRS}


class ContextService:
    def __init__(self, bus=None):
        self.bus = bus or BusClient("context", on_message=self.on_message)
        self.user, self.style = None, None
        self.seen, self.seen_at = None, 0.0
        self.guest = {}
        self._last = None
        self._lock = threading.RLock()
        try:
            self.saved = json.loads(HISTORY.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.saved = {}

    def history(self):
        known = self.user and self.user.get("userId") != "GUEST"
        book = self.saved.setdefault(self.user["userId"], {}) if known else self.guest
        book.setdefault("visits", 0)
        for key in LISTS:
            book.setdefault(key, [])
        return book

    def save(self):
        HISTORY.write_text(json.dumps(self.saved, indent=2), encoding="utf-8")

    def on_message(self, msg):
        with self._lock:
            kind = msg.get("type")
            if kind == "user" and msg.get("state") == "signed_in":
                if not self.user or self.user.get("userId") != msg.get("userId"):
                    self.user, self.guest = msg, {}
                    self.history()["visits"] += 1
                    self.save()
            elif kind == "scan":
                if msg.get("cat") not in PAIRS:
                    return
                self.seen, self.seen_at = msg["cat"], time.monotonic()
            elif kind == "activity":
                self.activity(msg)
            else:
                return
            self.publish()

    def activity(self, msg):
        what, products = msg.get("what"), [p for p in msg.get("products", []) if p in PAIRS]
        if what == "style":
            self.style = msg.get("style")
        elif what in LISTS:
            book = self.history()
            opposite = {"liked": "disliked", "disliked": "liked"}.get(what)
            for p in products:
                book[what] = ([x for x in book[what] if x != p] + [p])[-10:]
                if opposite:
                    book[opposite] = [x for x in book[opposite] if x != p]
            self.save()
        elif what in ("forget", "forget_all"):
            book = self.history()
            for key in LISTS:
                book[key] = [] if what == "forget_all" else [x for x in book[key] if x not in products]
            self.save()

    def publish(self):
        """Send the content if the situation changed it."""
        with self._lock:
            if self.seen and time.monotonic() - self.seen_at > SEEN_FOR:
                self.seen = None
            book = self.history()
            content = decide(self.user, book, self.seen, time.localtime().tm_hour, self.style)
            content["history"] = {key: book[key] for key in LISTS}
            if content != self._last and self.bus.send(content) is not False:
                self._last = content

    def run(self):
        self.bus.start()
        while True:
            time.sleep(5)  # the time of day moves on by itself
            self.publish()


def _self_test():
    first = lambda **k: decide(**k)["order"][0]
    assert first(hour=8) == "watch" and first(hour=14) == "laptop" and first(hour=19) == "tv" and first(hour=1) == "charger"
    assert decide(hour=8, style="boys")["order"] != decide(hour=8, style="girls")["order"]
    got = decide(user={"name": "Sara"}, seen="phone", hour=19)
    assert got["order"][:2] == ["charger", "cable"] and got["reasons"]["charger"] == "Goes with the phone you showed me"
    assert got["greeting"] == "Good evening, Sara!" and decide(user={"name": "iPhone"}, hour=9)["greeting"] == "Good morning!"
    back = decide(user={"name": "Sara"}, history={"visits": 2, "viewed": ["watch"], "bought": ["laptop"]}, hour=19)
    assert back["greeting"] == "Welcome back, Sara!" and back["order"][0] == "mouse" and back["order"][-1] == "laptop"
    assert back["reasons"]["mouse"] == "Goes with your laptop"
    face = decide(history={"liked": ["tv"], "disliked": ["watch"]}, hour=8)  # morning would put the watch first
    assert face["order"][0] == "tv" and face["reasons"]["tv"] == "You smiled at this" and face["order"][-1] == "watch"
    svc = ContextService(bus=type("Bus", (), {"send": lambda self, m: True})())
    svc.save = lambda: None
    svc.on_message({"type": "user", "state": "signed_in", "userId": "GUEST", "name": "Guest"})
    svc.on_message({"type": "activity", "what": "liked", "products": ["tv"]})
    svc.on_message({"type": "activity", "what": "disliked", "products": ["tv"]})
    assert svc.history()["disliked"] == ["tv"] and svc.history()["liked"] == []
    sent = []
    svc.bus = type("Bus", (), {"send": lambda self, m: sent.append(m)})()
    for what, products in (("viewed", ["tv", "watch"]), ("bought", ["tv"]), ("forget", ["tv", "nonsense"])):
        svc.on_message({"type": "activity", "what": what, "products": products})
    assert all("tv" not in svc.history()[k] for k in LISTS) and svc.history()["viewed"] == ["watch"]
    assert sent[-1]["history"]["viewed"] == ["watch"] and sent[-1]["history"]["bought"] == []
    svc.on_message({"type": "activity", "what": "forget_all"})
    assert all(svc.history()[k] == [] for k in LISTS) and sent[-1]["history"]["viewed"] == []
    for seen in (None, *PRODUCTS):
        assert sorted(decide(seen=seen)["order"]) == sorted(PRODUCTS)
    print("context self-test passed")


if __name__ == "__main__":
    if "--test" in sys.argv:
        _self_test()
    else:
        try:
            ContextService().run()
        except KeyboardInterrupt:
            pass
