import { bindings, defineConfig, defineContainer, exports } from "cf/config";

import * as entrypoint from "./src/index.ts" with { type: "cf-worker" };

const linkTestContainer = defineContainer({
  name: "satr-link-test",
  // The Durable Object picks the image and the size each time it starts a container.
  schedulingPolicy: "durable-object",
  images: { base: { dockerfile: "./container/Dockerfile" } },
});

export default defineConfig({
  worker: {
    name: "satr-link-test",
    entrypoint,
    compatibilityDate: "2026-12-17",
    observability: { enabled: true },
    env: {
      // Values: the .secrets file (see .secrets.example).
      TEST_TOKEN: bindings.secret(),
      DB_NAME: bindings.secret(),
      DB_PASSWORD: bindings.secret(),
      ACCESS_HOSTNAME: bindings.secret(),
      ACCESS_CLIENT_ID: bindings.secret(),
      ACCESS_CLIENT_SECRET: bindings.secret(),
      SSH_TARGET: bindings.secret(),
      SSH_HOST_KEY: bindings.secret(),
      SSH_PRIVATE_KEY_BASE64: bindings.secret(),
    },
    exports: {
      LinkTest: exports.durableObject({ storage: "sqlite", container: linkTestContainer }),
    },
  },
  containers: [linkTestContainer],
});
