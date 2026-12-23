# Moving the processing jobs to Cloudflare Containers

A plan, not a build. Written 2026-12-23. Nothing here is implemented.

Open choices are marked **C1…C9**. They are listed once, with a default for each, in
[section 15](#15-choices-to-make). What was checked and what was not is in
[section 16](#16-checked-and-not-checked).

---

## 1. The short version

- **It fits the code well.** A job is a `ProcessJob` row and only its id is handed over,
  so a container that can reach Postgres can run one with the code we already have.
- **The hard part is not the code.** It is one database connection held open for hours
  between Cloudflare and the droplet. Test that first (Phase 1).
- **There is a cheaper first step with no code at all:** resize the droplet while the
  heavy work lasts, then size it back down (section 2).

**Recommendation:** measure (Phase 0), resize for the heavy start, and build Containers
only when one of the triggers in section 2 is true. The phases are cut so that stopping
after any of them loses nothing.

---

## 2. Deciding: Containers or a bigger droplet

| | Fixed per month | While jobs run | Code change |
|---|---|---|---|
| Today: 1 vCPU, 2 GB | $12 | nothing more | none |
| Droplet 2 vCPU, 4 GB | $24 | nothing more | none |
| Droplet 4 vCPU, 8 GB | $48 ($0.071/hour) | nothing more | none |
| Containers + today's droplet | $17 | about $0.13 per job-hour | this plan |

A **job-hour** is one job running for one hour. Two jobs side by side for an hour are two.

```
job-hours a month

0 ─────────────── 60 ───────────────── 246 ───────────────▶
  Containers cost    Containers cost      Containers cost
  less than either   more than the        more than the
  bigger droplet     2 vCPU droplet       4 vCPU droplet too
```

But a droplet can be large for only part of a month. One week on the 4 vCPU plan costs
about **$9** more than today's plan, and gives four job slots for all 168 hours.

**What a resize costs you:** the droplet is off while it happens. DigitalOcean says to
allow up to a minute per GB of used disk, usually less. Choose **CPU and RAM only**: a
resize that also grows the disk can never be undone. Then set `JOB_WORKER_SLOTS=4`.

**Build Containers when one of these is true:**

1. Heavy work arrives at random times, all year, and resizing by hand is a nuisance.
2. The site is slow for visitors whenever a job runs, even on a bigger droplet.
3. More than four jobs often need to run at the same time.

**What Containers will not do:** make one job four times faster. The code has no
parallelism of its own, and a mushaf has one job at a time. More machines means more
*mushafs* at once. Phase 0 checks whether OpenCV uses extra cores by itself.

This is true of a bigger droplet too. And today each user may have **one** job at a time,
so one person working alone gains nothing from more slots until
`MAX_ACTIVE_JOBS_PER_USER` is raised.

### Questions for your friend

1. Have you kept a TCP connection open for hours from a Container? Did it drop?
2. How often were your long-running instances restarted by Cloudflare?
3. Have you used the `durable_object` scheduling policy? It is still in beta, and the
   older `default` policy is already deprecated.
4. For work that is heavy at first and rare later, would you build this, or resize?

---

## 3. What the check of the brief changed

| The brief said | What I found | Effect |
|---|---|---|
| $0.13 per job-hour, up to 4 vCPU / 12 GiB | $0.13 is the price of **1 vCPU / 6 GiB**. 4 vCPU / 12 GiB is about $0.19 with one busy core and $0.40 with four | Your $23 and $42 totals are right, for the small size |
| The R2 bucket is in your own account | `satr-media` is in the account that holds `quran-tools.org`. R2 is switched off in the other one | Build in the zone's account (**C5**) |
| Jobs write the line PNGs and exports | They don't. Export runs in the web request, one page at a time | Exports stay on the droplet's CPU, and R2 gains little today (**C2**) |
| R2 avoids the 100 MB upload limit | The limit doesn't apply today: the DNS records are "DNS only" and nginx allows 2 GB | Presigned upload is optional |
| Tunnel with Workers VPC for Postgres | Not directly. VPC is reached from Worker code, and a container can route only HTTP and HTTPS through its Worker | Use another link (section 7) |

---

## 4. The design

```
browser ──▶ droplet: traefik ▶ nginx ▶ django ──▶ postgres
                                │  ▲                 ▲
              1. POST /jobs/<id>│  │ 3. files        │ 2. SQL
                                ▼  │  (HTTPS)        │   (tunnel)
           Cloudflare:  Worker ▶ Durable Object ▶ container
                                 one per job       /start-container-job
```

1. Django creates the job row as today, then POSTs the **job id** to the Worker.
2. The Worker finds the Durable Object named after that id, which starts one container.
3. The container runs `execute_job(job_id)`: the same function the Celery worker calls.
4. It writes progress to the row, uploads its files and exits. Billing stops.

In Django terms: the Worker is a very small view, and the Durable Object is a row with a
method that owns one container.

**Status needs nothing new.** Progress, heartbeat, cancel and result already go through
`ProcessJob`, and the browser already polls it. The dead-job rules also hold. A container
that dies is marked `interrupted` after 300 s of silence. One that never starts is marked
after 600 s, or later if the droplet's own slots are busy, and the user can cancel it at
any moment.

**Which jobs move (C4):** the long ones, `detection` and `calibration_batch`. The short
ones, `calibration_page` and `library_rebuild`, stay on Celery: a new container would
first download a PDF of about 145 MB for a minute or two of work.

**What stays on the droplet:** page images, Export, `lines.zip`, `export.zip`. If these
are what hurts, Containers won't help, and a bigger droplet will.

---

## 5. Code changes

### Django: new files

| File | What it does |
|---|---|
| `api/services/jobs/container_dispatch.py` | `send_new_job_to_container(job_id)`: POST to the Worker with a 10 s limit. If it fails, log it and call `send_new_job_to_celery` (**C9**) |
| `api/management/commands/run_job.py` | `run_job <job_id>`: calls `execute_job(job_id, "container@<job_id>")`. On SIGTERM it calls the existing `flag_running_jobs_of_worker`, so the job stops at its next page |
| `api/services/job_files/droplet_storage.py` | `DropletBackedStorage`, a `FileSystemStorage` used only inside the container (section 6) |
| `api/services/job_files/upload.py` | `upload_job_file(...)`: sends one file to the droplet |
| `api/views/job_files.py` | `PUT /api/internal/job-files/<path>`: receives it |
| `compose/production/django/start-container-job` | Opens the database tunnel, then `exec /entrypoint python manage.py run_job "$JOB_ID"` |

The start script opens the tunnel *before* `/entrypoint`, because `/entrypoint` waits up
to 30 s for Postgres.

### Django: existing files

| File | Change |
|---|---|
| `config/settings.py` | `LONG_JOB_RUNNER` (empty: use `JOB_RUNNER`), `CONTAINER_JOB_SLOTS`, `JOBS_WORKER_URL`, `JOBS_WORKER_TOKEN`, `JOB_FILES_TOKEN`, `MEDIA_ORIGIN_URL`. The last one switches the storage class |
| `jobs/dispatch.py` | The `container` runner, and `choose_long_job_runner()`. `PROCESS_JOBS_INLINE` still wins, for the tests |
| `jobs/kinds/detection.py`, `calibration_batch.py` | One line each: `job_runner = job_runner or choose_long_job_runner()`. The parameter already exists |
| `jobs/admission.py` | For the `container` runner, compare with `CONTAINER_JOB_SLOTS` instead of `JOB_WORKER_SLOTS` |
| the same two kinds, and `jobs/execution.py` | `close_old_connections()` before each page and before the outcome is written (section 7) |
| `services/processing.py` | Upload the run log, and the debug images of an aborted page, when the run ends |
| `compose/production/django/Dockerfile` | Copy in the start script and a pinned `cloudflared` binary |
| `.envs/.production.example/.django`, `DEPLOY.md` | The new settings, and the deploy order |

No migration, no new Python package, no frontend change.

### Cloudflare: a new folder `jobs-worker/`

| File | What it does |
|---|---|
| `cloudflare.config.ts` | The Worker, the Durable Object, and the image: our production Dockerfile, build context at the repo root, `schedulingPolicy: "durable-object"` |
| `src/index.ts` | Checks the token; `POST /jobs/<id>` starts a job, `GET /jobs/<id>` says if it runs |
| `src/job-container.ts` | The Durable Object: starts, watches and stops one container |
| `src/container-env.ts` | Builds the environment passed to the container |

### The trap in `job-container.ts`

A container lives only while its Durable Object is awake, plus a timeout. Watching it with
`monitor()` keeps the object awake for **15 minutes at most**, and the longest timeout is
6 hours. A long batch would be cut off half way, with no error on our side.

The fix is an alarm that renews itself:

```
start ─▶ setInactivityTimeout(15 min) ─▶ alarm in 5 min
                 ▲                             │
                 └──── still running? ── yes ──┤
                                               └─ no: stop, no new alarm
```

The same alarm is the cost guard: a container older than `MAX_JOB_HOURS` (24) gets
SIGTERM, then `destroy()`.

Three more settings that are easy to miss: `enableInternet` is **false** by default,
`instance` is **`lite`** by default (256 MB), and the namespace needs
`.jurisdiction("eu")` to stay near the droplet in Amsterdam.

---

## 6. Files

The droplet stays the owner of the files (**C2**). The container borrows them.

```
read   job asks for pdf_file.path
         ├─ on local disk?  use it
         └─ missing?        GET https://<site>/media/<name>, keep it, use it

write  job saves a snapshot
         ├─ write to local disk
         └─ PUT /api/internal/job-files/<name>, the droplet writes it to /media
```

- Every place that reads `.path` keeps working, because the file really is local.
- PDFs and media are already public at `/media/`, so reading needs no secret.
- `upload_job_file` accepts a file only with the right token, for a job that is
  `running`, and only under that job's own folder, `run_debug/` or the run logs.
- The feature cache (`features-v*.npz`) is not copied. The container measures again what
  it needs: slower at the start of a batch, never wrong.

**Run logs (C8).** The live log viewer reads a file on the droplet. For a container job
the log arrives when the run ends, so the viewer is empty until then. The page counter
stays live. The endpoint must also prune old logs, as `run_logs.allocate` does today.

### Upload and download with R2 (Phase 5, optional)

Not needed for the jobs to move. Worth it when Export becomes a job, or when the droplet's
disk or bandwidth graph shows a need. It adds a second copy of every file, because the
droplet still renders pages from the PDF.

```
upload    1. browser ─▶ Django   "I have a PDF"  ◀─ presigned link, 1 hour
          2. browser ─▶ R2       PUT uploads/<uuid>.pdf      (one PUT, up to 5 GiB)
          3. browser ─▶ Django   "done"
          4. Django copies it from R2, then does what create_mushaf does today:
             sha256, reuse a stored twin, count pages, thumbnail, pdfs/<sha256>.pdf

download  build_media_url ─▶ https://files.quran-tools.org/<name>?v=…  (CDN)
```

- Work: a storage class that saves to disk **and** R2, a "finish upload" endpoint, the
  upload form, `boto3`, one `rclone` copy of the existing media.
- A lifecycle rule deletes `uploads/` after a day, for uploads nobody finished.
- The bucket is **public**. A database backup must never go there.

---

## 7. The database link

The container needs a private road to Postgres. All options end the same way, with
Postgres on `127.0.0.1:5432` *inside* the container, so only `start-container-job` knows
which one is in use. Changing your mind later is a change to one script.

| | How | For | Against |
|---|---|---|---|
| **A. Tunnel + Access** (default) | `cloudflared` as a compose service; `cloudflared access tcp` in the container with a service token | No port opened. The token can be revoked in one click. Documented | Cloudflare warns that long WebSocket connections may close |
| **B. SSH tunnel** | A key allowed to forward to Postgres and nothing else (`restrict`, `permitopen`) | No Cloudflare product. Plain TCP | Postgres must also listen on the droplet's `127.0.0.1`. Port 22 must accept any address |
| **C. Public Postgres** | TLS and a client certificate | Fewest parts | The database port faces the internet, and I found no fixed container address to allow |

Not recommended: Workers VPC through a custom WebSocket bridge (code to maintain), Mesh
inside the container (needs network rights I could not confirm), and an HTTP API in place
of the database (the services use the ORM everywhere, so it is a rewrite).

Test A and B in Phase 1. Keep the one that holds (**C3**).

**A dropped connection must not kill a six-hour job.** Django reopens connections between
web requests, but a job is one long call. So call `close_old_connections()` before each
page: every page then starts on a fresh connection, and a drop between pages is never
noticed. A drop in the *middle* of a page can still end the run. The finished pages are
kept, and Phase 1 shows how often it happens.

**Use a separate Postgres user, `satr_jobs`:** it can read and write rows, but not change
tables. If its password leaks, the damage is smaller.

**Watch the distance.** Each query now crosses the internet. 40 queries a page at 20 ms
each adds 0.8 s a page. Phase 1 measures the real number.

---

## 8. Secrets

| Secret | Lives in | Protects |
|---|---|---|
| `JOBS_WORKER_TOKEN` | the droplet's `.django`, Worker secret | starting jobs |
| `JOB_FILES_TOKEN` | the droplet's `.django`, Worker secret | uploading files to the droplet |
| `satr_jobs` password | Postgres, Worker secret | the database |
| Access service token, or SSH key | Worker secret | the road to the database |
| Tunnel token | a new file in `.envs/.production/` | the droplet's end of the tunnel |

- The Worker passes them to the container as environment variables at start. The image
  holds none: `.dockerignore` already leaves out `.envs` and `backend/.env`.
- Give the container its **own random `SECRET_KEY`**, not production's. Settings demand a
  value, and jobs sign nothing with it.
- It gets no Google, email or Redis settings.

---

## 9. Cloudflare setup

In the account that holds `quran-tools.org` (**C5**):

1. Add you as a member who can deploy Workers, or let the owner run the deploys.
2. Turn on **Workers Paid** ($5). This is where a card may be refused, so try it before
   writing any code. Zero Trust also asks for payment details, even on its free plan.
3. Set a billing alert.
4. For link A: create the tunnel, the hostname and an Access application that accepts
   only the service token. Its DNS record is proxied (orange cloud), which is right for a
   tunnel. The droplet's own records stay "DNS only", as `DEPLOY.md` says.
5. Put the secrets in the Worker, then run `cf deploy` from a machine with Docker. Not
   from the droplet, which is small for image builds.

---

## 10. Phases

Each phase has a test to pass before the next one starts.

**Phase 0: measure. No code.** On the droplet, at a quiet moment. `--rollback` undoes every
database write, and `--mushaf` names the one to use:

```bash
docker compose run --rm django python manage.py debug_process --mushaf <id> --pages 3-22 --rollback
```

```bash
docker compose run --rm django python manage.py debug_calibrate --mushaf <id> --page 15 --rollback
```

Note seconds per page, and peak memory from `docker stats`. Repeat on your own machine
with Docker limited to one CPU, then four.
*Pass:* you know the job-hours for one mushaf, and whether four cores help. Read section 2
again with real numbers. **This is the decision point.**

**Phase 1: throwaway test on Cloudflare.** A bare Worker and one container with our image.
It opens the database link, runs a small query every few seconds, and logs every drop.
Then, with one PDF copied in by hand, it runs the two commands of Phase 0.
*Pass:* six hours with no drop, or only drops that a reconnect repairs. The container
outlives the 15-minute limit. The pages per minute are worth the move.
*Fail on both A and B:* stop here and resize the droplet.

**Phase 2: the Django side,** merged with `LONG_JOB_RUNNER` empty.
*Pass:* the tests pass and production behaves exactly as before.

**Phase 3: the Worker,** deployed. Nothing calls it yet except you: from `manage.py shell`,
start a one-page job with `job_runner="container"`.
*Pass:* it completes, and its files are on the site.

**Phase 4: rollout** (section 12).

**Phase 5: R2, optional** (section 6).

---

## 11. Local development and testing

`just up` does not change: `LONG_JOB_RUNNER` is empty locally, so Celery runs everything.

| Level | How | Catches |
|---|---|---|
| Unit tests | `just test`, with the Worker call mocked | the Celery fallback, the slot limits, refused uploads, storage read and write, `run_job` on a cancelled job |
| Container without Cloudflare | a compose profile that runs `/start-container-job` against the local Postgres and Django, no tunnel | the start script, files, SIGTERM |
| Worker and container together | `cf dev` in `jobs-worker/` | the token, the alarm, the environment |

Local containers and deployed ones differ in Linux permissions, so level 3 does not
replace Phase 1.

---

## 12. Rollout and going back

1. Set `LONG_JOB_RUNNER=container` and run `docker compose up -d django`.
2. Run detection on a **copy** of a mushaf. Compare it with the same pages run on Celery.
3. Run a 20-page calibration batch. Cancel one half way, and check that it can be resumed.
4. Run one whole mushaf overnight.
5. Leave `celeryworker` running for good. It has the short jobs, and it is the fallback.

| Going back | How |
|---|---|
| By itself | The Worker doesn't answer: the job goes to Celery |
| By hand | Empty `LONG_JOB_RUNNER`, `docker compose up -d django`. Running containers finish, or are cancelled from the app |
| For good | Delete the Worker, the tunnel and the `satr_jobs` user |

**Deploys get one more rule.** A running container keeps the old code after a deploy. So:
wait for container jobs to finish (or cancel them), then build, migrate, `up -d`,
`cf deploy`, all from the same commit.

---

## 13. Monitoring

| Question | Where to look |
|---|---|
| Did a job die? | `ProcessJob` rows that are `interrupted`, with `claimed_by_worker` starting `container@` |
| Did a job fall back to Celery? | The warning in the Django log |
| Why did a container stop? | Worker logs: the Durable Object logs each start, exit code and alarm. Kept 7 days |
| Is one running that shouldn't be? | `GET /jobs/<id>`, or the Containers page in the dashboard |
| What does it cost? | The billing alert, and the usage page once a week in the first month |

---

## 14. Cost and limit risks

| Job-hours a month | 1 vCPU / 6 GiB, droplet and Workers Paid included |
|---|---|
| 0 | $17 |
| 50 | $23 |
| 200 | $42 |

- **A container that never stops** is the main money risk: about $3.10 a day. With
  `CONTAINER_JOB_SLOTS=4` and the 24-hour guard, the worst day is about $12.
- **Memory is 40% of the price.** If Phase 0 shows a job fits in 3 GiB, a custom size of
  1 vCPU / 3 GiB costs about $0.10 per job-hour (**C6**).
- **Restarts.** Cloudflare may restart a host at any time and promises no minimum run.
  Finished pages are kept, and the user starts the rest again.
- **Beta.** The scheduling policy may change under us. `jobs-worker/` is small, and the
  fallback does not depend on it.
- **Traffic is not a concern:** 1 TB a month out of Containers is included, and each job
  takes about 145 MB from the droplet's own allowance.

---

## 15. Choices to make

Answer by number.

| | Choice | Default, and why | The other way |
|---|---|---|---|
| **C1** | Build now, or resize first | **Resize first.** No code, and it fits "heavy at the start" | Build now: no downtime and no resizing by hand, but more parts to run |
| **C2** | Where job files live | **The droplet.** One endpoint, nothing to copy over | R2: needed once Export is a job. Costs a second copy and new upload code |
| **C3** | Database link | **Tunnel + Access,** if Phase 1 passes | SSH: likely steadier for long connections, needs port 22 open |
| **C4** | Which jobs move | **The two long ones** | All four: the droplet is fully free, but short jobs wait for a PDF download |
| **C5** | Which account | **The one with the domain.** The tunnel's hostname needs it | Yours: your own bill, but no domain, so only link B or C |
| **C6** | Container size | **1 vCPU / 6 GiB,** smaller after Phase 0 | 4 vCPU / 12 GiB: only if Phase 0 shows that four cores help |
| **C7** | Jobs at once | **4.** Caps the worst day at about $12. A fifth job is refused with 429 | 10: nobody is refused, worst day about $31 |
| **C8** | Live log | **At the end of the run** | Send it every minute: the viewer stays live, a little more code |
| **C9** | Worker unreachable | **Fall back to Celery** | Answer 503: the droplet stays free, the user has to retry |

---

## 16. Checked and not checked

**Checked** on 2026-12-23, in the code or the official docs: the job code paths named
here; which account has the bucket; Containers prices, sizes, the 15-minute and 6-hour
limits, HTTP-only routing through the Worker; DigitalOcean prices, resize rules and the
99.99% droplet SLA. Containers left beta in
[April 2026](https://developers.cloudflare.com/changelog/post/2026-04-13-containers-sandbox-ga/).

**Not checked:**

- No job was timed, on the droplet or in a container.
- Neither database link was tried from a container.
- I found no SLA page for Containers. That is not proof that there is none.
- That `quran-tools.org` is in the bucket's account comes from our setup notes. The
  dashboard will show it.

**Sources:**
[Containers pricing](https://developers.cloudflare.com/containers/platform/pricing/),
[limits](https://developers.cloudflare.com/containers/platform/limits/),
[container API](https://developers.cloudflare.com/containers/api/durable-object-container/),
[scheduling policy](https://developers.cloudflare.com/containers/configuration/scheduling-policy/),
[outbound traffic](https://developers.cloudflare.com/containers/configuration/outbound-traffic/),
[TCP over Access](https://developers.cloudflare.com/cloudflare-one/access-controls/applications/non-http/cloudflared-authentication/arbitrary-tcp/),
[R2 limits](https://developers.cloudflare.com/r2/platform/limits/),
[droplet prices](https://www.digitalocean.com/pricing/droplets),
[droplet resize](https://docs.digitalocean.com/products/droplets/how-to/resize/),
[droplet SLA](https://www.digitalocean.com/sla/cpu-droplets).
