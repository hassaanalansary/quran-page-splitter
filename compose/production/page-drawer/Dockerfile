# Draws the pages of one PDF, then ends (backend/page_drawer). No Django, no OpenCV and no
# database: one Python package, so a container of it starts quickly.

FROM docker.io/python:3.13.13-slim-bookworm AS python-build-stage

# uv, pinned by number, copied out of its own image.
COPY --from=ghcr.io/astral-sh/uv:0.11.32 /uv /bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=0

WORKDIR /app
# The backend's own lock file, so a page is drawn by the PyMuPDF version that Django has.
RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,source=backend/uv.lock,target=uv.lock \
    --mount=type=bind,source=backend/pyproject.toml,target=pyproject.toml \
    uv sync --locked --no-install-project --only-group page-drawer


FROM docker.io/python:3.13.13-slim-bookworm AS python-run-stage

WORKDIR /app
RUN addgroup --system drawer && adduser --system --ingroup drawer drawer

COPY --from=python-build-stage /app/.venv /app/.venv
# From the backend, only what the program imports.
COPY ./backend/core/__init__.py ./backend/core/pdf.py /app/core/
COPY ./backend/page_drawer/*.py /app/page_drawer/

ENV PATH="/app/.venv/bin:$PATH" PYTHONUNBUFFERED=1

# Fail the build, not the first PDF, if a module or a system library is missing.
RUN python -c "import page_drawer.__main__"

USER drawer
CMD ["python", "-m", "page_drawer"]
