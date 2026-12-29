import { fileURLToPath } from "node:url";
import { defineConfig } from "vitest/config";

// The tests run in Node, with a stand-in for Cloudflare's own module.
export default defineConfig({
  resolve: {
    alias: { "cloudflare:workers": fileURLToPath(new URL("./tests/cloudflare-workers.ts", import.meta.url)) },
  },
  test: { include: ["tests/*.test.ts"] },
});
