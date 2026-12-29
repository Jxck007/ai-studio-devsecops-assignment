"""Minimal Alertmanager webhook receiver: logs each notification as one JSON line and keeps
the last 50 in memory (GET / shows them)."""
import json
import time
from collections import deque
from http.server import BaseHTTPRequestHandler, HTTPServer

recent = deque(maxlen=50)


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        try:
            data = json.loads(body)
        except ValueError:
            data = {}
        for a in data.get("alerts", []):
            entry = {
                "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                "service": "alert-receiver",
                "status": a.get("status"),
                "alertname": a.get("labels", {}).get("alertname"),
                "severity": a.get("labels", {}).get("severity"),
                "summary": a.get("annotations", {}).get("summary"),
                "startsAt": a.get("startsAt"),
            }
            recent.appendleft(entry)
            print(json.dumps(entry), flush=True)
        self.send_response(200)
        self.end_headers()

    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps(list(recent), indent=2).encode())

    def log_message(self, *args):
        pass


HTTPServer(("0.0.0.0", 9000), Handler).serve_forever()
