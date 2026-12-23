import { cloudflare } from "@cloudflare/vite-plugin";
import { defineConfig } from "vite";

// `cf deploy` builds the Worker with this. Its settings are in cloudflare.config.ts.
export default defineConfig({ plugins: [cloudflare()] });
