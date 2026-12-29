# SATR — Project Handoff

The developer reference: how the project is laid out, what it stores, what the API
offers and the conventions it follows. How the two engines work, step by step on a
real page, is in [ENGINES_FLOW.md](ENGINES_FLOW.md); the full data export is in
[EXPORT_FORMAT.md](EXPORT_FORMAT.md). Where this page and the code disagree, the code
and `git log` win.

---

## 1. What this is

A web tool that turns a printed **Mushaf**, uploaded as a **PDF**, into assets for
**image-based Mushaf apps**: the lines, ayat and words of every page located on the
page image, every mark typed, and each page cut into transparent line PNGs that an
app can lay out responsively. Images rather than fonts, because printed calligraphy
is context-dependent and justified in ways a text engine cannot reproduce.

In the interface the tool is called **SATR** (سَطْر).

---

## 2. Architecture

- **Backend**: Django 6 + **Django Ninja**, PostgreSQL (`DATABASE_URL`; SQLite when it
  is unset), `pymupdf` to render pages, `opencv` / `numpy` / `pillow` for the engines,
  `django-allauth` (headless) for accounts. Managed with **uv**.
- **Frontend**: React 19 + Vite 7, **TanStack Router** (file-based) + **React Query**,
  Tailwind 4, Radix / shadcn UI, sonner toasts. Managed with **npm**.
- **Serving**: one origin. In development Vite (`:5173`) proxies `/api`, `/media`,
  `/_allauth` and `/accounts` to Django (`:8000`); the target is `VITE_API_PROXY`,
  `http://localhost:8000` by default. In production (Docker, [DEPLOY.md](../DEPLOY.md))
  Traefik terminates HTTPS, nginx serves the React build and `/media` and passes the
  rest to Django under gunicorn, and WhiteNoise serves the admin's static files.
  Without Docker, Django serves the built SPA itself (`frontend/dist`, `config/spa.py`).
- **Layering**: view (Ninja schemas) → service (ORM and orchestration) → `core` (the
  engines). Views never touch the ORM; `core` never imports Django.
- **Auth**: session cookie (`django_auth`) on every router by default, with CSRF on
  unsafe methods. The reference-data routers and the gallery opt out (`auth=None`).
  The SPA drives allauth over JSON at `/_allauth/browser/v1/*`; allauth renders no
  HTML of its own (`HEADLESS_ONLY`).
- **Jobs**: long runs (line processing, a calibration page, a calibration batch, an
  export) are
  `ProcessJob` rows, polled by the browser every second. The row describes the whole
  job (`kind` names the runner, `params` holds its inputs), so a worker is handed the
  job's id and nothing else. `JOB_RUNNER` picks who runs it: `celery` (a Celery worker,
  Redis as the queue; Docker sets this), `thread` (a thread of the web process; the
  default without Docker) or `inline` (the request itself; tests and debug commands).
  A job starts `queued` and becomes `running` when a worker claims it, with one
  conditional `UPDATE`, so a job delivered twice runs once. The rules
  (`services/jobs/admission.py`): one queued or running job per mushaf (409), not
  counting exports, which only read and run beside it (`services/jobs/export_admission.py`);
  `MAX_ACTIVE_JOBS_PER_USER` (429); `MAX_QUEUED_JOBS` waiting (429). Over
  `JOB_WORKER_SLOTS` a job waits in the queue, and the API returns its
  `queue_position`; on threads, where nothing can wait, it is refused (429). A queued
  job is cancelled at once; a running one through a column it reads between pages or
  lines. A running job silent for `JOB_HEARTBEAT_TIMEOUT_SECONDS` (300), and a queued
  job nothing claimed while a slot stood free for `JOB_QUEUE_TIMEOUT_SECONDS` (600),
  are marked `interrupted`. A worker that is told to stop flags its own running jobs,
  so they stop at their next page; one that starts sends long-waiting jobs again. The
  flow is drawn in `services/jobs/__init__.py`.
  `LONG_JOB_RUNNER=container` gives detection, a calibration batch and an export a
  Cloudflare Container each, with limits of their own. The Worker that starts them is
  `jobs-worker/`. A job that no container takes goes to Celery after 30 seconds, and one
  whose container dies goes on in another. It is off until the Worker is deployed:
  [containers-migration-plan.md](containers-migration-plan.md).
