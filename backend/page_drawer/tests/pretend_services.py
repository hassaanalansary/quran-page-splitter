"""Stands in for R2 and Django: it has one PDF, keeps the pages it is given in a folder, and
answers the reports. For the tests, and for trying the image on a real PDF
(``just draw-pages``), where it runs as a program. Standard library only.

    python pretend_services.py <a PDF> <a folder for the pages>
"""

from __future__ import annotations

import http
import json
import sys
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

PORT_OF_THE_TRIAL = 8080


class PretendServices(ThreadingHTTPServer):
    """``GET /mushaf.pdf``, ``PUT /pages/<name>`` and ``POST /report``."""

    def __init__(self, address: tuple[str, int], pdf_path: Path, pages_folder: Path) -> None:
        super().__init__(address, PretendServicesHandler)
        self.pdf_path = pdf_path
        self.pages_folder = pages_folder
        self.reports: list[dict[str, Any]] = []
        self.pdf_is_wanted = True
        #: How many downloads of the PDF to end half way.
        self.cut_downloads = 0
        #: Statuses to answer with before anything works, one for each request.
        self.failures: deque[int] = deque()

    def list_drawn_pages(self) -> list[int]:
        return sorted(int(image.stem) for image in self.pages_folder.glob("*.png"))


class PretendServicesHandler(BaseHTTPRequestHandler):
    server: PretendServices

    def do_GET(self) -> None:
        pdf = self.server.pdf_path.read_bytes()
        if self.server.cut_downloads:
            self.server.cut_downloads -= 1
            self.send_response(http.HTTPStatus.OK)
            self.send_header("Content-Length", str(len(pdf)))
            self.end_headers()
            self.wfile.write(pdf[: len(pdf) // 2])
        else:
            self.send_answer(http.HTTPStatus.OK, pdf)

    def do_PUT(self) -> None:
        image = self.read_body()
        if not self.server.failures:
            (self.server.pages_folder / Path(self.path).name).write_bytes(image)
        self.send_answer(http.HTTPStatus.OK)

    def do_POST(self) -> None:
        report = json.loads(self.read_body())
        self.server.reports.append(report)
        if not self.server.pdf_is_wanted:
            self.send_answer(http.HTTPStatus.GONE)
        elif "page_count" in report:
            answer = {"drawn_pages": self.server.list_drawn_pages()}
            self.send_answer(http.HTTPStatus.OK, json.dumps(answer).encode())
        else:
            self.send_answer(http.HTTPStatus.NO_CONTENT)

    def read_body(self) -> bytes:
        return self.rfile.read(int(self.headers["Content-Length"]))

    def send_answer(self, status: int, body: bytes = b"") -> None:
        if self.server.failures:
            status, body = self.server.failures.popleft(), b""
        self.send_response(status)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: Any) -> None:
        """Silent: the drawing program says enough."""


if __name__ == "__main__":
    PretendServices(("", PORT_OF_THE_TRIAL), Path(sys.argv[1]), Path(sys.argv[2])).serve_forever()
