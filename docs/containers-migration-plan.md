# Moving the long jobs to Cloudflare Containers

A plan, not a build. Written 2026-12-23, updated the same day after discussion. Nothing
here is implemented.

Decisions already made are in [section 2](#2-decided). The few choices still open are in
[section 15](#15-still-open), each with a default. What was checked and what was not is in
[section 16](#16-checked-and-not-checked).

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

**The one real risk** is the database connection between a container and the droplet. It is
tested first (Phase 1), before any real code.

---

## 2. Decided

| | Decision |
|---|---|
| **D1** | Long jobs go to Containers. The final yes waits for your friend's feedback |
| **D2** | One page of word detection stays on the droplet. A warm container is a later step, if pages start to queue (section 14) |
| **D3** | A user may have several container jobs: up to 5 each, 20 in total |
| **D4** | Export is a job, and may run while the same mushaf is being worked on in Ink |
| **D5** | One stored copy per choice of settings. 200 DPI and 300 DPI are two copies |
| **D6** | A visitor picks from the copies there are. If there are none, the visitor can make one |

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
feature that is still in beta. If Phase 1 fails, the answer is the bigger droplet.

### Questions for your friend

1. Have you kept a TCP connection open for hours from a Container? Did it drop?
2. How often were your long-running instances restarted by Cloudflare?
3. Have you used the `durable_object` scheduling policy? It is in beta, and the older
   `default` policy is already deprecated.

---

## 4. The design

```
browser ──▶ droplet: traefik ▶ nginx ▶ django ──▶ postgres
   ▲                            │  ▲                 ▲
   │          1. POST /jobs/<id>│  │ 3. small files  │ 2. SQL
   │                            ▼  │  (HTTPS)        │   (tunnel)
   │       Cloudflare:  Worker ▶ Durable Object ▶ container
   │                             one per job         │
   └────────── downloads ───────── R2 ◀──────────────┘ 4. export copies
```

1. Django creates the job row as today, then POSTs the **job id** to the Worker.
2. The Worker starts one container for that id. The container runs `execute_job(job_id)`,
   the same function the Celery worker calls.
3. It borrows the files it needs from the droplet, and sends the small ones back.
4. Finished export copies go to R2, and browsers download them from there.

In Django terms: the Worker is a very small view, and the Durable Object is a row with a
method that owns one container.

**How long is a container up?** As long as its job, and no longer:

```
start (1–3 s) ▶ load Django, copy the PDF ▶ the pages ▶ save, exit ▶ billing stops
```

**Status needs nothing new.** Progress, heartbeat, cancel and result already go through
the `ProcessJob` row, and the browser already polls it. A container that dies is marked
`interrupted` after 300 s of silence, by the rule that exists today.

| Job | Runs on |
|---|---|
| `detection` (ayat), `calibration_batch` (words), `line_export` (new) | a container |
| `calibration_page`, `library_rebuild` | the droplet, on Celery |

---

## 5. Which jobs may run together

| Rule | Why |
|---|---|
| Ayat, words and library: one at a time per mushaf | As today. Ayat deletes the lines the others read |
| Exports run beside words and beside each other | They only read |
| The same export asked for twice joins the one already running | Nobody pays twice |
| An export can't start while ayat runs on that mushaf | Its lines are being replaced |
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
| `mushaf`, `dpi`, `line_png_size` | Which copy this is |
| `lines_zip`, `data_zip` | The two finished files |
| `page_count`, `exported_at`, `requested_by` | Shown beside the download |
| `source_version` | A hash of what it was made from: line boxes, erasers, ayat, calibration revisions |

Exporting the same settings again replaces that copy, and leaves the others alone. The
owner still picks "reviewed pages" or "all processed pages", as today. That is not a
separate copy: the page count beside the download says what is inside.

When `source_version` no longer matches the mushaf, the copy is still offered, marked
"made before the latest edits" (**E3**).

### What the job does

For each page, once: render, cut the lines, and add them to both zips on the container's
own disk. At the end it sends **two files** to R2 and writes the row.

Today `lines.zip` and `export.zip` are built again for every download. After this, a
download is a link to a finished file, and the droplet does nothing.

### Two things in today's code to change first

1. **Settings live on the mushaf.** `export.py` and `data_export.py` read
   `mushaf.line_png_size`, and the trims from the `Line` rows. With several copies, both
   must be passed in. Otherwise a visitor's export would overwrite the owner's.
2. **DPI is fixed at 300.** The 200/300/150 choice is decided but not built. This plan
   adds the `dpi` field, and 300 is its only value until that work lands.

### The loose line images stay

The viewer and Finalize show single PNGs (`Line.line_png`). They follow the **owner's**
latest export, as today. A visitor's export makes a copy and touches no `Line` row.

The job must save these with an `UPDATE`, not with `line.save()`. If ayat has just deleted
the line, `save()` would insert it again.

### What a visitor sees

```
Downloads
  ├─ copies exist   200 DPI · tight     110 MB   3 days ago   [Download]
  │                 300 DPI · tight     550 MB   today        [Download]
  │
  └─ none           Choose DPI and size  [Prepare the export]
                       ▼
                    "Page 120 of 604", then the download. The visitor may leave
                    and come back: the copy is there for everyone.
```

A visitor's export covers the reviewed pages only. Each copy is made once and then shared,
so visitors can't run up the bill without limit (**E1**, **E2**).

### Where the copies live: R2 (**E5**)

The droplet has 50 GB. At 300 DPI, `lines.zip` alone is about 550 MB for a full mushaf, and
now there are several copies of it. R2 costs about $0.02 per GB a month after the first
10 GB, and its downloads are free.

You had set R2 aside, so this is a suggestion, and only for these copies. PDFs, snapshots
and loose line images stay on the droplet.

In Django it is a second entry in `STORAGES`, named `exports`: S3 storage in production, a
local folder in development. The model's file fields use it, so `.save()`, `.url` and
`.delete()` work as usual. Keeping the copies on the droplet instead is a change to that one
entry. Set `Content-Disposition` on each upload: a download from another domain ignores the
link's file name.

The bucket is public, like `/media/` today: whoever has a file's link can open it. A
database backup must never go there.

### Old links

`/api/gallery/<id>/lines.zip` and `export.zip` are documented for app developers, so they
keep working. They redirect to the newest copy, and `?dpi=&size=` picks another.
`?page=7` is still built on request: it is one page. `images=false` and `maps=false` are
documented too, and **E4** decides what happens to them.

---

## 7. Code changes: export

**New files**

| File | What it does |
|---|---|
| `api/services/exports/settings.py` | `ExportSettings(dpi, line_png_size)`, passed to everything below |
| `api/services/exports/render_page.py` | `render_page_lines(mushaf, page, settings)`: images and trims, no writes. Taken out of `export.py` |
| `api/services/exports/write_copy.py` | `write_export_copy(...)`: the two zips |
| `api/services/exports/copies.py` | `list_export_copies`, `find_running_exports`, `save_export_copy`, `delete_export_copies_of_mushaf` |
| `api/services/exports/source_version.py` | `compute_source_version(mushaf)` |
| `api/services/jobs/kinds/line_export.py` | `start_line_export_job`, `run_line_export_job` |
| `api/views/exports.py` | List copies and running exports; start an export; for the owner and for the gallery |
| `frontend/src/lib/api/exports.ts` | The calls above |
| `frontend/src/components/exports/` | The list of copies, and the "prepare" form. Shared by the Export tab and the gallery |

**Existing files**

| File | Change |
|---|---|
| `api/models.py` | `MushafExport`, the job kind `line_export`, one migration |
| `services/data_export.py` | Takes the settings, trims and images as arguments |
| `services/mushaf.py` | Deleting a mushaf deletes its copies |
| `services/jobs/admission.py` | The rules of section 5 |
| `services/jobs/kinds/detection.py` | Cancels the mushaf's exports when it starts |
| `config/settings.py`, `pyproject.toml` | The `exports` storage, `MAX_VISITOR_EXPORTS`, and `django-storages[s3]` |
| `ExportTab.tsx`, `gallery.$mushafId.index.tsx`, `ViewerHeader.tsx` | Use the shared list |
| `lib/linesExport.ts` | Deleted: it is the browser's page-by-page walk |
| `docs/EXPORT_FORMAT.md` and the `/export-format` page | The new download options |

Its comment explains why export was kept out of the job system: it would have taken the
mushaf's one job and the user's one slot. Section 5 removes that reason.

---

## 8. Code changes: containers

**Django, new files**

| File | What it does |
|---|---|
| `api/services/jobs/container_dispatch.py` | `send_new_job_to_container(job_id)`: POST to the Worker, 10 s limit. If it fails, log it and call `send_new_job_to_celery` |
| `api/management/commands/run_job.py` | `run_job <job_id>`: calls `execute_job`. On SIGTERM it calls the existing `flag_running_jobs_of_worker`, so the job stops at its next page |
| `api/services/job_files/droplet_storage.py` | `DropletBackedStorage` (section 9) |
| `api/services/job_files/upload.py` | `upload_job_file(...)`: sends one file to the droplet |
| `api/views/job_files.py` | `PUT /api/internal/job-files/<path>`: receives it |
| `compose/production/django/start-container-job` | Opens the database tunnel, then `exec /entrypoint python manage.py run_job "$JOB_ID"` |

The tunnel opens *before* `/entrypoint`, which waits up to 30 s for Postgres.

**Django, existing files**

| File | Change |
|---|---|
| `config/settings.py` | `LONG_JOB_RUNNER` (empty: use `JOB_RUNNER`), `CONTAINER_JOB_SLOTS=20`, `MAX_CONTAINER_JOBS_PER_USER=5`, `JOBS_WORKER_URL`, `JOBS_WORKER_TOKEN`, `JOB_FILES_TOKEN`, `MEDIA_ORIGIN_URL` |
| `jobs/dispatch.py` | The `container` runner, and `choose_long_job_runner()` |
| The three long kinds | `job_runner = job_runner or choose_long_job_runner()`. The parameter already exists |
| The same three, and `jobs/execution.py` | `close_old_connections()` before each page and before the outcome (section 10) |
| `services/processing.py` | Sends the run log, and an aborted page's debug images, when the run ends |
| `compose/production/django/Dockerfile` | The start script and a pinned `cloudflared` |
| `.envs/.production.example/.django`, `DEPLOY.md` | The new settings, and the deploy order |

**Cloudflare, a new folder `jobs-worker/`**

| File | What it does |
|---|---|
| `cloudflare.config.ts` | The Worker, the Durable Object, and our production Dockerfile as the image, with `schedulingPolicy: "durable-object"` |
| `src/index.ts` | Checks the token. `POST /jobs/<id>` starts a job, `GET /jobs/<id>` says if it runs |
| `src/job-container.ts` | The Durable Object: starts one container |
| `src/container-env.ts` | Builds the container's environment |

**Four settings that are easy to miss in `job-container.ts`:**

- `setInactivityTimeout(6 hours)`, right after `start()`, and again in the constructor when
  the container is already running. Without it Cloudflare stops the container within
  minutes, because nothing keeps calling it. Six hours is the maximum. It is also the cost
  guard: a container that hangs costs at most about $0.80.
- `enableInternet: true`. The default is false.
- `instance: "standard-2"`. The default has 256 MB.
- `.jurisdiction("eu")` on the namespace, to stay near the droplet in Amsterdam.

---

## 9. Files a job borrows

```
read   job asks for pdf_file.path
         ├─ on local disk?  use it
         └─ missing?        GET https://<site>/media/<name>, keep it, use it

write  job saves a snapshot or a loose line image
         ├─ write to local disk
         └─ PUT /api/internal/job-files/<name>, the droplet writes it to /media
```

- Every place that reads `.path` keeps working, because the file really is local.
- `/media/` is already public, so reading needs no secret.
- The endpoint accepts a file only with the right token, for a job that is `running`, and
  only under that job's own folder, `run_debug/` or the run logs.
- The feature cache (`features-v*.npz`) is not copied. The container measures again what it
  needs: slower at the start of a batch, never wrong.
- An owner's export sends about 9,000 small images back, and `export.zip` reads as many
  label images. At a guessed 40 ms each, that is about 6 minutes each way. If it is too
  slow, send several at once.

**Run logs.** The live viewer reads a file on the droplet. For a container job the log
arrives when the run ends, so the viewer is empty until then. The page counter stays live.
The endpoint also prunes old logs, as `run_logs.allocate` does today.

**PDF uploads don't change.** The DNS records are "DNS only", so the 100 MB proxy limit
doesn't apply, and nginx allows 2 GB. If the records ever go behind Cloudflare's proxy,
uploads need this instead:

```
1. browser ─▶ Django   "I have a PDF"  ◀─ presigned link, 1 hour
2. browser ─▶ R2       PUT uploads/<uuid>.pdf      (one PUT, up to 5 GiB)
3. browser ─▶ Django   "done"
4. Django copies it from R2, then does what create_mushaf does today
```

---

## 10. The database link

All options end the same way, with Postgres on `127.0.0.1:5432` *inside* the container. So
only `start-container-job` knows which one is in use, and changing it is one script.

| | How | For | Against |
|---|---|---|---|
| **A. Tunnel + Access** (default) | `cloudflared` as a compose service; `cloudflared access tcp` in the container with a service token | No port opened. The token can be revoked in one click. Documented | Cloudflare may close long WebSocket connections when it updates its servers |
| **B. SSH tunnel** | A key allowed to forward to Postgres and nothing else (`restrict`, `permitopen`) | No Cloudflare product. Plain TCP | Postgres must also listen on the droplet's `127.0.0.1`. Port 22 must accept any address |
| **C. Public Postgres** | TLS and a client certificate | Fewest parts | The database port faces the internet, and I found no fixed container address to allow |

**Workers VPC can't do it directly.** It is reached from Worker code, and a container can
route only HTTP and HTTPS through its Worker.

Ayat and export hold the connection for minutes. Only the word batch needs it for hours.

**A dropped connection must not kill the job.** Django reopens connections between web
requests, but a job is one long call. With `close_old_connections()` before each page,
every page starts on a fresh connection, and a drop between pages is never noticed. A drop
in the *middle* of a page can still end the run. The finished pages are kept.

**Use a separate Postgres user, `satr_jobs`:** it reads and writes rows but can't change
tables.

**Watch the distance.** 40 queries a page at 20 ms each adds 0.8 s a page. Phase 1 measures
the real number.

---

## 11. Secrets and Cloudflare setup

| Secret | Lives in | Protects |
|---|---|---|
| `JOBS_WORKER_TOKEN` | the droplet's `.django`, Worker secret | starting jobs |
| `JOB_FILES_TOKEN` | the droplet's `.django`, Worker secret | sending files to the droplet |
| `R2_*` keys | the droplet's `.django` (already there, unused), Worker secret | the export copies |
| `satr_jobs` password | Postgres, Worker secret | the database |
| Access service token, or SSH key | Worker secret | the road to the database |
| Tunnel token | a new file in `.envs/.production/` | the droplet's end of the tunnel |

The Worker passes them to the container as environment variables at start. The image holds
none. Give the container its **own random `SECRET_KEY`**: settings demand a value, and jobs
sign nothing with it.

**Setup,** in the account that holds `quran-tools.org` and the `satr-media` bucket:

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

**Phase 1: test the link.** Throwaway. A bare Worker and one container with our image. It
opens the database link, runs a small query every few seconds for 4 hours, and logs every
drop. Try A, then B if A drops.
*Pass:* no drop, or only drops that a reconnect repairs, and the container is still up at
the end.
*Fail on both:* stop, and resize the droplet. Phase 2 is still worth building.

**Phase 2: export as a job, with copies.** It runs on Celery, on the droplet. That has one
job slot, so a visitor's export would make everyone else wait. Keep `MAX_VISITOR_EXPORTS=0`
in production (no visitor button) until Phase 5.
*Pass:* two exports with different settings give two downloads. Ayat cancels a running
export. Locally, a visitor can make a copy when there is none.
Then run one export for each published mushaf, so that no gallery page loses its download.

**Phase 3: containers, the Django side,** merged with `LONG_JOB_RUNNER` empty.
*Pass:* production behaves exactly as before.

**Phase 4: the Worker,** deployed. Nothing calls it yet except you: from `manage.py shell`,
start a one-page job with `job_runner="container"`.
*Pass:* it completes, and its files are on the site.

**Phase 5: rollout.**

1. Set `LONG_JOB_RUNNER=container` and run `docker compose up -d django`.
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
| Container without Cloudflare | a compose profile that runs `/start-container-job` against the local stack, no tunnel | the start script, files, SIGTERM |
| Worker and container together | `cf dev` in `jobs-worker/` | the token, the environment |

---

## 13. Going back, deploys, monitoring

| Going back | How |
|---|---|
| By itself | The Worker doesn't answer: the job goes to Celery on the droplet |
| By hand | Empty `LONG_JOB_RUNNER`, `docker compose up -d django`. Running containers finish, or are cancelled from the app |
| For good | Delete the Worker, the tunnel and the `satr_jobs` user. The export copies stay in R2 |

`celeryworker` stays for good: it has the short jobs, and it is the fallback.

**Deploys get one more rule.** A running container keeps the old code. So wait for
container jobs to finish (or cancel them), then build, migrate, `up -d`, `cf deploy`, all
from the same commit.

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
  Finished pages are kept, and a word batch started again skips them. An interrupted export
  starts over.
- **A batch longer than 6 hours is cut off.** At 12 s a page it takes 2. If it ever comes
  near 6, run it in two ranges.
- **Beta.** The scheduling policy may change under us. `jobs-worker/` is small, and the
  fallback does not depend on it.
- **Memory is 40% of the price.** If Phase 5 shows that jobs fit in 3 GiB, a custom size
  costs about $0.10 an hour instead of $0.13.

**Later, if single pages start to queue on the droplet: a warm container.** After its job,
the container waits 10 minutes for the next page of the same mushaf. The first page is
slow, the rest are not. Waiting costs about $0.06 an hour, because an idle core is free and
only the memory is billed.

---

## 15. Still open

Answer by number, or say "defaults".

| | Choice | Default, and why | The other way |
|---|---|---|---|
| **E1** | Who may make a copy from the gallery | **Anyone, signed in or not,** with at most 3 visitor exports running at once. Each copy is made once and shared, so the cost is bounded | Signed-in users only: safer, but it stops exactly the visitor who only wants a file |
| **E2** | When a visitor may make one | **Only when the mushaf has none,** as you said | Any missing choice of settings: more useful to a visitor who needs 300 DPI and finds only 200. At most 12 copies a mushaf, at a few cents each |
| **E3** | A copy older than the latest edits | **Still offered, marked as older.** The owner can export again | Hidden until it is made again: never old, but the download disappears after every edit |
| **E4** | "Without images" and "without maps" on `export.zip` | **Only for a single page.** A whole-mushaf copy always has both, and the format page says so | Kept for the whole mushaf, built on request: nothing changes for apps that use it, but the droplet does that work for every download |
| **E5** | Where the export copies live | **R2.** No download load on the droplet, and its 50 GB disk doesn't fill | The droplet: no new package or keys, nginx sends the files. Room for a few dozen copies at most |
| **C3** | Database link | **Tunnel + Access,** if Phase 1 passes | SSH: likely steadier for long connections, needs port 22 open |
| **C8** | The log of a container job | **Arrives when the run ends** | Sent every minute: the viewer stays live, a little more code |
| **C9** | The Worker can't be reached | **Fall back to Celery** | Answer 503: the droplet stays free, the user has to retry |

---

## 16. Checked and not checked

**Checked** on 2026-12-23, in the code or the official docs: the code paths named here;
which account has the bucket; Containers prices, sizes, the 6-hour limit and HTTP-only
routing; R2 prices from January 2027; DigitalOcean prices. Containers left beta in
[April 2026](https://developers.cloudflare.com/changelog/post/2026-04-13-containers-sandbox-ga/),
but the scheduling policy used here has not.

**Not checked:**

- **The job times.** Ayat (up to 40 minutes on a CPU) and words (12 s a page) are your
  numbers, from your machine. The 14 minutes for export is an older measurement, and does
  not include `export.zip`. Costs scale with them.
- Neither database link was tried from a container.
- The size of a stored `export.zip` with images and maps.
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
