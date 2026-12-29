"""``python -m page_drawer``: draw the pages of the PDF that the environment names."""

from __future__ import annotations

import logging
import os
import signal

from page_drawer.drawing import draw_pages_of_pdf
from page_drawer.reports import DrawingNoLongerWantedError, report_unusable_pdf
from page_drawer.task import read_task_from_environment
from page_drawer.unusable_pdf import UnusablePdfError

logger = logging.getLogger(__name__)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    # Cloudflare sends SIGTERM 15 minutes before it takes a machine back. That is longer
    # than a whole mushaf takes, so the drawing simply goes on.
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
    task = read_task_from_environment(os.environ)
    try:
        draw_pages_of_pdf(task)
    except DrawingNoLongerWantedError:
        logger.info("Nobody wants these images from here any more. Stopped.")
    except UnusablePdfError as error:
        logger.error("This PDF cannot be drawn: %s", error.code)
        report_unusable_pdf(task.report_url, error.code)


if __name__ == "__main__":
    main()
