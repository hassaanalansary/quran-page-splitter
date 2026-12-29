# Commands for the local Docker stack (docker-compose.local.yml).
# `just` alone lists them. The production server is deployed by hand: see DEPLOY.md.

export COMPOSE_FILE := "docker-compose.local.yml"
# The containers run as you, so the files they write under backend/ belong to you.
export HOST_UID := `id -u`
export HOST_GID := `id -g`

# List the recipes.
default:
    @just --list --unsorted

# Build the images. Needed once, and again when backend/uv.lock changes.
build *args:
    docker compose build {{args}}

# Start Django, the worker, Postgres and Redis in the background.
up:
    docker compose up -d --remove-orphans

# Stop the stack. The database is kept.
down:
    docker compose down

# Stop the stack and DELETE its volumes: the database is gone.
prune *args:
    docker compose down -v {{args}}

# Follow the logs of every service, or of the ones named: `just logs celeryworker`.
logs *args:
    docker compose logs -f {{args}}

# Run a manage.py command: `just manage migrate`, `just manage shell`.
manage +args:
    docker compose run --rm django python manage.py {{args}}

# `exec` starts a command without the image's entrypoint, and the entrypoint is what
# sets DATABASE_URL. Without it, manage.py would read the localhost address in
# backend/.env and find no database there. So the shell is started through it.

# Open bash inside the django container.
shell:
    docker compose exec django /entrypoint bash

# Open psql inside the postgres container, as the right user on the right database.
psql:
    docker compose exec postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB"'

# Open redis-cli inside the redis container.
redis-cli:
    docker compose exec redis redis-cli

# Run npm in frontend/, on the host: `just npm run dev`, `just npm install`.
npm *args:
    cd frontend && npm {{args}}

# The backend's static checks, inside the django container. Both run, even when the first one fails.
check:
    docker compose run --rm django sh -c 'ruff check .; ruff=$?; python -m mypy .; mypy=$?; exit $((ruff + mypy))'

# The frontend's static checks, on the host.
check-frontend:
    cd frontend && npx tsc --noEmit && npm run lint

# The jobs Worker's types and tests, on the host.
check-jobs-worker:
    cd jobs-worker && npm run check && npm test

# Deploy the jobs Worker and both of its images to Cloudflare, from the commit you are on (DEPLOY.md).
deploy-jobs-worker:
    cd jobs-worker && npm run deploy

# The tests get threads and an in-memory cache, not the stack's worker and Redis: a
# test must never send a job to the real worker, and never count against the real
# rate limits.

# The backend tests, inside the django container: `just test`, `just test api.tests.test_job_queue`.
test *args:
    docker compose run --rm -e JOB_RUNNER=thread -e LONG_JOB_RUNNER= -e CACHE_URL=locmemcache:// django python manage.py test --parallel 4 {{args}}

# Dump the database to a file on the host: `just dump-db quran.dump`.
dump-db file:
    docker compose exec postgres backup transfer.dump
    docker compose cp postgres:/backups/transfer.dump "{{file}}"

# REPLACE the database with a dump (`pg_dump -Fc`), then migrate it: `just restore-db quran.dump`.
restore-db file:
    docker compose cp "{{file}}" postgres:/backups/transfer.dump
    docker compose exec postgres restore transfer.dump
    docker compose run --rm django python manage.py migrate

# A trial of what runs in a Cloudflare Container. Stop the worker first, or it takes the
# job: `docker compose stop celeryworker`. Then start a job in the app, and run this.

# Run the job that waits longest in a container of its own. It fails until the files are in R2.
run-queued-job-in-container:
    #!/usr/bin/env bash
    set -euo pipefail
    job_id=$(echo "SELECT id FROM process_job WHERE state = 'queued' ORDER BY requested_at LIMIT 1" \
      | docker compose exec -T postgres sh -c 'psql -tA -U "$POSTGRES_USER" -d "$POSTGRES_DB"')
    if [ -z "$job_id" ]; then
      echo "No job is waiting. Stop the worker (docker compose stop celeryworker), then start a job in the app."
      exit 1
    fi
    JOB_ID="$job_id" docker compose run --build --rm jobcontainer

# Draw the pages of a PDF with the image that Cloudflare will run: `just draw-pages some.pdf /tmp/drawn-pages`.
draw-pages pdf folder:
    #!/usr/bin/env bash
    set -euo pipefail
    export COMPOSE_FILE=docker-compose.page-drawer.yml
    mkdir -p "{{folder}}"
    export PDF_PATH=$(realpath "{{pdf}}") PAGES_FOLDER=$(realpath "{{folder}}")
    export PDF_SHA256=$(sha256sum "$PDF_PATH" | cut -d' ' -f1)
    trap 'docker compose down' EXIT
    docker compose run --build --rm pagedrawer

# Start Flower, a page that shows the worker and its tasks: http://localhost:5555
flower:
    docker compose --profile tools up -d flower