- **Files live in one storage:** `backend/media/`, or an R2 bucket with `FILES_IN_R2`.
  `api/services/files` reads and writes both. Code that needs a real file (PyMuPDF) asks
  for a local copy of it.
- **A page is drawn once** from the PDF, and its image is kept beside the files
  (`KEEP_PAGE_IMAGES`, `api/services/page_images`). A new PDF is drawn in the background:
  the first ten pages, the last ten, then the rest, by the Celery worker or, with
  `PAGE_DRAWING_RUNNER=container`, by a container of its own. A page that somebody needs
  sooner is drawn at once.
- **A new PDF goes from the browser straight to R2**, in parts, with links that Django
  signs (`api/services/pdf_uploads`). Without R2 it goes through Django.
- Every meaningful change writes an `ActivityEvent`.

---

## 3. Repo layout

```
backend/
  config/      settings.py (.env via django-environ), urls.py, spa.py, logging, celery.py (the Celery app)
  accounts/    the User model (email is the identifier, no username)
  quran/       the Quran text and reference data: models, seed data, read-only views
  api/
    api.py     NinjaAPI and router registration
    models.py  mushafs, pages, lines, jobs, calibration, activity
    views/     mushafs, pages, processing, finalize, calibration, gallery, bundles (thin)
    services/  the only layer that touches the ORM (see below)
      jobs/    the job system: admission, creation, dispatch, claiming, execution, progress,
               cancellation, the queue, dead jobs, worker events; kinds/ holds each kind of job
    tasks.py   the one Celery task, run_job_task: it calls jobs.execution.execute_job
    management/commands/   see §10
    tests/
  core/        the engines, no Django
    page_detection/   the line engine: crop, sura headers, lines, aya ornaments, numbering
    word_boundary/    the word engine: ink, ornaments, alignment (span.py), library, mark check
    text/             what the Uthmani text says a word prints: PAWs, marks, pause signs
    imaging/          template matching and image helpers
    pdf.py            opens a PDF and draws its pages
  page_drawer/ a program of its own: draws every page of one PDF, over HTTP. No Django; it has
               its own small image, for Cloudflare. The Celery worker draws without it
frontend/
  src/routes/        file-based routes (see §7)
  src/components/    app/ (shell, details hub, dialogs, auth), canvas/, calibration/, ui/
  src/lib/           api/ (fetchers + React Query hooks), calibration/, review/, auth/, theme, prefs
  src/i18n/locales/  en.ts and ar.ts (every string in both)
jobs-worker/   the Cloudflare Worker that starts the containers (TypeScript, its own README)
docs/          ENGINES_FLOW.md, EXPORT_FORMAT.md, this page, plans/, CELERY_DOCKER_HANDOFF.md
compose/       the Docker images and their start scripts, local/ and production/
.envs/         the env files of the Docker stacks: .local/ (tracked), .production.example/ (templates)
docker-compose.local.yml, docker-compose.production.yml, docker-compose.page-drawer.yml, justfile, DEPLOY.md
```

The services, grouped:

