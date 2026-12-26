"""A new database connection for the next step of a job.

Django closes old connections between web requests, but a job is one long call. A
container reaches the database through a tunnel, and a tunnel may drop: the next query
on that connection would then end a job that has hours behind it.
"""

from __future__ import annotations

from django.db import close_old_connections, connection


def use_fresh_database_connection() -> None:
    """Close this thread's connection, so that the next query opens a new one. A job calls
    it before each page and before its outcome: a drop between two pages is then never
    noticed. A drop in the middle of a page still is.

    Inside a transaction it does nothing. Closing the connection would throw away what
    the transaction wrote.
    """
    if not connection.in_atomic_block:
        close_old_connections()
