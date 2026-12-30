import { bindings, defineConfig, defineContainer, exports } from "cf/config";

import * as entrypoint from "./src/index.ts" with { type: "cf-worker" };

// Containers of this kind don't take over the Worker's `observability`. Without it here, nothing
// asks Cloudflare to keep what a container prints.
const KEEP_LOGS = { enabled: true };

// Both images are built from the repository's root, as docker-compose.production.yml does.
const REPOSITORY = "..";

/** Django itself, the image of the droplet. One container runs one long job. */
const jobContainer = defineContainer({
  name: "satr-jobs",
  observability: KEEP_LOGS,
  // The Durable Object picks the image and the size each time it starts a container.
  schedulingPolicy: "durable-object",
  images: {
    django: { dockerfile: "../compose/production/django/Dockerfile", buildContext: REPOSITORY },
  },
});

/** The small image without Django. One container draws the pages of one PDF. */
const drawingContainer = defineContainer({
  name: "satr-page-drawer",
  observability: KEEP_LOGS,
  schedulingPolicy: "durable-object",
  images: {
    pageDrawer: { dockerfile: "../compose/production/page-drawer/Dockerfile", buildContext: REPOSITORY },
  },
});

export default defineConfig({
  worker: {
    name: "satr-jobs",
    entrypoint,
    compatibilityDate: "2026-12-17",
    observability: { enabled: true },
    env: {
      // Where Django is. The Worker tells it how the containers end.
      SITE_URL: bindings.text("https://satr.quran-tools.org"),
      R2_BUCKET_NAME: bindings.text("satr-media"),
      R2_PUBLIC_DOMAIN: bindings.text("files.quran-tools.org"),
      // The same bucket, for the drawing containers, which have no keys of their own.
      FILES: bindings.r2({ name: "satr-media" }),

      // Values: the .secrets file (see .secrets.example).
      JOBS_WORKER_TOKEN: bindings.secret(),
      DATABASE_TUNNEL_HOSTNAME: bindings.secret(),
      TUNNEL_SERVICE_TOKEN_ID: bindings.secret(),
      TUNNEL_SERVICE_TOKEN_SECRET: bindings.secret(),
      POSTGRES_DB: bindings.secret(),
      POSTGRES_PASSWORD: bindings.secret(),
      R2_ENDPOINT_URL: bindings.secret(),
      R2_ACCESS_KEY_ID: bindings.secret(),
      R2_SECRET_ACCESS_KEY: bindings.secret(),
      SECRET_KEY: bindings.secret(),
    },
    // "sqlite" is where each object keeps its own few notes: its task, and how many containers
    // it lost. It is not SATR's database: the jobs work on the droplet's Postgres.
    exports: {
      JobContainer: exports.durableObject({ storage: "sqlite", container: jobContainer }),
      DrawingContainer: exports.durableObject({ storage: "sqlite", container: drawingContainer }),
    },
  },
  containers: [jobContainer, drawingContainer],
});
