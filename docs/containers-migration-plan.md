# Moving the long jobs to Cloudflare Containers

Written 2026-12-23. Every choice is decided: [section 2](#2-decided). What was checked and
what was not is in [section 15](#15-checked-and-not-checked).

| Phase | State |
|---|---|
| 1. Test the database link | **Passed** on 2026-12-26, with link A (Tunnel + Access). The numbers are in [section 10](#10-the-database-link) |
| 2. Export as a job, with copies | **Deployed.** Runs on Celery, on the droplet |
| 3. Containers, the Django side | **Live** since 2026-12-30 (`LONG_JOB_RUNNER=container`) |
| R2: every file in the bucket ([section 9](#9-files)) | **Live** since 2026-12-29 |
| 4. The Worker, the tunnel, the page drawer | **Deployed** on 2026-12-30. The steps: [DEPLOY.md](../DEPLOY.md#jobs-in-containers) |
| 5. The rollout | **Started.** Ayat jobs ran in containers on 2026-12-30, and an export on 2026-12-31. Still to try: a word batch |

---

## 1. The short version

**The goal:** let several users run jobs at the same time, for about the same monthly cost.
Not faster jobs. Later, the site mostly serves finished downloads.

**The plan:**

- The three long jobs run on Cloudflare Containers: ayat, the word batch, and export. Each
  job gets its own machine with one core and plenty of RAM, and the machine is gone when
  the job ends.
- The droplet keeps the website, the database and the short jobs.
- Export becomes a job. Each choice of settings makes one stored copy, and every download
  is that finished copy.

**The one real risk** is the database connection between a container and the droplet. It was
tested first (Phase 1), before any real code, and it held for 4 hours.

---

## 2. Decided

| | Decision |
|---|---|
| **D1** | Long jobs go to Containers. Since 2026-12-26 without waiting for your friend's answers, because going back is one setting ([section 13](#13-going-back-deploys-monitoring)) |
| **D2** | One page of word detection stays on the droplet. A warm container is a later step, if pages start to queue (section 14) |
| **D3** | A user may have several container jobs: up to 5 each, 20 in total |
| **D4** | Export is a job, and may run while the same mushaf is being worked on in Ink |
| **D5** | One stored copy per choice of settings. 200 DPI and 300 DPI are two copies |
| **D6** | A visitor picks from the copies there are, or makes one in settings that have none (since 2026-12-25; at first, only when there was no copy at all) |
| **E1** | Anyone may make that copy, signed in or not, with at most 3 visitor exports at once. Each copy is made once and shared, so the cost is bounded |
| **E2** | A visitor may make one only in settings that have none, and never replaces one. So a mushaf has at most 12 copies: 4 sizes × 3 resolutions |
| **E3** | A copy older than the latest edits is still offered, marked as older |
| **E4** | "Without images" and "without maps" on `export.zip` work for a single page only. A whole-mushaf copy always has both |
| **E5** | The export copies live in R2. Since 2026-12-29 every other file goes there too ([section 9](#9-files)) |
| **C3** | Database link: Tunnel + Access. It passed Phase 1, so SSH was not tried |
| **C8** | The log of a container job arrives when the run ends |
| **C9** | When the Worker can't be reached, the job falls back to Celery |

---

## 3. Why Containers and not a bigger droplet

Ten users start ayat on a whole mushaf at the same moment. Each job is about 40 minutes of
one CPU core.

| | Last user waits | Per month |
|---|---|---|
| Today, 1 core | about 6 h 40 min | $12 |
| Droplet, 4 cores | about 2 h | $48 |
| Containers, one each | about 40 min | $17, plus $0.86 for all ten |

A droplet is paid all month for its busiest hour. A container is paid per job, and the
website keeps its own core.

**One whole mushaf:**

| Job | Time | Cost |
|---|---|---|
| Ayat | up to 40 min | $0.09 |
| Words, 604 pages at 12 s | about 2 h | $0.26 |
| One export copy | about 14 min | $0.03 |
| **Total** | **about 3 h** | **about $0.40** |

If words and export run at half that speed in a container, the total is about $0.70.

| Whole mushafs a month | Droplet + Containers |
|---|---|
| 0 | $17 |
| 10 | $20–23 |
| 20 | $24–30 |
| 40 | $31–43 |

When the heavy time is over, cancel Workers Paid and set the jobs back to the droplet: $12
again.

**What speaks against it:** more parts to run, one more deploy step, and a Cloudflare
feature that is still in beta.

### Questions for your friend

1. Have you kept a TCP connection open for hours from a Container? Did it drop?
2. How often were your long-running instances restarted by Cloudflare?
3. Have you used the `durable_object` scheduling policy? It is in beta, and the older
   `default` policy is already deprecated.

---

## 4. The design

```
browser ──▶ droplet: traefik ▶ nginx ▶ django ──▶ postgres
   ▲                            │                    ▲
   │          1. POST /jobs/<id>│                    │ 2. SQL
   │                            ▼                    │   (tunnel)
   │       Cloudflare:  Worker ▶ Durable Object ▶ container
   │                             one per job         │
   └── 4. pages, downloads ─────── R2 ◀──────────────┘ 3. files
```

1. Django creates the job row as today, then POSTs the **job id** to the Worker.
2. The Worker starts one container for that id. The container runs `execute_job(job_id)`,
   the same function the Celery worker calls.
3. It reads the files it needs from R2, and writes its own there.
4. Browsers load page images and download finished copies from R2.

In Django terms: the Worker is a very small view, and the Durable Object is a row with a
method that owns one container.

**How long is a container up?** As long as its job, and no longer:

```
start (1–3 s) ▶ load Django, copy the PDF ▶ the pages ▶ save, exit ▶ billing stops
```

**Status needs nothing new.** Progress, heartbeat, cancel and result already go through
the `ProcessJob` row, and the browser already polls it.

**When something goes wrong,** the user should wait for a result, not for a message:

| | |
|---|---|
| The Worker does not take the job within 10 s | Celery takes it |
| No container has claimed it after 30 s (`CONTAINER_START_TIMEOUT_SECONDS`) | Celery takes it |
| A container dies in the middle | The Worker hears of it, asks Django, and starts another one, which goes on from the next page. An export starts over |
| A container hangs | The Worker asks Django every minute whether the job still moves. After 3 minutes of silence (`CONTAINER_SILENCE_TIMEOUT_SECONDS`) the container is stopped, and another one goes on |
| The third one dies too | `interrupted`, at once |
| Cloudflare wants the machine back (SIGTERM) | The job stops after its page, with exit code 75. Another container goes on, and it does not count as a death |

| Job | Runs on |
|---|---|
| `detection` (ayat), `calibration_batch` (words), `line_export` (new) | a container |
| `calibration_page`, `library_rebuild` | the droplet, on Celery |
| The drawing of a new PDF's pages (no `ProcessJob`) | a small container of its own ([section 9](#the-page-drawing-image)) |

---

## 5. Which jobs may run together

| Rule | Why |
|---|---|
| Ayat, words and library: one at a time per mushaf | As today. Ayat deletes the lines the others read |
| Exports run beside words and beside each other | They only read |
| The same export asked for twice joins the one already running | Nobody pays twice |
| An export can't start while ayat runs on that mushaf | Its lines are being replaced |
| 2 exports of one's own mushafs per user, counted apart | An export then never stops its user from processing pages |
| Starting ayat **cancels** that mushaf's exports | The copy would be out of date anyway, and a visitor must never block the owner |
| 5 container jobs per user, 20 in total | Anyone can sign up, and every job costs money |
| 1 droplet job per user, as today | It is one core |

Container jobs and droplet jobs are counted separately. A running batch then doesn't stop
its user from processing a single page of another mushaf.

---

## 6. Export copies

### What a copy is

```
mushaf ─┬─ 200 DPI · tight ────▶ lines.zip + export.zip
        ├─ 300 DPI · tight ────▶ lines.zip + export.zip
        └─ 300 DPI · box   ────▶ lines.zip + export.zip
```

A new model, `MushafExport`, with one row per mushaf and settings (a unique constraint):

| Field | Meaning |
|---|---|
| `mushaf`, `line_png_dpi`, `line_png_size` | Which copy this is |
| `lines_zip`, `data_zip` | The two finished files |
| `page_count`, `exported_at`, `requested_by` | Shown beside the download |
| `source_version` | A hash of what it was made from: line boxes, erasers, ayat, calibration revisions |

Exporting the same settings again replaces that copy, and leaves the others alone. The
owner still picks "reviewed pages" or "all processed pages", as today. That is not a
separate copy: the page count beside the download says what is inside.

When `source_version` no longer matches the mushaf, the copy is still offered, marked
"older than the latest edits" (**E3**). Reading it takes about 0.3 s for a full mushaf, so
it is remembered for 20 seconds.

### What the job does

For each page, once: render, cut the lines, and add them to both zips on the container's
own disk. At the end it sends **two files** to R2 and writes the row. It is all or nothing: a
page that fails, or a cancel, leaves the old copy as it was.

Before, `lines.zip` and `export.zip` were built again for every download. Now a download is
a link to a finished file, and the droplet does nothing.

### The settings are passed in

`export.py` and `data_export.py` used to read the size and the DPI from the mushaf, and the
trims from the `Line` rows. With several copies, both are passed in as `ExportSettings`.
Otherwise a visitor's export would overwrite the owner's.

### The loose line images stay

The viewer and Finalize show single PNGs (`Line.line_png`). They follow the **owner's**
latest export, as today. A visitor's export makes a copy and touches no `Line` row.

The job saves these with an `UPDATE`, not with `line.save()`. If ayat has just deleted the
line, `save()` would insert it again.

### What a visitor sees

```
Downloads
  ├─ copies exist   200 DPI · tight     110 MB   3 days ago   [Download]
  │                 300 DPI · tight     550 MB   today        [Download]
  │                 [Need another size or resolution?]  ─▶ the form below
  │
  └─ none           Choose DPI and size  [Prepare the export]
                       ▼
                    "Page 120 of 604", then the download. The visitor may leave
                    and come back: the copy is there for everyone.
```

A visitor's export covers the reviewed pages only. Each copy is made once and then shared,
so visitors can't run up the bill without limit (**E1**, **E2**).

### Where the copies live: R2

The droplet has 50 GB. At 300 DPI, `lines.zip` alone is about 550 MB for a full mushaf, and
now there are several copies of it. R2 costs about $0.02 per GB a month after the first
10 GB, and its downloads are free.

Since 2026-12-29 every other file can go there too ([section 9](#9-files)).

In Django it is a second entry in `STORAGES`, named `exports`: S3 storage when
`R2_BUCKET_NAME` is set, else the media folder. The model's file fields use it, so
`.save()`, `.url` and `.delete()` work as usual. A browser names a download from another
domain after the last part of its address, so each file is stored under the name it should
have on the visitor's disk.

The bucket is public, like `/media/` today: whoever has a file's link can open it. A
database backup must never go there.

### Old links

`/api/gallery/<id>/lines.zip` and `export.zip` are documented for app developers, so they
keep working. They redirect to the newest copy, and `?dpi=&size=` picks another.
`?page=7` is still built on request: it is one page. `images=false` and `maps=false` work
there only (**E4**).

---

## 7. Code changes: export (built)

**New**

| File | What it does |
|---|---|
| `api/services/exports/` | A package. `render_page` cuts one page's images, `data_zip` and `write_copy` write the two zips, `copies` stores and replaces them, `source_version` tells an old copy, `describe` builds the API's answer |
| `api/services/jobs/kinds/line_export.py` | `start_line_export_job` (owner), `start_visitor_export_job`, `run_line_export_job` |
| `api/services/jobs/export_admission.py` | The export rules of section 5 |
| `api/services/jobs/keep_alive.py` | A heartbeat while a gigabyte uploads |
| `api/views/exports.py` | The owner's routes. The visitor's are in `views/gallery.py` |
| `manage.py make_missing_exports` | One copy for each published mushaf that has none |
| `frontend/src/lib/api/exports.ts`, `components/exports/` | The calls, the list of copies, the progress, the visitor's form |

**Changed**

| File | Change |
|---|---|
| `api/models.py` | `MushafExport`, the job kind `line_export`, migration 0045 |
| `services/data_export.py`, `services/export.py` | Take the settings, trims and images as arguments |
| `services/mushaf.py` | Deleting a mushaf deletes its copies |
| `services/jobs/kinds/detection.py` | Cancels the mushaf's exports when it starts |
| `config/settings.py`, `pyproject.toml` | The `exports` storage, `MAX_ACTIVE_EXPORTS_PER_USER`, `MAX_VISITOR_EXPORTS`, `django-storages[s3]` |
| `ExportTab.tsx`, the gallery pages, `ViewerHeader.tsx` | Use the copies |
| `lib/linesExport.ts` | Deleted: it was the browser's page-by-page walk |

---

## 8. Code changes: containers

### Django (built)

| Where | What it does |
|---|---|
| `jobs/dispatch.py` | The `container` runner, and `choose_long_job_runner()` for the three long kinds |
| `jobs/container_dispatch.py`, `services/jobs_worker.py` | POSTs the job's id to the Worker, 10 s limit. If that fails, the job goes to Celery |
| `jobs/late_containers.py` | A job that no container claimed in 30 s goes to Celery |
| `jobs/container_endings.py`, `views/containers.py` | The Worker says that a container ended. The answer is whether to start another one |
| `jobs/silent_containers.py` | The answer to the Worker's question every minute: does this container still do its job? |
| `jobs/container_stop.py` | SIGTERM: stop after this page, and exit with 75 |
| `services/run_position.py` | Where the next container goes on |
| `services/stored_run_logs.py` | The log goes to R2 when the run ends, and Django fetches it from there |
| `jobs/container_run.py`, `manage.py run_job` | The other end: runs the job |
| `jobs/fresh_connection.py` | A new database connection before each page and before the outcome (section 10) |
| `compose/production/django/start-container-job` | Opens the tunnel, then `exec /entrypoint python manage.py run_job "$JOB_ID"` |

**Two new columns,** which the first plan did not have. `ProcessJob.dispatched_at` (migration
0049) starts the 30 seconds. `ProcessJob.runs_in_container` (0046) is for the limits.
A queued job has no worker yet, so nothing else says whether it waits for a container or for
Celery. A job that falls back to Celery is counted
as the droplet's from then on.

**What the two sides agree on:**

- The Worker answers **202** when it starts a container. Django takes anything else as a no,
  and gives the job to Celery.
- A container's environment is in `jobs-worker/src/job-env.ts`. `POSTGRES_HOST` is not there:
  it is the container's end of the tunnel, and the start script sets it.

### Cloudflare (built)

`jobs-worker/`, with a [README](../jobs-worker/README.md) of its own. One Worker and two kinds
of containers. A Durable Object watches each container, and lives as long as its job.

**What is easy to miss** (`src/container-keeper.ts`, `src/job-container.ts`):

- `setInactivityTimeout(6 hours)`, right after `start()`, and again in the constructor when
  the container is already running. "Inactive" is the Durable Object that nobody sends a
  request, not the container: a job of 40 minutes is inactive all the time. Without the
  timeout, or with a short one, Cloudflare stops the container in the middle of its job. Six
  hours is the maximum.
- So the timeout does not guard the bill. The keeper does: it asks Django every minute
  whether the job still moves, and stops a container after 3 minutes of silence. That costs
  about a cent.
- `enableInternet: true` for a job. The default is false. The page drawer keeps the default.
- `instance: "standard-2"`. The default has 256 MB.
- `.jurisdiction("eu")` on the namespace, to stay near the droplet in Amsterdam.

---

## 9. Files

Phase 3 lent a container the droplet's files over HTTP and took back what it wrote. That
code is gone since 2026-12-29 (`git log --grep "HTTP file code"`): every file moves to R2
instead, and a container asks R2, never the droplet.

**Built, behind `FILES_IN_R2`:**

- R2 is the storage of PDFs, covers, templates, line images and snapshots.
  `manage.py copy_files --to r2` takes the files there, and `--to disk` back.
- A PDF goes from the browser straight to R2, in parts. Django signs the links, and checks
  the hash of the result.
- The pages of a PDF are drawn once, into R2. They are kept as long as the PDF, one copy
  for every mushaf made from it. The browser loads them straight from there.
- A program that needs a file on a disk (PyMuPDF for the PDF) takes a local copy, which is
  deleted 7 days after its last use.

**Run logs stay on the droplet.** A file in R2 can't be appended to, and the app shows a log
while it grows. A container's log arrives when its run ends (**C8**), by way of R2.

### The page-drawing image

`backend/page_drawer`, and `compose/production/page-drawer/Dockerfile`. What it is told and
what it says is in the package's `__init__.py`. `PAGE_DRAWING_RUNNER=container` starts it for
each new PDF. When that is empty, or no container comes, the Celery worker draws, in turns of
30 seconds that give way to waiting jobs. To try the image on a real PDF, with a stand-in for
R2 and Django: `just draw-pages some.pdf /tmp/drawn-pages`.

It has no key and no internet. Whatever it asks for goes to the Worker, which gives it this
one PDF and takes the images of its pages, and nothing else (`src/drawing-gateway.ts`). A PDF
is a file from a stranger, and this is the program that opens it.

Drawing a whole mushaf takes minutes, and nobody waits for that:

- The setup page opens as soon as the page count is known.
- The first ten pages are drawn first, then the last ten, then the rest in order.
- When the user jumps to a page that is not drawn yet, Django cuts that page out of the PDF
  as a PDF of its own, and the browser draws it with pdf.js, for the screen only. A template
  is still cut from the drawn image: pdf.js is a second renderer, and its pixels are not the
  ones the engines read.
- pdf.js does not read the big PDF in R2 itself. To open it, it looks up every page, and on
  a scan that downloads nearly the whole file (27 of 29 MB in the test). Cutting one page out
  takes the server 4 ms.

---

## 10. The database link

All options end the same way, with Postgres on `127.0.0.1:5432` *inside* the container. So
only `start-container-job` knows which one is in use, and changing it is one script.

| | How | For | Against |
|---|---|---|---|
| **A. Tunnel + Access** (default) | `cloudflared` as a compose service; `cloudflared access tcp` in the container with a service token | No port opened. The token can be revoked in one click. Documented | Cloudflare may close long WebSocket connections when it updates its servers, and its docs advise against this way for long-lived ones |
| **B. SSH tunnel** | A key allowed to forward to Postgres and nothing else (`restrict`, `port-forwarding`, `permitopen`, and a forced `command`: without it the key still runs commands) | No Cloudflare product. Plain TCP | Postgres must also listen on the droplet's `127.0.0.1`. Port 22 must accept any address |
| **C. Public Postgres** | TLS and a client certificate | Fewest parts | The database port faces the internet, and I found no fixed container address to allow |

**Workers VPC can't do it directly.** It is reached from Worker code, and a container can
route only HTTP and HTTPS through its Worker.

Ayat and export hold the connection for minutes. Only the word batch needs it for hours.

**A dropped connection must not kill the job.** Django reopens connections between web
requests, but a job is one long call. With `close_old_connections()` before each page,
every page starts on a fresh connection, and a drop between pages is never noticed. A drop
in the *middle* of a page can still end the run. The finished pages are kept.

**A frozen link is worse than a dropped one.** Both links have a near end inside the
container that keeps answering, so a query on a frozen link can wait for ever. The test saw
none. If it ever happens, the job needs a time limit on its queries.

**A separate Postgres user, `satr_jobs`** (`create-jobs-user` in the `postgres` image): it reads
and writes rows but can't change tables. It has no way to sessions, logins and permissions,
and it can only read the users.

**What Phase 1 measured,** on 2026-12-26: link A, a `basic` container in the EU, two
connections held for 4 hours.

| | A query every 5 s | A query every 3 min |
|---|---|---|
| Drops | none | none |
| Queries | 2864 | 80 |
| Median, 95%, slowest | 28 ms, 31 ms, 72 ms | 35 ms, 39 ms, 74 ms |
| Time to connect | 0.3 s | 0.3 s |

The container also stayed up by itself. It was one run: it does not show how often Cloudflare
restarts a container, and with no drop, reconnecting was never tried.

**Watch the distance.** 40 queries a page at 28 ms each adds 1.1 s a page, or about 11
minutes to a word batch of 604 pages.

**What the first long run showed,** on 2026-12-30: ayat processing took about 2.7 s a page, with
the CPU at 23%. One page sent 45 statements, 30 of them to store 15 lines one by one. The lines
now go in one INSERT and their segments in another, so a page sends 17. The numbering at the end
of a run went page by page too, about 2,400 statements for 559 pages. It now reads the mushaf
once and saves the changed rows 500 at a time: about 40.

**The first export in a container,** on 2026-12-31: 604 pages at 300 DPI in 20 min 18 s, about
2 s a page, after 12 s of waiting. That is 2 to 4 cents. `lines.zip` was 162 MB. 15 of a page's
28 statements stored the paths of the images the app shows, one line at a time. They now go in one.

---

## 11. Secrets and Cloudflare setup

| Secret | Lives in | Protects |
|---|---|---|
| `JOBS_WORKER_TOKEN` | the droplet's `.django`, Worker secret | starting jobs |
| `R2_*` keys | the droplet's `.django` (already there), Worker secret | the files |
| `satr_jobs` password | Postgres, Worker secret | the database |
| Access service token, or SSH key | Worker secret | the road to the database |
| Tunnel token | a new file in `.envs/.production/` | the droplet's end of the tunnel |

The Worker passes them to the container as environment variables at start. The image holds
none. Give the container its **own random `SECRET_KEY`**: settings demand a value, and jobs
sign nothing with it.

**Setup,** step by step: [DEPLOY.md](../DEPLOY.md#jobs-in-containers). In short, in the account that
holds `quran-tools.org` and the `satr-media` bucket:

1. Add you as a member who can deploy Workers, or let the owner run the deploys.
2. Turn on **Workers Paid** ($5). A card may be refused here, so try it before writing any
   code. Zero Trust asks for payment details too, even on its free plan.
3. Set a billing alert.
4. For link A: create the tunnel, its hostname, and an Access application that accepts only
   the service token. That DNS record is proxied (orange cloud), which is right for a
   tunnel. The droplet's own records stay "DNS only".
5. Run `cf deploy` from a machine with Docker, not from the droplet.

---

## 12. Phases

Each phase has a test to pass before the next one starts.

**Phase 1: test the link (passed).** A bare Worker and one small container. It opened the
database link, ran a small query every few seconds for 4 hours, and logged every drop. The
kit is deleted. Its Worker and start script are a base for Phase 4:
`git show 984e3b6:tools/container-link-test/README.md`.
*Pass:* no drop, or only drops that a reconnect repairs, and the container is still up at
the end.
*Fail on both:* stop, and resize the droplet. Phase 2 is still worth building.

**Phase 2: export as a job, with copies (built).** It runs on Celery, on the droplet, which
has one core, so a visitor's export would make everyone else wait. Keep
`MAX_VISITOR_EXPORTS=0` in production (no visitor button) until Phase 5.
*Pass:* two exports with different settings give two downloads. Ayat cancels a running
export. Locally, a visitor can make a copy in settings that have none.
*Deploy:* build the image (a new package), migrate, then
`manage.py make_missing_exports --dry-run` and without `--dry-run`. Until a published mushaf
has a copy, its gallery page has no whole-mushaf download. R2 is in use from this deploy on,
because its keys are already on the droplet.

**Phase 3: containers, the Django side (built),** merged with `LONG_JOB_RUNNER` empty.
*Pass:* production behaves exactly as before.
*Deploy:* build the image, migrate (0046), `up -d`. Set nothing.

**Phase 4: the Worker (built),** to be deployed with both switches empty. Nothing calls it yet
except you: from `manage.py shell`, start a one-page job with `job_runner="container"`.
*Pass:* it completes, and its files are on the site.
*Deploy:* [DEPLOY.md](../DEPLOY.md#jobs-in-containers), steps 1 to 7. Migration 0049.

**Phase 5: rollout.**

1. Set `PAGE_DRAWING_RUNNER=container`, `docker compose up -d django celeryworker`, and upload
   a PDF. Then the same with `LONG_JOB_RUNNER=container`.
2. Run ayat on a **copy** of a mushaf, and compare it with the same pages run on Celery.
3. Run a 20-page word batch. Cancel one half way and start it again.
4. Run one export, then several jobs at once from two accounts.
5. Run one whole word batch.
6. Set `MAX_VISITOR_EXPORTS=3`, so visitors can make copies.

Note the time and the peak memory of each. They replace the guesses in section 3, and show
whether a smaller and cheaper container is enough.

### Local development and testing

`just up` does not change: `LONG_JOB_RUNNER` is empty locally, so Celery runs everything,
and export copies go to a local folder.

| Level | How | Catches |
|---|---|---|
| Unit tests | `just test`, with the Worker call mocked | the rules of section 5, the Celery fallback, refused uploads, one copy per settings |
| Container without Cloudflare (needs `FILES_IN_R2`) | `docker compose stop celeryworker`, start a job in the app, `just run-queued-job-in-container`. No tunnel | the start script, files, SIGTERM (`docker stop <container>`) |
| The Worker's rules | `just check-jobs-worker` | who gets a container, when another one starts, what the page drawer may ask for |
| Worker and container together | `cf dev` in `jobs-worker/`, after the change that its README names | the token, the environment, the images |

---

## 13. Going back, deploys, monitoring

| Going back | How |
|---|---|
| By itself | The Worker doesn't answer: the job goes to Celery on the droplet |
| By hand | Empty `LONG_JOB_RUNNER` and `PAGE_DRAWING_RUNNER`, `docker compose up -d django celeryworker`. Running containers finish, or are cancelled from the app |
| To older code | Check it out, build, `up -d`. The database stays as it is: older code ignores the two new columns |
| For good | Delete the Worker, the tunnel and the `satr_jobs` user. The export copies stay in R2 |

`celeryworker` stays for good: it has the short jobs, and it is the fallback.

**Deploys get one more rule.** A running container keeps the old code. So wait for
container jobs to finish (or cancel them), then build, migrate, `up -d`, and
`just deploy-jobs-worker` from the same commit.

| Question | Where to look |
|---|---|
| Did a job die? | `ProcessJob` rows that are `interrupted`, with `claimed_by_worker` starting `container@` |
| Did a job fall back to Celery? | The warning in the Django log |
| Why did a container stop? | The Worker logs, kept 7 days |
| Is one running that shouldn't be? | The Containers page in the dashboard |
| What does it cost? | The billing alert, and the usage page once a week in the first month |

---

## 14. Risks, and what comes later

- **Restarts.** Cloudflare may restart a host at any time and promises no minimum run.
  Finished pages are kept, and another container goes on. An export starts over.
- **A container is stopped after 6 hours.** A word batch takes about 2, at 12 s a page. A
  longer one would go on in another container, and that counts as one of its three.
- **The first start.** Cloudflare has to bring the image to the machine, and Django's is big.
  If that takes more than 30 s, the job runs on the droplet. It is not measured yet.
- **Beta.** The scheduling policy may change under us. `jobs-worker/` is small, and the
  fallback does not depend on it.
- **Memory is 40% of the price.** If Phase 5 shows that jobs fit in 3 GiB, a custom size
  costs about $0.10 an hour instead of $0.13.

**Later, if single pages start to queue on the droplet: a warm container.** After its job,
the container waits 10 minutes for the next page of the same mushaf. The first page is
slow, the rest are not. Waiting costs about $0.06 an hour, because an idle core is free and
only the memory is billed.

**Later: an image for the engines.** On 2026-12-29 it was left out of this move. `core/`
imports nothing from Django, so ayat could follow the page-drawing image. The word engine is
a project of its own: its services read the database between the engine's steps, and Ink runs
it inside web requests.

---

## 15. Checked and not checked

**Checked** on 2026-12-23, in the code or the official docs: the code paths named here;
which account has the bucket; Containers prices, sizes, the 6-hour limit and HTTP-only
routing; R2 prices from January 2027; DigitalOcean prices. Containers left beta in
[April 2026](https://developers.cloudflare.com/changelog/post/2026-04-13-containers-sandbox-ga/),
but the scheduling policy used here has not.

**Checked** on 2026-12-29, for Phase 4, on a developer's machine: four jobs at once, a job asked
for twice, a container that dies once, twice and three times, a planned stop, a Django that
is down for some seconds, a killed page drawer that goes on with the pages that are missing,
and that the page drawer reaches nothing but its gateway. As the user `satr_jobs`, a word job
ran to its end, and the queries of the tests of all long jobs need no right that it lacks.

**Not checked:**

- **The job times.** Ayat (up to 40 minutes on a CPU) and words (12 s a page) are your
  numbers, from your machine. Export was measured ([section 10](#10-the-database-link)): 20
  minutes, not the 14 of section 3. Costs scale with them.
- Link B (SSH) was not tried from a container. Link A was ([section 10](#10-the-database-link)).
- The size of a stored `export.zip` with images and maps.
- **Phase 4 has not run on Cloudflare.** The Worker's code ran on a developer's machine, under
  `cf dev`, with real containers and stand-ins for Django and the images. A job behind the
  tunnel, the real images in the Worker, and the time a container takes to start are for the
  first deploy.
- I found no uptime guarantee (SLA) for Containers. That is not proof that there is none.

**Sources:**
[Containers pricing](https://developers.cloudflare.com/containers/platform/pricing/),
[limits](https://developers.cloudflare.com/containers/platform/limits/),
[container API](https://developers.cloudflare.com/containers/api/durable-object-container/),
[scheduling policy](https://developers.cloudflare.com/containers/configuration/scheduling-policy/),
[outbound traffic](https://developers.cloudflare.com/containers/configuration/outbound-traffic/),
[TCP over Access](https://developers.cloudflare.com/cloudflare-one/access-controls/applications/non-http/cloudflared-authentication/arbitrary-tcp/),
[WebSockets](https://developers.cloudflare.com/network/websockets/),
[R2 pricing](https://developers.cloudflare.com/r2/pricing/),
[droplet prices](https://www.digitalocean.com/pricing/droplets).
