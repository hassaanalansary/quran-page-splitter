"""One database connection, kept open on purpose, with a small query from time to time."""

from __future__ import annotations

import os
import socket
import statistics
import threading
import time
from dataclasses import dataclass, field

import psycopg

#: A query with no answer for this long counts as a drop. Nothing else ends such a wait: the
#: near end of the link still answers, so TCP sees nothing wrong.
SECONDS_BEFORE_A_QUERY_HANGS = 30


@dataclass
class Drop:
    minutes_into_test: float
    minutes_connection_lived: float
    query_hung: bool
    error: str
    seconds_to_reconnect: float | None = None


@dataclass
class HeldConnection:
    """Runs in a thread of its own (``hold_until``). ``describe`` may be called at any time."""

    seconds_between_queries: float
    connected: bool = False
    last_error: str = ""
    longest_life_minutes: float = 0.0
    drops: list[Drop] = field(default_factory=list)
    connect_ms: list[float] = field(default_factory=list)
    query_ms: list[float] = field(default_factory=list)

    def hold_until(self, stop: threading.Event, test_started: float) -> None:
        while not stop.is_set():
            connection = self.connect_until_it_works(stop)
            if connection is None:
                return
            opened = time.monotonic()
            if self.drops and self.drops[-1].seconds_to_reconnect is None:
                dropped_at = test_started + self.drops[-1].minutes_into_test * 60
                self.drops[-1].seconds_to_reconnect = round(opened - dropped_at, 1)
            self.query_until_it_drops(connection, stop, test_started, opened)

    def connect_until_it_works(self, stop: threading.Event) -> psycopg.Connection | None:
        while not stop.is_set():
            started = time.monotonic()
            try:
                connection = psycopg.connect(
                    host="127.0.0.1",
                    port=os.environ.get("DB_PORT", "5432"),
                    dbname=os.environ["DB_NAME"],
                    user=os.environ.get("DB_USER", "link_test"),
                    password=os.environ["DB_PASSWORD"],
                    connect_timeout=10,
                    autocommit=True,
                )
            except psycopg.Error as error:
                self.last_error = str(error).strip()
                stop.wait(1)
            else:
                self.connect_ms.append((time.monotonic() - started) * 1000)
                self.connected = True
                return connection
        return None

    def query_until_it_drops(
        self, connection: psycopg.Connection, stop: threading.Event, test_started: float, opened: float
    ) -> None:
        while True:
            hung = threading.Event()
            watchdog = threading.Timer(SECONDS_BEFORE_A_QUERY_HANGS, cut_connection, (connection, hung))
            watchdog.start()
            started = time.monotonic()
            try:
                connection.execute("SELECT 1")
            except psycopg.Error as error:
                now = time.monotonic()
                self.connected = False
                self.last_error = str(error).strip()
                self.drops.append(
                    Drop(
                        minutes_into_test=(now - test_started) / 60,
                        minutes_connection_lived=round((now - opened) / 60, 1),
                        query_hung=hung.is_set(),
                        error=self.last_error,
                    )
                )
                print(f"drop: {self.drops[-1]}", flush=True)
                connection.close()
                return
            finally:
                watchdog.cancel()
            now = time.monotonic()
            self.query_ms.append((now - started) * 1000)
            self.longest_life_minutes = max(self.longest_life_minutes, (now - opened) / 60)
            if stop.wait(self.seconds_between_queries):
                connection.close()
                return

    def describe(self) -> dict:
        return {
            "connected": self.connected,
            "last_error": self.last_error,
            "longest_life_minutes": round(self.longest_life_minutes, 1),
            "queries": len(self.query_ms),
            "query_ms": describe_times(self.query_ms),
            "connect_ms": describe_times(self.connect_ms),
            "drops": [{**vars(drop), "minutes_into_test": round(drop.minutes_into_test, 1)} for drop in self.drops],
        }


def cut_connection(connection: psycopg.Connection, hung: threading.Event) -> None:
    """Close the socket under a query that waits, so that the query fails."""
    hung.set()
    try:
        with socket.socket(fileno=os.dup(connection.fileno())) as wire:
            wire.shutdown(socket.SHUT_RDWR)
    except (OSError, psycopg.Error):
        pass  # The query ended at the same moment.


def describe_times(times_ms: list[float]) -> dict | None:
    if not times_ms:
        return None
    ordered = sorted(times_ms)
    return {
        "median": round(statistics.median(ordered), 1),
        "p95": round(ordered[int(len(ordered) * 0.95)], 1) if len(ordered) > 1 else round(ordered[0], 1),
        "max": round(ordered[-1], 1),
    }
