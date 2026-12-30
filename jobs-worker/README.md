# The jobs Worker

Starts a Cloudflare Container for each long job of SATR, and for each PDF whose pages are to
be drawn. Setting it up, step by step: [DEPLOY.md, "Jobs in containers"](../DEPLOY.md#jobs-in-containers).

```
                     POST /jobs/<id>            ┌─ JobContainer <id> ─────▶ Django's image, one job
Django ─────────────▶ src/index.ts ─────────────┤
   ▲                 POST /drawings/<id>        └─ DrawingContainer <id> ─▶ the page-drawing image
   │                                                        ▲                       │
   │                                                        │              DrawingGateway ─▶ R2
   └── "it ended, start another one?" ──────────────────────┘
```

In Django's terms, `index.ts` is the view. A Durable Object is a row with methods, one for
each job, that lives as long as it is needed.

| File | What it does |
|---|---|
| `cloudflare.config.ts` | The settings: names, secrets, the bucket, the two images |
| `src/index.ts` | Checks the token, and asks the right object for a container. 202 means asked |
| `src/container-keeper.ts` | What both kinds share: one container at a time, watched, stopped when it hangs, and replaced when Django says so |
| `src/job-container.ts`, `src/job-env.ts` | A job's container, and its environment |
| `src/drawing-container.ts`, `src/drawing-task.ts` | A drawing's container, and what Django says about the PDF |
| `src/drawing-gateway.ts` | The only thing a drawing container can reach: its PDF, its pages, its reports |
| `src/django.ts` | The calls to Django (`backend/api/views/containers.py`) |

```bash
npm install
npm run check     # the types
npm test          # the rules, without Cloudflare
npm run deploy    # builds both images and deploys. Needs Docker, .secrets and a login
```

`cf dev` starts it on your machine, but answers 500: the EU restriction in `index.ts` does not
exist there. For a trial, take `.jurisdiction("eu")` out, and don't commit that.
