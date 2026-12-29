"""A PDF's way from the browser to R2, without passing through this server.

A scan is some 150 MB. Sent through Django, it keeps a worker busy for as long as the
visitor's line takes, and everyone else feels it. Here Django only answers short questions::

    browser                               Django                           R2
      │  sha256 of the file (its name)       │                              │
      │── "this file, this big?" ───────────▶│  start_upload                │
      │                                      │   already here ─▶ "stored"   │
      │◀─ a signed link for each part ───────│   else a multipart upload ──▶│
      │                                      │                              │
      │══ the parts, 10 MB each, four at a time ═══════════════════════════▶│
      │                                      │                              │
      │── "make a mushaf of it" ────────────▶│  finish_upload               │
      │                                      │   parts ─▶ one file ────────▶│
      │                                      │   copy it here, check it     │
      │◀─ the mushaf ────────────────────────│   services.mushaf            │

A part that fails is sent again alone. If the page is closed in the middle, choosing the
same file again goes on from the parts that arrived.

``start_upload``    what the browser has to send, if anything
``finish_upload``   the parts into a checked PDF
``abandoned``       PDFs that were uploaded, or half uploaded, and never became a mushaf

With ``UPLOAD_PDFS_STRAIGHT_TO_R2`` off, the answer to the first question is "form": the
browser sends the file to Django, as it did before (``services.mushaf.create_mushaf``).
"""
