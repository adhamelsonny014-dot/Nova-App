"""NOVA hub: the message bus that connects every part of the project.

- TCP socket server (port 5050): Python services (gesture, Bluetooth, and any teammate
  module such as context-aware content) connect here and exchange JSON lines.
- WebSocket server (port 8765): the browser interface connects here.
- HTTP server (port 8000): serves the web interface.

Every message received from one client is forwarded to all the other clients, so any
part can react to any other part's events (publish/subscribe).
"""
import asyncio
import functools
import http.server
import json
import threading

from websockets.asyncio.server import serve

from paths import INTERFACE

TCP_PORT = 5050
WS_PORT = 8765
HTTP_PORT = 8000
WEB_DIR = INTERFACE

# The latest message of these types is replayed to clients that connect later,
# so a refreshed browser immediately knows who is signed in and whether the camera is on.
STICKY = {"user", "camera", "hand", "bt_scan", "context"}
QUIET = {"frame", "scan", "gaze", "tryon"}  # high-rate messages that are not logged


class TcpClient:
    def __init__(self, writer):
        self.writer = writer
        self.name = "tcp?"

    async def send(self, text):
        self.writer.write(text.encode() + b"\n")
        await self.writer.drain()


class WsClient:
    def __init__(self, ws):
        self.ws = ws
        self.name = "web"

    async def send(self, text):
        await self.ws.send(text)


class Hub:
    def __init__(self):
        self.clients = set()
        self.last = {}

    async def publish(self, msg, sender):
        kind = msg.get("type")
        if kind == "hello":
            sender.name = msg.get("name", sender.name)
            print(f"[hub] {sender.name} joined")
            return
        if kind in STICKY:
            self.last[kind] = msg
        if kind not in QUIET:
            print(f"[hub] {sender.name} -> {json.dumps(msg)[:160]}")
        text = json.dumps(msg, separators=(",", ":"))
        for client in list(self.clients):
            if client is sender:
                continue
            try:
                await client.send(text)
            except Exception:
                self.clients.discard(client)

    async def welcome(self, client):
        self.clients.add(client)
        for msg in self.last.values():
            await client.send(json.dumps(msg, separators=(",", ":")))

    async def handle_tcp(self, reader, writer):
        client = TcpClient(writer)
        await self.welcome(client)
        try:
            while line := await reader.readline():
                try:
                    msg = json.loads(line)
                except json.JSONDecodeError:
                    continue
                await self.publish(msg, client)
        except (ConnectionError, asyncio.IncompleteReadError):
            pass
        finally:
            self.clients.discard(client)
            print(f"[hub] {client.name} left")
            writer.close()
            if client.name == "gesture":  # the camera stops with the gesture service
                await self.publish({"type": "camera", "state": "off"}, client)
                await self.publish({"type": "hand", "state": "none"}, client)

    async def handle_ws(self, ws):
        client = WsClient(ws)
        await self.welcome(client)
        print("[hub] web interface connected")
        try:
            async for text in ws:
                try:
                    msg = json.loads(text)
                except json.JSONDecodeError:
                    continue
                await self.publish(msg, client)
        except Exception:
            pass
        finally:
            self.clients.discard(client)
            print("[hub] web interface disconnected")


def serve_web():
    class QuietHandler(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def end_headers(self):
            self.send_header("Cache-Control", "no-store")
            super().end_headers()

    handler = functools.partial(QuietHandler, directory=str(WEB_DIR))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", HTTP_PORT), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()


async def main():
    hub = Hub()
    serve_web()
    tcp = await asyncio.start_server(hub.handle_tcp, "127.0.0.1", TCP_PORT)
    async with serve(hub.handle_ws, "127.0.0.1", WS_PORT):
        print(f"[hub] services: tcp://127.0.0.1:{TCP_PORT}  web socket: ws://127.0.0.1:{WS_PORT}")
        print(f"[hub] interface: http://localhost:{HTTP_PORT}")
        async with tcp:
            await tcp.serve_forever()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
