# Deploying SATR with Docker

How to run the production stack on one Linux server. For work on your own machine see the *Docker* section of [README.md](README.md).

The files were built and run in the cloud, but never on a real server with a real domain. The first deploy is the first full test: see [What was not tested](#what-was-not-tested).

## What runs

```
 browser ─▶ traefik :80 / :443          HTTPS, the Let's Encrypt certificate
              │
              ▼
            nginx ── serves the React build, and /media until the files are in R2
              │ proxies /api /admin /static /_allauth /accounts
              ▼
           django :5000 (gunicorn) ──▶ postgres
              │
              └──▶ redis ──▶ celeryworker

 a job's container on Cloudflare ─▶ cloudflared ─▶ postgres      (optional)
```

| Service | What it does | Keeps its data in the volume |
|---|---|---|
| `traefik` | The only service with open ports: 80 and 443. Gets and renews the certificate, redirects http to https | `production_traefik` (the certificate) |
| `nginx` | Serves the React app, which is built into its image, and `/media`. Passes the rest to Django | – |
| `django` | The API and the admin, under gunicorn | `production_django_media`, `production_django_logs`, `production_django_local_copies` |
| `celeryworker` | Runs the processing jobs. Shares the volumes with `django` | the same three |
| `postgres` | The database, Postgres 18 | `production_postgres_data`, `production_postgres_data_backups` |
| `redis` | The job queue and the cache | `production_redis_data` |
| `cloudflared` | Optional. The tunnel from [the jobs in containers](#jobs-in-containers) to the database. It opens no port | – |

## What the server needs

- Linux with Docker Engine and the Compose plugin (`docker compose version` answers).
- A domain whose DNS record points at the server, set up as in [The domain](#the-domain). Let's Encrypt checks the domain over port 80, so the record must exist before the first start.
- Ports 80 and 443 open to the internet. No other port is published.
- `git`, to fetch the code.

## The domain

`quran-tools.org` is registered at Cloudflare, and Cloudflare serves its DNS. The app runs on `satr.quran-tools.org`, and the bare domain sends visitors there.

| Name | Type | Content | Proxy status | What it is |
|---|---|---|---|---|
| `satr.quran-tools.org` | A | `164.92.146.115` | DNS only | The app: `APP_DOMAIN` |
| `quran-tools.org` | A | `164.92.146.115` | DNS only | Redirects to the app: `REDIRECT_DOMAINS` |

To check that a record is live, look it up. It should print the server's address:

```bash
dig +short satr.quran-tools.org A
```

**Keep these records on "DNS only" (the grey cloud).** Two records are exceptions, because Cloudflare made them itself: the R2 bucket's own domain, and the database tunnel of the [jobs in containers](#jobs-in-containers). They stay proxied, and no browser of a visitor goes through them to this server. With Cloudflare's proxy on (the orange cloud), every request passes through Cloudflare first, and three things break:

- Cloudflare's free plan refuses any request over 100 MB, so a large mushaf PDF never reaches the server. nginx itself allows 2 GB.
- Cloudflare gives up on a request after 100 seconds, with error 524. Exports and bundles can take longer.
- Traefik proves the domain to Let's Encrypt over plain HTTP on port 80. Cloudflare's "Always Use HTTPS" breaks that check, and its "Flexible" SSL mode loops for ever against Traefik's own redirect.

**No AAAA record** unless ports 80 and 443 are open on the server's IPv6 address too. Let's Encrypt tries IPv6 first, and the certificate fails if nothing answers there.

**Only `APP_DOMAIN` reaches Django.** Traefik answers the names in `REDIRECT_DOMAINS` itself, with a temporary redirect to the same path on `APP_DOMAIN`. So the settings name the app's domain everywhere, and the bare domain in one place only:

| Where | Setting | Value |
|---|---|---|
| `.envs/.production/server.env` | `APP_DOMAIN` | `satr.quran-tools.org` |
| the same file | `REDIRECT_DOMAINS` | `quran-tools.org` |
| `.envs/.production/.django` | `ALLOWED_HOSTS` | `satr.quran-tools.org` |
| the same file | `CSRF_TRUSTED_ORIGINS` | `https://satr.quran-tools.org` |
| Google Cloud Console, if you use Google sign-in | Authorized redirect URI | `https://satr.quran-tools.org/_allauth/browser/v1/auth/provider/callback` |

One name for the app means one login session and one Google redirect address. It also keeps Django's one-year HSTS header, which covers subdomains, on `satr.quran-tools.org`, instead of binding every future subdomain of `quran-tools.org` to it. The redirect is temporary (302), so browsers do not remember it, and the bare domain can serve something of its own later.

**To add another name**, such as `www.quran-tools.org`: add its A record as above, add it to the list (`REDIRECT_DOMAINS=quran-tools.org,www.quran-tools.org`), and run `docker compose up -d traefik`. The redirect names share one certificate, separate from the app's: a name whose record is missing fails that certificate, never the app's.

## First deploy

**1. Get the code.**

```bash
git clone https://github.com/hassaanalansary/quran-page-splitter.git
```

```bash
cd quran-page-splitter
```

**2. Write the settings.** The real values live in `.envs/.production/`, which is gitignored and never leaves the server.

```bash
cp -r .envs/.production.example .envs/.production
```

Then edit the three files and replace every `CHANGE-ME`:

| File | What to set |
|---|---|
| `.envs/.production/server.env` | `APP_DOMAIN` (the domain, no scheme), `REDIRECT_DOMAINS` (optional) and `ACME_EMAIL`. [The domain](#the-domain) has this server's values |
| `.envs/.production/.django` | `SECRET_KEY`, `ALLOWED_HOSTS` (the same domain), `CSRF_TRUSTED_ORIGINS` (`https://` + the domain). Email and Google sign-in if you use them |
| `.envs/.production/.postgres` | `POSTGRES_PASSWORD`. Letters and digits only |

Each file says how to generate its secret.

**3. Tell Compose which files to use.** Do this in every new terminal, or put both lines in the server user's `~/.bashrc`.

```bash
export COMPOSE_FILE=docker-compose.production.yml
```

```bash
export COMPOSE_ENV_FILES=.envs/.production/server.env
```

**4. Build the images.** The nginx image builds the React app, so this takes a few minutes.

```bash
docker compose build
```

**5. Create the database tables.** This starts Postgres and Redis too.

```bash
docker compose run --rm django python manage.py migrate
```

**6. Fill the database.** Either load the Quran reference data into the empty database:

```bash
docker compose run --rm django python manage.py seed_quran
```

or bring your existing data instead: see [Moving your data to the server](#moving-your-data-to-the-server).

**7. Create an admin account, and name the site.**

```bash
docker compose run --rm django python manage.py createsuperuser
```

allauth puts the name of Django's site in the subject and greeting of every email it sends, and `migrate` creates that site as `example.com`:

```bash
docker compose run --rm django python manage.py shell -c "from django.contrib.sites.models import Site; Site.objects.update_or_create(id=1, defaults={'domain': 'satr.quran-tools.org', 'name': 'SATR'})"
```

**8. Start everything.**

```bash
docker compose up -d
```

**9. Check it.**

```bash
docker compose ps
```

Every service should be `running`. Then open `https://<your domain>`. The first request can take up to a minute while Traefik gets the certificate. Check these three, in this order:

1. The site answers on HTTPS, and `http://` redirects to it. Each name in `REDIRECT_DOMAINS` lands on it too: `https://quran-tools.org/` on `https://satr.quran-tools.org/`.
2. `https://<your domain>/admin/` shows the login page **with its styling**. A plain unstyled page means the static files are not served.
3. Upload a mushaf PDF. A `413` error means the PDF is over nginx's limit: see [Settings worth knowing](#settings-worth-knowing).

If the certificate does not arrive, read Traefik's log. The usual causes are a DNS record that does not point here yet, a record left on Cloudflare's proxy (the orange cloud), or a closed port 80.

```bash
docker compose logs traefik
```

## Deploying a new version

```bash
git pull
```

```bash
docker compose build
```

```bash
docker compose run --rm django python manage.py migrate
```

```bash
docker compose up -d
```

**With [jobs in containers](#jobs-in-containers) there is one more step.** They run the same code, from an image of their own. Before you start, wait for the long jobs to finish, or cancel them. After `up -d`, on your own machine and from the same commit:

```bash
just deploy-jobs-worker
```

`up -d` replaces only the containers whose image changed. When it replaces the worker, the worker asks its running jobs to stop at their next page and waits up to 10 minutes for them. Such a job ends as `cancelled` with a page to resume from. Jobs that were still waiting in the queue stay queued and start when the new worker is up.

## Moving the files to R2

Until this is done, every PDF and image is in the `production_django_media` volume and passes through this server. After it, they are in the R2 bucket: the browser sends a new PDF straight there, and loads images straight from there.

**Before.** The `R2_…` settings are in `.envs/.production/.django`, the bucket has its own domain, and its CORS rule lets the site's address use `GET`, `HEAD` and `PUT` with the header `Content-Type`. The new version is deployed as in [Deploying a new version](#deploying-a-new-version), with `FILES_IN_R2` not set.

1. See how much there is to copy. This copies nothing:

   ```bash
   docker compose run --rm django python manage.py copy_files --to r2 --dry-run
   ```

2. Copy. The site keeps working meanwhile. If it stops, or some files fail, run it again: it goes on with what is missing.

   ```bash
   docker compose run --rm django python manage.py copy_files --to r2
   ```

3. When no job is running, run step 2 once more, for the files made meanwhile. It takes seconds.

4. Set `FILES_IN_R2=true` in `.envs/.production/.django`, and start the services with it:

   ```bash
   docker compose up -d django celeryworker
   ```

5. Run step 2 a last time, for a file that was written between steps 3 and 4.

6. Optional: draw the pages of the PDFs that are there already, at about a second a page. Without it, a page is drawn when somebody first opens it.

   ```bash
   docker compose run --rm django python manage.py draw_page_images
   ```

Nothing is deleted from the media volume. Page images are not copied, in either direction: they are drawn again where they are missing.

**Going back.** Set `FILES_IN_R2=false`, run `docker compose up -d django celeryworker`, then bring back what was made or changed since the move:

```bash
docker compose run --rm django python manage.py copy_files --to disk
```

Between the two commands, a mushaf made after the move has no files. To avoid that, run the copy once before the change too.

`production_django_local_copies` holds the PDFs and snapshots of R2 that this server is working with. Nothing is lost when it is emptied.

## Jobs in containers

The long jobs (ayat, the word batch, exports) and the drawing of a new PDF's pages can run on Cloudflare, each in a container of its own. Why, and how it works: [docs/containers-migration-plan.md](docs/containers-migration-plan.md). The code of the Cloudflare side: [jobs-worker/](jobs-worker/README.md).

**Before.** The files are in R2 ([above](#moving-the-files-to-r2)), and the new version runs here with the two switches empty. Your own machine has Docker, Node 22 or newer and `just`. The Cloudflare account is the one that holds the domain and the bucket, and it has the **Workers Paid** plan ([Workers plans](https://dash.cloudflare.com/?to=/:account/workers/plans), $5 a month).

Do the steps in this order. The hostname of the database then never exists without its lock.

### 1. The database user (server)

The command is in the `postgres` image, so build and start the new version first ([Deploying a new version](#deploying-a-new-version)).

```bash
docker compose exec postgres create-jobs-user
```

It prints the password of `satr_jobs` once. Keep it for step 6. This user reads and writes rows, and cannot change a table. It sees no session and no login.

### 2. The key: a service token (dashboard)

1. **Zero Trust → Access controls → Service credentials → Service Tokens → Create Service Token**.
2. Name: `satr-jobs`. **Service Token Duration**: `Non-expiring`.
3. **Generate token**. Copy the **Client ID** and the **Client Secret** for step 6. The secret is shown only now.

### 3. The lock: an Access application (dashboard)

1. **Zero Trust → Access controls → Applications → Create new application → Self-hosted and private**.
2. **Add public hostname**. Subdomain `satr-db`, domain `quran-tools.org`, no path.
3. **Create new policy**. Name `satr-jobs containers`. **Action: Service Auth**, not Allow. Under **Include**: selector **Service Token**, value `satr-jobs`. Save the policy.
4. The policy is in the list of the application, and it is the only one. Leave the rest as it is, and select **Create**.

### 4. The way in: a tunnel (dashboard, then server)

1. **Networking → Tunnels → Create Tunnel**. Name: `satr-database`. **Create Tunnel**.
2. Under **Setup Environment** choose **Docker**. Don't run the command it shows. Copy only its token, the long text after `--token` that starts with `eyJ`.
3. On the server, write it into the file that Compose reads, and start the tunnel:

   ```bash
   nano .envs/.production/.cloudflared        # one line: TUNNEL_TOKEN=eyJ…
   echo "COMPOSE_PROFILES=tunnel" >> .envs/.production/server.env
   docker compose up -d cloudflared
   docker compose logs cloudflared            # "Registered tunnel connection", four times
   ```

4. Back in the dashboard the tunnel is connected: **Continue**.
5. In the tunnel: **Routes → Add route → Published application**. Subdomain `satr-db`, domain `quran-tools.org`, **Service URL** `tcp://postgres:5432`. **Add route**.

Cloudflare makes the DNS record itself, proxied (orange cloud). That is right for a tunnel. To see that the lock holds, open `https://satr-db.quran-tools.org` in a browser. You must get a page of Cloudflare that does not let you in.

### 5. The shared token (server)

In `.envs/.production/.django`. Make the token with `openssl rand -hex 32`:

```
JOBS_WORKER_TOKEN=<the token>
```

`JOBS_WORKER_URL` comes from step 6. Leave `LONG_JOB_RUNNER` and `PAGE_DRAWING_RUNNER` empty for now.

### 6. The Worker (your machine)

From the same commit as the server, in a new terminal:

```bash
cd jobs-worker
npm install
cp .secrets.example .secrets
```

Fill in `.secrets`. The file says where each value comes from. Then:

```bash
npx cf auth login
export CLOUDFLARE_ACCOUNT_ID=<what stands between https:// and the first dot in R2_ENDPOINT_URL>
npm run deploy
```

The first time takes a while: it builds two images and uploads them. At the end it prints the Worker's address, `https://satr-jobs.….workers.dev`. Put it into `.envs/.production/.django` on the server as `JOBS_WORKER_URL`, and start the services with it:

```bash
docker compose up -d django celeryworker
```

Check it from anywhere. Without the token it answers 401, and with it `{"running":false,"failures":0}`:

```bash
curl -i https://satr-jobs.….workers.dev/
curl -H "Authorization: Bearer <JOBS_WORKER_TOKEN>" https://satr-jobs.….workers.dev/jobs/00000000-0000-0000-0000-000000000000
```

### 7. One page, by hand

Wait about ten minutes after the first deploy: Cloudflare is still spreading the images. Copy a mushaf to your account in the gallery, so that nothing real changes. Then, on the server:

```bash
docker compose run --rm django python manage.py shell
```

```python
from api.models import Mushaf
from api.services.jobs.kinds.calibration_batch import start_calibration_batch_job

mushaf = Mushaf.objects.get(pk="<the id in the address of the copy>")
job = start_calibration_batch_job(mushaf, 5, 5, refresh=True, user=mushaf.owner, job_runner="container")
```

Page 5 must have been reviewed, and not confirmed in Ink. Look at the job until it ends:

```python
job.refresh_from_db(); print(job.state, job.runs_in_container, job.claimed_by_worker, job.error)
```

| It says | It means |
|---|---|
| `completed True container@…` | It works |
| `runs_in_container` is `False` | No container took it, so Celery did. `docker compose logs django celeryworker` says why |
| `interrupted` | Three containers were lost. Their logs: **Workers & Pages → Containers → satr-jobs → Logs** |

Then try an export of the copy the same way: `start_line_export_job(mushaf, reviewed_only=True, user=mushaf.owner, job_runner="container")`, from `api.services.jobs.kinds.line_export`.

### 8. Turn it on

First the drawing of new PDFs, then the jobs. In `.envs/.production/.django`:

```
PAGE_DRAWING_RUNNER=container
LONG_JOB_RUNNER=container
```

```bash
docker compose up -d django celeryworker
```

### What it does by itself

| What happens | What SATR does |
|---|---|
| The Worker does not answer within 10 seconds, or says no | The job runs on this server |
| No container took the job within 30 seconds | The same |
| A container is lost in the middle | Another one goes on from the next page. After three the job is `interrupted`, with a page to resume from |
| A container hangs | The Worker asks once a minute whether the job still moves. After 3 minutes of silence it stops the container, and another one goes on. So a container that does nothing is paid for 4 minutes at the most |
| Cloudflare takes a machine back | It gives 15 minutes' notice. The job stops after its page, and another container goes on. This is not counted as a loss |
| A drawing is silent for a while | This server draws the rest |

### Going back

Empty the switch in `.envs/.production/.django`, then `docker compose up -d django celeryworker`. New jobs run on this server again. A container that is still running finishes its job, unless you cancel it in the app.

To go back to the code from before containers, check out the older commit, build, and `up -d`. The database can stay as it is: the older code ignores the two new columns (`process_job.runs_in_container` and `dispatched_at`).

To remove it all: `npx cf workers delete satr-jobs --delete-containers` in `jobs-worker/`, take `COMPOSE_PROFILES=tunnel` out of `server.env`, `docker compose rm -sf cloudflared`, and delete the tunnel, the application and the service token in the dashboard.

## Moving your data to the server

Git carries neither the database nor the uploaded files.

**The database.** On the machine that has the data, make a dump in Postgres's custom format:

```bash
pg_dump -Fc -d quran -f quran.dump
```

Copy `quran.dump` to the server, then load it. **This replaces the server's database.**

```bash
docker compose up -d postgres
```

```bash
docker compose cp quran.dump postgres:/backups/quran.dump
```

```bash
docker compose exec postgres restore quran.dump
```

```bash
docker compose run --rm django python manage.py migrate
```

The last command matters: a dump from an older version of the code lacks the newer migrations. A dump restores into the same Postgres major version or a newer one, never an older one.

**The uploaded files.** Copy the old machine's `backend/media/` folder to the server as `media/`, then into the volume, and give the files to the user the app runs as:

```bash
docker compose up -d django
```

```bash
docker compose cp ./media/. django:/app/media/
```

```bash
docker compose exec --user root django chown -R django:django /app/media
```

## Backups

```bash
docker compose exec postgres backup
```

writes `/backups/backup_<date>.dump` into the `production_postgres_data_backups` volume. List them, and copy one off the server:

```bash
docker compose exec postgres backups
```

```bash
docker compose cp postgres:/backups/backup_2026_11_10T03_00_00.dump .
```

The volume is on the same disk as the database, so a backup that never leaves the server does not survive a lost disk. The uploaded files are not in the dump: back up the `production_django_media` volume too. Files in R2 are not on this disk, but nothing keeps a second copy of them either. **Never put a database backup in that bucket: it is public.**

Restore with the same `restore` command as above. It also gives `satr_jobs`, the user of the [jobs in containers](#jobs-in-containers), its rights back.

## Everyday commands

All of them need the two `export` lines of step 3.

| To do this | Run |
|---|---|
| Follow the logs of everything | `docker compose logs -f` |
| Follow one service | `docker compose logs -f celeryworker` |
| Run a `manage.py` command | `docker compose run --rm django python manage.py <command>` |
| Open the Django shell | `docker compose run --rm django python manage.py shell` |
| Open `psql` on the database | `docker compose exec postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB"'` |
| Open `redis-cli` | `docker compose exec redis redis-cli` |
| Open bash in the running web container | `docker compose exec django /entrypoint bash` |
| Stop everything, keep the data | `docker compose down` |

Use `run --rm` or `exec … /entrypoint …` for anything that touches the database. A bare `docker compose exec django python manage.py …` skips the image's entrypoint, which is what gives Django its database address, and fails with "connection refused".

The app's own log files are in the `production_django_logs` volume: `quran.log` from the web process, `worker.log` from the worker, and one file per run under `runs/`.

## Settings worth knowing

| Setting | Where | Default | What it does |
|---|---|---|---|
| `JOB_WORKER_SLOTS` | `.envs/.production/.django` | 2 | Jobs that run at once. The engines are CPU-bound: keep it at or under the number of CPU cores. Restart `django` and `celeryworker` after a change |
| `MAX_ACTIVE_JOBS_PER_USER` | the same file | 1 | Jobs one user may have queued or running |
| `MAX_QUEUED_JOBS` | the same file | 20 | Jobs that may wait for a slot |
| `MAX_ACTIVE_EXPORTS_PER_USER` | the same file | 2 | Exports one user may have queued or running, counted apart from the jobs above |
| `MAX_VISITOR_EXPORTS` | the same file | 0 | Exports the gallery's visitors may have running, all together. 0 means that visitors only download the copies there are. An export keeps one core busy for minutes |
| `LONG_JOB_RUNNER` | the same file | empty | `container` runs ayat, word batches and exports in Cloudflare Containers. Empty, every job runs on this server. See [Jobs in containers](#jobs-in-containers) |
| `PAGE_DRAWING_RUNNER` | the same file | empty | `container` draws the pages of a new PDF in a container of its own. Empty, the worker here draws them between the jobs |
| `CONTAINER_START_TIMEOUT_SECONDS` | the same file | 30 | How long a job waits for its container. After that it runs on this server |
| `JOBS_WORKER_URL`, `JOBS_WORKER_TOKEN` | the same file | unset | The Worker that starts the containers, and the token it asks for |
| `MAX_CONTAINER_JOBS_PER_USER`, `CONTAINER_JOB_SLOTS` | the same file | 5, 20 | Container jobs one user may have, and all users together. Exports count in the second only |
| `R2_BUCKET_NAME` and the other `R2_…` | the same file | unset | The bucket. Set, the finished export copies go there. Unset, they go to the media volume, where one full mushaf's copy can take over a gigabyte |
| `FILES_IN_R2` | the same file | `false` | Keeps every other file in the bucket too. Copy the files first: [Moving the files to R2](#moving-the-files-to-r2) |
| `KEEP_PAGE_IMAGES` | the same file | as `FILES_IN_R2` | Keeps the image of each PDF page once it is drawn, at a few MB a page. Off, every view draws the page again |
| `UPLOAD_PDFS_STRAIGHT_TO_R2` | the same file | as `FILES_IN_R2` | The browser sends a new PDF to the bucket itself. Off, it comes through this server |
| `MAX_PDF_MB` | the same file | 1024 | The largest PDF that may go straight to the bucket |
| `LOCAL_COPY_DAYS` | the same file | 7 | How long a file of the bucket stays on this disk after its last use |
| `GUNICORN_WORKERS`, `GUNICORN_THREADS` | the same file | 3, 4 | The web server's processes, and threads in each |
| `CONTAINER_SILENCE_TIMEOUT_SECONDS` | `.envs/.production/.django` | 180 | How long a container may do nothing before it is stopped, and another one goes on |
| `COMPOSE_PROFILES` | `.envs/.production/server.env` | empty | `tunnel` starts `cloudflared`, which the jobs in containers need |
| `client_max_body_size` | `compose/production/nginx/default.conf` | `2g` | The largest upload nginx lets through, for a PDF that comes through this server. Rebuild `nginx` after a change |
| `proxy_read_timeout` | the same file | `300s` | How long nginx waits for Django. Exports and bundles are the slow requests |
| `stop_grace_period` | `docker-compose.production.yml`, `celeryworker` | `10m` | How long a stopping worker may wait for a job to reach its next page |
| `respondingTimeouts.readTimeout` | `docker-compose.production.yml`, `traefik` | `30m` | How long Traefik may take to read one request, upload included. Traefik's own default of 60 seconds cuts off large PDF uploads with a 502. Run `docker compose up -d traefik` after a change |

After editing an env file, recreate the services that read it:

```bash
docker compose up -d --force-recreate django celeryworker
```

## Upgrading Postgres to a new major version

The image is pinned to one major version in `compose/production/postgres/Dockerfile`, and a newer major cannot read the old data folder. To move up:

1. Back up with the old image: `docker compose exec postgres backup before_upgrade.dump`, and copy the dump off the server.
2. Stop the stack: `docker compose down`.
3. Change the version in the Dockerfile and rebuild: `docker compose build postgres`.
4. Remove the old data volume. **Only after step 1 worked**: `docker volume rm <project>_production_postgres_data` (`docker volume ls` shows the full name).
5. Start Postgres, restore, migrate: the three commands of [Moving your data to the server](#moving-your-data-to-the-server), with `before_upgrade.dump`.

## What was not tested

The images were built and the stack was started in the cloud, on Linux, without a public domain. So these are untested:

- **The certificate.** Traefik asking Let's Encrypt for a certificate, and renewing it. It needs a real domain that points at the server.
- **The redirect names.** The `REDIRECT_DOMAINS` part of `compose/production/traefik/dynamic.yml` was only rendered outside Traefik and checked as YAML. Traefik has not read it yet, and the redirect names' certificate has never been issued.
- **A real mushaf.** Uploading a PDF of real size through Traefik and nginx, and a whole-mushaf run in the worker.
- **A deploy over a running stack**, with a job in flight.
- **Email and Google sign-in** from the production domain.
- **Jobs in containers.** The Worker ran on a developer's machine with real containers and a stand-in for Django. A whole job, from the Worker through the tunnel to the database and R2, has not run yet: [step 7](#7-one-page-by-hand) is its first test.

[docs/CELERY_DOCKER_HANDOFF.md](docs/CELERY_DOCKER_HANDOFF.md) lists what was checked, and how.
