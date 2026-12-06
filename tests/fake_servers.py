"""Tiny in-process HTTP servers that imitate the bits of Tautulli and Plex we use."""

from __future__ import annotations

import io
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlparse

from PIL import Image


def _png() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (64, 64), (200, 30, 30)).save(buf, "PNG")
    return buf.getvalue()


class _Server:
    def __init__(self, handler_cls):
        self.requests = []
        outer = self

        class H(handler_cls):
            server_ref = outer

            def log_message(self, *a):  # silence
                pass

        self.httpd = HTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.httpd.server_port}"
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *exc):
        self.httpd.shutdown()
        self.httpd.server_close()


def _send(h, payload, status=200, ctype="application/json"):
    body = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
    h.send_response(status)
    h.send_header("Content-Type", ctype)
    h.send_header("Content-Length", str(len(body)))
    h.end_headers()
    h.wfile.write(body)


HISTORY = [
    {
        "started": 1_770_000_000 + i * 600,
        "date": 1_770_000_000 + i * 600,
        "play_duration": 200,
        "title": f"Song {i % 3}",
        "parent_title": "Album",
        "grandparent_title": "Band",
        "original_title": "",
        "year": 2020,
        "rating_key": 100 + i % 3,
        "parent_rating_key": 50,
        "grandparent_rating_key": 10,
    }
    for i in range(7)
]


class TautulliHandler(BaseHTTPRequestHandler):
    header_auth = True  # False => behave like Tautulli < 2.18 (query parameter only)
    api_key = "SECRETKEY"

    def do_GET(self):
        url = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(url.query).items()}
        srv = self.server_ref
        srv.requests.append({"path": url.path, "query": q, "headers": dict(self.headers)})
        if url.path.endswith("/pms_image_proxy") or q.get("cmd") == "pms_image_proxy":
            return _send(self, _png(), ctype="image/png")
        key = self.headers.get("X-Api-Key") if self.header_auth else None
        key = key or q.get("apikey")
        if key != self.api_key:
            msg = "Invalid apikey" if key else "Parameter apikey is required"
            return _send(self, {"response": {"result": "error", "message": msg, "data": {}}}, 200)
        cmd = q.get("cmd")
        if cmd == "get_user_names":
            data = [{"friendly_name": "Local", "user_id": 0}, {"friendly_name": "Alice", "user_id": 7}]
        elif cmd == "get_history":
            start, length = int(q.get("start", 0)), int(q.get("length", 25))
            data = {"recordsFiltered": len(HISTORY), "data": HISTORY[start : start + length]}
        elif cmd == "get_metadata":
            data = {"genres": ["Synthwave", "Electronic"] if q.get("rating_key") == "10" else []}
        else:
            return _send(
                self, {"response": {"result": "error", "message": f"Unknown command {cmd}", "data": {}}}
            )
        _send(self, {"response": {"result": "success", "message": None, "data": data}})


def tautulli_server(header_auth=True):
    cls = type("T", (TautulliHandler,), {"header_auth": header_auth})
    return _Server(cls)


class PlexHandler(BaseHTTPRequestHandler):
    token = "PLEXTOKEN"

    def do_GET(self):
        url = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(url.query).items()}
        self.server_ref.requests.append({"path": url.path, "query": q, "headers": dict(self.headers)})
        if self.headers.get("X-Plex-Token") != self.token:
            return _send(self, {"error": "unauthorized"}, 401)
        if url.path == "/accounts":
            return _send(
                self, {"MediaContainer": {"Account": [{"id": 0, "name": ""}, {"id": 1, "name": "owner"}]}}
            )
        if url.path == "/status/sessions/history/all":
            items = [
                {
                    "type": "track",
                    "viewedAt": 1_770_000_000 + i * 600,
                    "title": f"Song {i % 3}",
                    "parentTitle": "Album",
                    "grandparentTitle": "Band",
                    "ratingKey": str(100 + i % 3),
                    "parentRatingKey": "50",
                    "grandparentRatingKey": "10",
                }
                for i in range(5)
            ] + [{"type": "movie", "viewedAt": 1_770_000_000, "title": "Film", "ratingKey": "9"}]
            start, size = int(q["X-Plex-Container-Start"]), int(q["X-Plex-Container-Size"])
            return _send(
                self, {"MediaContainer": {"totalSize": len(items), "Metadata": items[start : start + size]}}
            )
        if url.path.startswith("/library/metadata/"):
            keys = url.path.rsplit("/", 1)[1].split(",")
            if "666" in keys:  # a deleted item poisons the whole batch
                return _send(self, {}, 404)
            md = []
            for k in keys:
                item = {"ratingKey": k, "duration": 180_000}
                if k == "10":
                    item["Genre"] = [{"tag": "Synthwave"}, {"tag": "Electronic"}]
                md.append(item)
            return _send(self, {"MediaContainer": {"Metadata": md}})
        if url.path == "/photo/:/transcode":
            return _send(self, _png(), ctype="image/png")
        _send(self, {}, 404)


def plex_server():
    return _Server(PlexHandler)
