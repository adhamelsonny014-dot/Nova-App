"""TCP client that connects a service to the NOVA hub.

Messages are JSON objects, one per line (newline-delimited JSON). Every message a
service sends is broadcast by the hub to the web interface and to the other services.
"""
import json
import socket
import threading
import time

HUB_HOST = "127.0.0.1"
HUB_PORT = 5050


class BusClient:
    def __init__(self, name, on_message=None, host=HUB_HOST, port=HUB_PORT):
        self.name = name
        self.on_message = on_message
        self.addr = (host, port)
        self._sock = None
        self._lock = threading.Lock()

    def start(self):
        threading.Thread(target=self._run, name=f"bus-{self.name}", daemon=True).start()

    def send(self, msg):
        """Send one message to the hub. Dropped silently while the hub is unreachable."""
        data = (json.dumps(msg, separators=(",", ":")) + "\n").encode()
        with self._lock:
            if self._sock is None:
                return False
            try:
                self._sock.sendall(data)
                return True
            except OSError:
                self._close()
                return False

    def _close(self):
        if self._sock is not None:
            try:
                self._sock.close()
            except OSError:
                pass
            self._sock = None

    def _run(self):
        while True:
            try:
                sock = socket.create_connection(self.addr, timeout=3)
                sock.settimeout(None)
            except OSError:
                time.sleep(2)  # hub not up yet; retry
                continue
            with self._lock:
                self._sock = sock
            print(f"[{self.name}] connected to hub {self.addr[0]}:{self.addr[1]}")
            self.send({"type": "hello", "name": self.name})
            try:
                for line in sock.makefile("r", encoding="utf-8"):
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        msg = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    if self.on_message:
                        self.on_message(msg)
            except OSError:
                pass
            with self._lock:
                self._close()
            print(f"[{self.name}] lost hub connection, reconnecting…")
            time.sleep(1)
