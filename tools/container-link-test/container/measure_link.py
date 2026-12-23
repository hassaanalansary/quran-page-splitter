"""Holds two connections to the droplet's database for HOURS, and serves a report on :8080.

``busy``   a query every 5 seconds, like a job that saves its progress.
``quiet``  a query every 3 minutes, like a page whose image work takes long. Something on the
           road may close a connection that says nothing.
"""

from __future__ import annotations

import json
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from held_connection import HeldConnection

MINUTES_BETWEEN_LOG_LINES = 10
#: A page's work is lost when its connection drops, so a job survives a quick reconnect only.
MAX_SECONDS_TO_RECONNECT = 60


class LinkMeasurement:
    def __init__(self, hours: float) -> None:
        self.hours = hours
        self.started = time.monotonic()
        self.stop = threading.Event()
        self.connections = {
            "busy": HeldConnection(seconds_between_queries=5),
            "quiet": HeldConnection(seconds_between_queries=180),
        }

    def hold_connections(self) -> None:
        threads = [
            threading.Thread(target=connection.hold_until, args=(self.stop, self.started))
            for connection in self.connections.values()
        ]
        for thread in threads:
            thread.start()
        ends = self.started + self.hours * 3600
        while (left := ends - time.monotonic()) > 0:
            time.sleep(min(left, MINUTES_BETWEEN_LOG_LINES * 60))
            print(json.dumps(self.describe()), flush=True)
        self.stop.set()
        for thread in threads:
            thread.join()
        print("final: " + json.dumps(self.describe()), flush=True)

    def describe(self) -> dict:
        return {
            "verdict": self.judge(),
            "link": os.environ.get("LINK", ""),
            "minutes_up": round((time.monotonic() - self.started) / 60, 1),
            "minutes_asked": round(self.hours * 60, 1),
            **{name: connection.describe() for name, connection in self.connections.items()},
        }

    def judge(self) -> str:
        """``pass``: every drop was repaired by connecting again, and soon enough."""
        for connection in self.connections.values():
            for drop in connection.drops:
                if drop.seconds_to_reconnect is not None and drop.seconds_to_reconnect > MAX_SECONDS_TO_RECONNECT:
                    return "fail"
        if not self.stop.is_set():
            return "running"
        return "pass" if all(connection.connected for connection in self.connections.values()) else "fail"


def serve_report(measurement: LinkMeasurement) -> None:
    class ReportHandler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            body = json.dumps(measurement.describe()).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format: str, *args: object) -> None:
            """Nothing: the log is for the drops."""

    ThreadingHTTPServer(("0.0.0.0", int(os.environ.get("REPORT_PORT", "8080"))), ReportHandler).serve_forever()


if __name__ == "__main__":
    measurement = LinkMeasurement(hours=float(os.environ["HOURS"]))
    # The report stays up after the test, until /stop or the container's 6-hour limit.
    threading.Thread(target=serve_report, args=(measurement,)).start()
    measurement.hold_connections()
