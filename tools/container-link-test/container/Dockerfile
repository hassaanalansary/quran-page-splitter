# The test's container: Python, a Postgres driver, and link A's way to reach the droplet.
FROM docker.io/cloudflare/cloudflared:2026.12.2 AS cloudflared

FROM docker.io/python:3.13.13-slim-bookworm
# Link B also needs openssh-client. To test it, add this line:
#   RUN apt-get update && apt-get install -y --no-install-recommends openssh-client
RUN pip install --no-cache-dir "psycopg[binary]==3.3.4"
COPY --from=cloudflared /usr/local/bin/cloudflared /usr/local/bin/cloudflared

WORKDIR /link-test
COPY . .
RUN sed -i 's/\r$//g' start keep-link-open && chmod +x start keep-link-open
CMD ["./start"]