| area | modules |
| --- | --- |
| mushafs and pages | `mushaf`, `editing`, `coordinates`, `line_images`, `activity` |
| line engine | `processing`, `run_logs` |
| jobs | `jobs/` (a package: one module per step of a job, see its `__init__.py`), `jobs/kinds/` (`detection`, `calibration_page`, `calibration_batch`, `library_rebuild`, `line_export`: each kind's `start_…_job` and `run_…_job`) |
| word engine | `calibration` (process / save / confirm / preview), `blob_contents` (what a blob holds: its `decided` and `reading` keys), `page_reader` (the word reader over a draft), `habit_counts`, `calibration_snapshots`, `calibration_marks` (the ink's arrangements: ∴, a sign's dots), `mark_noise`, `calibration_library`, `library_keys` (the Library view's keys, on demand), `calibration_batch`, `calibration_progress`, `word_inputs`, `word_runs` (preflight), `word_coordinates` (writes `LineWord`) |
| exports and sharing | `export` (cutting one line PNG, one page's zip, the coordinates), `data_export` (`mushaf-export/v2`), `exports/` (a package: the stored copies of a whole mushaf's two zips, one per line size and DPI, see its `__init__.py`), `bundle` (`mushaf-work/v2`), `cloning`, `gallery` |

---

## 4. Dev commands and conventions

With Docker (Linux; from the repository root, see the README):

```bash
just build && just up                      # Django, the Celery worker, Postgres 18, Redis
just manage seed_quran                     # once
just test                                  # the backend tests, in the container
just check                                 # ruff and mypy, in the container
just psql                                  # psql on the database; it also answers on localhost:5433
just redis-cli                             # Redis also answers on localhost:6380
just logs celeryworker                     # the worker's log
```

Without Docker:

```bash
# backend (from backend/)
uv sync
cp .env.dist .env                          # SECRET_KEY is required: there is no fallback
uv run python manage.py migrate
uv run python manage.py seed_quran         # reference data, the word list, the aya maps
uv run python manage.py runserver 8000     # API at /api, docs at /api/docs
uv run celery -A config worker             # only with JOB_RUNNER=celery and Redis

uv run ruff check .
uv run python -m mypy .                    # through python -m (mypy.EXE fails on the space in the path)
uv run python manage.py test --parallel 4  # ~760 tests, on the Postgres test database

# frontend (from frontend/)
npm install
npm run dev            # Vite :5173
npx tsc --noEmit
npm run lint
npm run build          # → frontend/dist
```

- **Tests** use the Postgres test database: never two runs at once, and a run that
  was killed leaves the database behind, so the next one needs `--noinput`. They run
  jobs inline (`PROCESS_JOBS_INLINE`) or on threads, never through a real Redis.
  `tblib` (in the dev group) lets `--parallel` report a failing test instead of crashing.
- **Strings**: every UI string goes in both `en.ts` and `ar.ts`. `t()` is type-checked
  against `en` only, so a key missing from `ar.ts` falls back to English silently.
- **Line endings**: the repository stores LF. `.gitattributes` keeps the files that
  containers read (start scripts, env files, compose files, the `justfile`) LF on any
  checkout, even with `core.autocrlf=true`.
- **Routes**: `routeTree.gen.ts` is generated; a `foo.index.tsx` needs a `foo.tsx`
  layout, or every `/foo` URL 404s.
- **Secrets** are in `backend/.env`, which is committed; `.env.dist` lists the keys with placeholders.
  Inside Docker, the values of `.envs/.local/` win over `backend/.env`. Production
  values live in `.envs/.production/`, on the server only.
- **Code style** applies to new and touched code. Older modules are converted when a
  task reaches them.
  - A function name says what it does to what: verb + object + qualifier
    (`mark_silent_jobs_interrupted`, `record_job_progress`).
  - No generic names: `run`, `start`, `get`, `process`, `to_dict`, `helpers`, `utils`.
  - No leading-underscore functions. A helper that only makes sense inside one function
    is inlined; any other gets a real name and a home module.
  - One module, one job. Its docstring says where it sits in the flow, and its entry
    points come first, in call order.
  - A use case is one function whose body is the list of steps.
  - No closures that hide inputs: a job runner reads its inputs from the job row.
  - Import the function you call, not a module alias.

---

## 5. Data model

`BaseModel` gives a UUID primary key and timestamps; the reference tables use integer keys.

**`quran`** (reference data, seeded by `seed_quran`)

| model | what it is |
| --- | --- |
| `CountingSystem` | a school of aya numbering (kufi, basri, dimashqi, makki, madani-first, madani-last) |
| `Qiraa` | a reading, following one counting system |
| `Rawi` | a transmitter (Hafs an Asim, ...): what a mushaf is printed in, and what the API calls `qiraa` on the wire |
| `Sura`, `SuraAyaCount` | the suras, and their aya counts per counting system |
| `Word` | one word of the Uthmani text, numbered from 1 across the Quran; nothing in it depends on a counting system |
| `Aya` | where an aya starts, in one counting system |

**`accounts`**: `User` (email, no username).

**`api`**

| model | what it is |
| --- | --- |
| `Mushaf` | `owner`, `rawi`, `name` (unique per owner), the PDF (stored once as `pdfs/<sha>.pdf`), the Quran's first and last PDF page, `thumbnail`, `visibility` (`private` / `published`) and `published_at`, `ijam_mode`, `line_png_size` (`box` / `uniform` / `tight` / `tight_uniform`), `description`, `duplicated_from` |
| `Template` | one per mushaf and type: `sura_header`, `aya_separator`, `sajda`, `rub_hizb`; an image and optional ignore rectangles. The sajda and rub' pictures are matched on every text line (`separators.split_symbols`); a hit counts only when the ink in its box is a sign of its own, so a letter head that looks like a small solid star stays text. A symbol blob the match still gets wrong, or a piece an aya ornament took with its ring (a kasra under the last word), is called text in Ink (B or M): read with the line while that decision stands, structure again once it is released. The ring itself never changes (`api/services/calibration_structure.py`) |
| `ProcessingRun` | one line-engine run: settings, page range, status, abort detail, log |
| `ProcessJob` | one background job, and all a worker needs to run it: `kind` (`detection`, `calibration`, `calibration_batch`, `library_rebuild`; `words` only for history), `params` (the runner's inputs), `state` (`queued`, `running`, then a final state), `requested_by` and `requested_at`, `run_started_at` and `claimed_by_worker`, `phase`, progress, heartbeat, cancel flag |
| `Page` | a logical page with data: its crop box, `reviewed`, `lines_finalized` (a person marked its cuts checked in Finalize), `line_padding` (the padding its lines got there; the latest three checked pages' agreeing value is put on each new page, and the edge ink erased page-wide after it), `sura_header_padding` (the same for its sura headers; with whether the latest checked pages erased their headers' edge ink, put on each new page's headers), the run that made it |
| `Line` | `line_number`, `type` (`text` / `sura_header` / `besmella`), `sura`, its box, `erase_edge_ink` (cut wherever the line is cut: its exported PNG and the snapshots Ink measures), its exported PNG and the rows a tight export cut off it |
| `Segment` | a stretch of a line up to an aya ornament: `bbox_x`, `bbox_w`, `has_separator`, the derived `aya_number` |
| `EraseStroke` | a brush stroke erased from a line's PNG |
| `LineWord` | a confirmed word box on a line: `word_id`, `position` (reading order), `start_x` (right edge), `end_x` (left edge). Written when a page is confirmed (and by a bundle import); this is the product the exports read |
| `CalibrationSnapshot` | the immutable measurement of one line: its fingerprint, `image.png`, `labels.png` and the blobs' metadata. Reused while the line's sources are unchanged |
| `CalibrationReview` | one per page in the word engine: the draft (`payload`, `"format": 2`), `revision`, `confirmed_revision`. Every text blob of a draft holds **contents keys** (`core/text/contents.py`, `bodies:marks` — "إ+لا:", "ا:roundZero", ":fatha"), stored as their parts: `decided` (a person's, may hold `?` and `*`), `reading` (the engine's), and `contents` (the two laid together, written by the server); its `role` follows from them. `flag` is `broken` or `uncertain`. A draft without format 2 is read-only until processed again |
| `CalibrationRevision` | immutable records of a page: `processed` (the engine's own reading, the prediction record) and `confirmed` (an approval, the only source of examples and of `habits`, the page's own habit counts); `legacy` for history |
| `CalibrationSettings` | per mushaf: the library's comparison and LIMIT |
| `FingerprintLibrary` | the mushaf's one stored fingerprint set: its `version` (bumped by every change), the `comparison` and `limit` it was grouped with, `needs_rebuild`, and `habits` — how the hand prints (joins touching or apart, marks alone, inside their letter, joined or missing), the sum of the confirmed pages' counts (`core/word_boundary/habits.py`) |
| `FingerprintGroup` / `FingerprintShape` | a fingerprint of a kind — a contents `key`, with its dotless body `shape` for keys that borrow their look-alikes' pictures (`core/text/rasm.py`) — and the shapes kept beside it (at most 12 per key), each a snapshot + blob id with its raw features and a `looks_right` flag |
| `RemovedShape` | a blob a person took out of the set, so a Rebuild never brings it back (and Restore can) |
| `ActivityEvent` | the per-mushaf audit feed (created, bounds set, template saved, run finished, review saved, lines exported, calibration processed / saved / confirmed / evaluated, ...) |

Media live under `backend/media/`: per mushaf in `mushafs/<id>/`, but the PDF stays
shared in `pdfs/<sha>.pdf` on purpose (duplicates of a mushaf share one file).

---

## 6. API

Base `/api`, interactive docs at `/api/docs`. `{id}` is a mushaf's UUID, `{n}` a
logical page number.

**Reference data and gallery (no session needed)**

| method | path | what it does |
| --- | --- | --- |
| GET | `/counting-systems`, `/qiraat`, `/suras` | reference data |
| GET | `/gallery`, `/gallery/{id}` | the published mushafs |
| GET | `/gallery/{id}/coordinates`, `/lines.zip`, `/export.zip` | a published mushaf's downloads; the zips as for its owner, below |
| GET, POST | `/gallery/{id}/exports` | the stored export copies and the exports running; make a copy in a size and resolution that has none (`MAX_VISITOR_EXPORTS`) |
| POST | `/gallery/{id}/duplicate` | copy a published mushaf into your own (signed in) |

**Mushafs**

| method | path | what it does |
| --- | --- | --- |
| GET / POST | `/mushafs` | your mushafs / create one (multipart, with the PDF) |
| GET / PATCH / DELETE | `/mushafs/{id}` | detail / edit / delete |
| GET | `/mushafs/{id}/stats`, `/activity` | counts, the activity feed |
| POST | `/mushafs/{id}/thumbnail` | regenerate the cover |
| POST | `/mushafs/{id}/publish`, `/unpublish` | show it in the gallery, or not |
| GET / PUT | `/mushafs/{id}/templates`, `/templates/{type}` | the templates |
| GET | `/mushafs/{id}/pages/{n}/image` | page `n`, rendered from the PDF |

**Lines (line engine, review, finalize)**

| method | path | what it does |
| --- | --- | --- |
| POST | `/mushafs/{id}/process` | start the line engine over a page range (202, a job; 409 if the mushaf has one, 429 over a limit, 503 if the queue is down) |
| GET / POST | `/mushafs/{id}/process/job`, `/process/cancel` | poll / stop it |
| GET | `/mushafs/{id}/runs`, `/runs/{run}/log`, `/runs/{run}/log/tail` | past runs and their logs |
| GET | `/mushafs/{id}/pages`, `/review-data` | page summaries, the whole-mushaf review payload |
| GET / POST | `/mushafs/{id}/pages/{n}` | one page's lines and segments |
| POST | `/mushafs/{id}/pages/bulk` | save many reviewed pages in one transaction |
| POST | `/mushafs/{id}/pages/{n}/finalize` | erase strokes and line trims |
| POST | `/mushafs/{id}/pages/{n}/export-lines` | write the page's line PNGs |

**Ink (word engine)**: under `/mushafs/{id}`

| method | path | what it does |
| --- | --- | --- |
| GET | `/calibration/pages`, `/calibration/readiness`, `/calibration/evaluation` | every page's state, the readiness meter, the evaluation |
| GET / PUT | `/pages/{n}/calibration` | the page's draft / save it (optionally `realign`) |
| POST | `/pages/{n}/calibration/process` | process the page (202, a job) |
| POST | `/pages/{n}/calibration/preview` | the draft with these edits, read again; stores nothing |
| POST | `/pages/{n}/calibration/confirm` | approve the page: writes its words, makes it an example |
| GET | `/pages/{n}/calibration/evaluation` | the page's readings side by side |
| GET / POST | `/pages/{n}/calibration/library`, `/library/compare` | the mushaf's fingerprint set (its marks' kinds whole), and one blob against it |
| GET | `/calibration/library/keys`, `/calibration/library/key` | the set's body keys that pass the Library view's filters, 40 a page; one key's pictures |
| PUT / POST | `/calibration/library/looks-right`, `/library/remove`, `/library/restore` | Library mode's levers on the set |
| POST | `/calibration/library/rebuild` | regroup the set from every confirmed page (a `library_rebuild` job); a new LIMIT in `/calibration/settings` starts one too |
| POST | `/calibration/batch` | process a range of pages in one job |
| GET / POST | `/calibration/job`, `/calibration/cancel` | poll / stop the page or batch job |
| PUT | `/calibration/settings` | the library's comparison and LIMIT |

**Exports and bundles**

| method | path | what it does |
| --- | --- | --- |
| GET | `/mushafs/{id}/coordinates` | aya coordinates, `aya-bbox/v1` |
| GET, POST | `/mushafs/{id}/exports` | the stored export copies and the exports running; start an export job |
| POST | `/mushafs/{id}/exports/{job_id}/cancel` | stop one export |
| DELETE | `/mushafs/{id}/exports/{copy_id}` | delete one stored copy, with both its zips |
| GET | `/mushafs/{id}/lines.zip` | the line PNGs: a redirect to the newest copy, or the one `size` and `dpi` name; with `page`, that page's, made on request |
| GET | `/mushafs/{id}/export.zip` | the full data export, `mushaf-export/v2` ([EXPORT_FORMAT.md](EXPORT_FORMAT.md)), served the same way |
| GET | `/mushafs/{id}/bundle` | the work bundle, `mushaf-work/v2`: the work without the PDF, which it names by its hash |
| POST | `/bundles/inspect` | which of your mushafs a bundle belongs to |
| POST | `/mushafs/{id}/import` | apply a bundle (refused unless the mushaf was built from the same PDF) |

---

## 7. Frontend

Routes (`src/routes/`):

| route | what it is |
| --- | --- |
| `/` | your mushafs |
| `/gallery`, `/gallery/:id` | the public gallery |
| `/auth/login`, `/signup`, `/forgot`, `/reset/:key`, `/verify-email/:key` | accounts |
| `/mushafs/:id` | the mushaf's hub: Overview, Pages, Runs, Export and Settings tabs, with the publish and bundle panels |
| `/mushafs/:id/setup` | **Setup**: the Quran's first and last PDF page |
| `/mushafs/:id/templates` | **Templates**: sura header, aya ornament, sajda and rub' signs |
| `/mushafs/:id/process` | **Process**: the line engine, as a job |
| `/mushafs/:id/review` | **Review**: lines, separators and sura headers, the whole mushaf in one session |
| `/mushafs/:id/finalize` | **Lines**: trim and erase lines, export the PNGs (the route kept its old name) |
| `/mushafs/:id/ink` | **Ink**: the word engine, page by page or in a batch (`CalibrationEditor`) |

`mushafs.$mushafId.tsx` is the workspace layout with the six-step header. The shell
(`TopBar`, `UserMenu`, `LanguageSwitcher`, `ThemeSwitcher`) follows the SATR design:
light, dark or system theme, English or Arabic (right to left). Server state is all
React Query (`lib/api/*`).

---

## 8. The two engines

**Line engine** (`core/page_detection`, run by `services/processing` as a `detection`
job, `services/jobs/kinds/detection.py`): crop each page to its bounds, find the sura headers by template matching, split
the rest into the expected number of lines at the valleys of the row sums, find the
aya ornaments in each line, split it into segments, and number every sura and aya
with a forward walk. A line-count mismatch aborts the run at that page. The pages are
then corrected in Review, where the client owns the numbering.

**Word engine** (`core/word_boundary`, run by `services/calibration`):

1. **Process a page** (`calibration` job, `services/jobs/kinds/calibration_page.py`): snapshot every line of the page's ayat
   (`CalibrationSnapshot`), give each blob a first-guess role, read the page once with
   no help (stored as the `processed` revision, the prediction record), add the
   text's locks (small waw and ya) and the library's prices and read it again, let the
   text type the marks, and store the draft (`CalibrationReview.payload`).
2. **Review**: edits are decisions (roles, owners, types, erases). *Preview* reads the
   touched ayat again without storing; *Accept* and *Save* store the draft.
3. **Confirm**: writes the page's `LineWord` rows and an immutable `confirmed`
   revision. Only confirmed pages are examples.
4. **The library**: one stored fingerprint set per mushaf
   ([plans/fingerprint-set.md](plans/fingerprint-set.md)), updated at every Confirm and
   read by every page, its own blobs included (a page already confirmed is processed
   with its own shapes hidden). The draft records the set's version. It proposes body
   or mark for every blob with a confidence, prices the reading accordingly, and
   guesses the mark types the text leaves open.
5. **Batch** (`calibration_batch` job, `services/jobs/kinds/calibration_batch.py`; what
   it does to each page is decided in `services/calibration_batch`): process a range of pages once the readiness
   meter says the learning has settled; the pages are then reviewed in any order.
6. **Who decides, picture or text** (since 2026-11-30, the margin rule): the picture
   decides where the library is sure, the text where it is not, and a disagreement is
   flagged rather than settled silently.
   - **Bodies:** a body the library is sure of is *pinned* to its pieces in the line
     search (`api/services/line_prices.py`, `Blob.library_key`, `PIN_PRICE`), so one
     touching pair shifts the words only up to the next pin. A pin must beat the
     nearest mark too: sure the blob is a letter at all.
   - **Blobs no word took** are marks unless the library is sure they are letters
     (`UNCLAIMED_LETTER_CONFIDENCE` in `alignment.apply_parse_roles`).
   - **The comparison** is a per-mushaf choice in the Library header:
     `descriptor32`, or `descriptor32-size2` with size and position weighed twice.
     Changing it regroups the set.
   - **Marks:** a mark type the library is sure of names the mark (`FoundMark.sure_kind`);
     a text naming it otherwise is a `disagree`.
   - **Touching:** whether a body holds a touching mark stays the text's to say unless
     the picture is sure by `TOUCH_SURE_MARGIN`; a disagreement is a doubt.
   - **Marks between words:** a mark its word cannot account for goes to the
     neighbour whose text names it (`page_reader.hand_marks_to_neighbours`).
   - **Broken pieces** (one letter or mark printed as two blobs): the smaller is
     flagged broken and given, by the labeling bar's chips, the piece or the mark type
     it belongs to. It counts no piece (allocation 0, `paw_count` 0), the word reader
     sets it aside, and neither it nor its main blob teaches the library
     (`calibration_examples.find_parts_of_broken_pieces`) or the habit counts.
   - `wl-out/reader-replay/` replays confirmed pages, each with only the earlier
     pages' library, and draws every changed answer.

[ENGINES_FLOW.md](ENGINES_FLOW.md) walks both engines on page 1 of a real mushaf, then
page 2 with page 1 as the library.

---

## 9. Sharing

- **Gallery**: a published mushaf can be browsed and downloaded by anyone, and
  duplicated by any signed-in user (`services/cloning`, the same writer as a bundle
  import). A duplicate shares the original's PDF file.
- **Bundle** (`mushaf-work/v2`, reads v1): a mushaf's work (bounds, lines, segments,
  sura assignments, erase strokes, templates) as a zip, without the PDF. Import checks
  the PDF's hash.

---

## 10. Management commands

| command | what it does |
| --- | --- |
| `seed_quran` | seed everything the `quran` app owns: reference data, the word list, the aya maps |
| `seed_suras` | the reference data alone (counting systems, qiraat, suras, aya counts) |
| `export_reference_data` | write `reference_data.json` from a filled database |
| `build_aya_boundaries` | rebuild the aya-map seed from the vendored dataset (developer tool) |
| `debug_process`, `debug_calibrate` | run the line engine / process one page in the foreground, for a debugger. They follow the app's rules: a mushaf with an unfinished job is refused |
| `calibration_report` | how each confirmed page went (read-only) |
| `restart_calibration` | start a mushaf's word-engine work again, after backing it up |
| `renumber_mushafs` | rewrite every line's sura and segment's aya from one forward walk |
| `relayout_media` | move media into the per-mushaf layout |
