# Container link test

Phase 1 of [the containers plan](../../docs/containers-migration-plan.md#12-phases). It
answers one question: can a Cloudflare container hold a connection to the droplet's
database for 4 hours? Delete this folder when that is answered.

```
Worker ─▶ Durable Object ─▶ container ══ link A or B ══▶ droplet ─▶ postgres
                              two connections held open, a small query on each
```

Two links to try. **Do A first, and B only if A fails.**

## 1. The database user (on the droplet)

It can log in and read no table. Make a password with `openssl rand -hex 24`, open `psql`,
and type:

```sql
CREATE ROLE link_test LOGIN CONNECTION LIMIT 5;
\password link_test
```

## 2a. Link A: Tunnel + Access

In the Cloudflare dashboard, in this order, so that the hostname is never open:

1. **Zero Trust → Access controls → Service credentials**: create a service token. Its
   secret is shown once.
2. **Access controls → Applications**: add a self-hosted application for
   `link-test.<your domain>`, with one policy: action **Service Auth**, include that token.
3. **Networking → Tunnels**: create a tunnel and copy its token. Add a published
   application: the same hostname, service `tcp://postgres:5432`.

On the droplet, copy `droplet/tunnel.yml` into the project folder, then:

```bash
echo "TUNNEL_TOKEN=<the tunnel's token>" > .envs/.production/.link-test
docker compose -f docker-compose.production.yml -f tunnel.yml up -d --no-deps link-test-tunnel
```

## 2b. Link B: SSH

First add `openssh-client` to `container/Dockerfile`: the line is there in a comment.

Port 22 must accept any address, because a container has no fixed one. On your machine:

```bash
ssh-keygen -t ed25519 -N "" -f link-test-key
```

On the droplet, as root:

```bash
adduser --disabled-password --gecos "" link-test
install -d -m 700 -o link-test -g link-test /home/link-test/.ssh
nano /home/link-test/.ssh/authorized_keys
```

One line. It lets the key reach the database's port, and nothing else:

```
restrict,port-forwarding,command="/bin/false",permitopen="127.0.0.1:55432" ssh-ed25519 AAAA…
```

Copy `droplet/ssh-port.yml` into the project folder, then:

```bash
docker compose -f docker-compose.production.yml -f ssh-port.yml up -d --no-deps link-test-port
```

## 3. Deploy (on your machine, with Docker running)

Needs the Workers Paid plan. If your login sees more than one Cloudflare account, first
`export CLOUDFLARE_ACCOUNT_ID=<the one that holds the domain>`.

```bash
npm install
cp .secrets.example .secrets    # and fill it in
npx cf auth login
npm run deploy
```

## 4. Run

First 6 minutes, to see that the link opens. Then the real one.

```bash
curl -X POST -H "Authorization: Bearer $TEST_TOKEN" "$URL/start?link=access&hours=0.1"
curl -H "Authorization: Bearer $TEST_TOKEN" "$URL/report"
curl -X POST -H "Authorization: Bearer $TEST_TOKEN" "$URL/stop"

curl -X POST -H "Authorization: Bearer $TEST_TOKEN" "$URL/start?link=access&hours=4"
```

**Leave the long one alone until it ends.** Asking for the report keeps the container awake,
and whether it stays up by itself is part of the test. The report is there from hour 4 to
about hour 6. Every drop is also in the Worker's logs in the dashboard.

## 5. Read the report

| | Meaning |
|---|---|
| `running: false` before the 4 hours ended | Cloudflare stopped the container. `ended` says why. **Fail** |
| `verdict` | `pass`: no drop, or each one repaired within a minute |
| `busy`, `quiet` | A query every 5 seconds, and one every 3 minutes: does the road close a silent connection? |
| `drops[].query_hung` | The link froze instead of closing. The real job then needs a time limit on its queries too |
| `query_ms`, `connect_ms` | The distance to the droplet. A page makes about 40 queries |

## 6. Clean up

```bash
npx cf workers delete satr-link-test --delete-containers
```

On the droplet (for link B: `ssh-port.yml` and `link-test-port`, then `deluser
--remove-home link-test`):

```bash
docker compose -f docker-compose.production.yml -f tunnel.yml rm -sf link-test-tunnel
rm tunnel.yml .envs/.production/.link-test
```

Then `DROP ROLE link_test;` in `psql`. In the dashboard, delete the tunnel, the Access
application and the service token.
