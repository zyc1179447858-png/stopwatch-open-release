#!/usr/bin/env python3
"""The smallest gateway side for pictures on the StopWatch (1.2.37). Serves
the newest frame in a folder at GET /sw/photo/latest:

    200  the frame (tools/sw_photo_frame.py), Content-Length 434312, and it
         is then gone from the folder (each picture shows once)
    204  none waiting
    401  wrong or no X-StopWatch-Key

    SW_PHOTO_KEY=... SW_PHOTO_DIR=/var/lib/sw_photo tools/sw_photo_gateway_min.py --port 8099

The key is the watch's lights-gateway key (SWPROV HA); it is read from the
environment, never a file in the repo. Getting the picture out of Muse and
into SW_PHOTO_DIR is the part that needs Muse's side: an attachment URL the
gateway may fetch, or a hook that hands it the file. Run sw_photo_frame.py
on it and drop the .rgb565 here. LAN only: put it behind the existing
gateway, never on the internet.
"""
import argparse, hmac, os, pathlib, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

BYTES = 466 * 466 * 2
LOCK = threading.Lock()


def take_latest(folder):
    with LOCK:
        frames = sorted(pathlib.Path(folder).glob("*.rgb565"), key=lambda p: p.stat().st_mtime)
        while frames:
            p = frames.pop()
            data = p.read_bytes()
            p.unlink(missing_ok=True)
            if len(data) == BYTES:
                return data
        return None


def handler(key, folder):
    class H(BaseHTTPRequestHandler):
        def do_GET(self):
            given = self.headers.get("X-StopWatch-Key", "")
            if not key or not hmac.compare_digest(given.encode(), key.encode()):
                self.send_response(401); self.send_header("Content-Length", "0"); self.end_headers(); return
            if self.path != "/sw/photo/latest":
                self.send_response(404); self.send_header("Content-Length", "0"); self.end_headers(); return
            data = take_latest(folder)
            if data is None:
                self.send_response(204); self.send_header("Content-Length", "0"); self.end_headers(); return
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, fmt, *args):   # no key, no path query, no picture in the log
            pass
    return H


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    a.add_argument("--port", type=int, default=8099)
    a.add_argument("--bind", default="0.0.0.0")
    o = a.parse_args()
    key, folder = os.environ.get("SW_PHOTO_KEY", ""), os.environ.get("SW_PHOTO_DIR", "")
    if not key or not folder:
        raise SystemExit("set SW_PHOTO_KEY and SW_PHOTO_DIR")
    ThreadingHTTPServer((o.bind, o.port), handler(key, folder)).serve_forever()
