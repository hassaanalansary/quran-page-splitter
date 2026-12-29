"""A PDF that can never be drawn, however often it is tried."""

from __future__ import annotations


class UnusablePdfError(Exception):
    """``code`` says why. The site turns it into a message in the user's language."""

    WRONG_FILE = "wrong_file"
    NOT_A_PDF = "not_a_pdf"
    NEEDS_PASSWORD = "needs_password"
    NO_PAGES = "no_pages"

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code
