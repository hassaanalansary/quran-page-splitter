import { DurableObject } from "cloudflare:workers";

import { buildContainerEnv, type Link } from "./container-env.ts";

const REPORT_PORT = 8080;

/** How long the container may live with nobody calling this object. 6 hours is the maximum
 *  Cloudflare allows. Without it the container is stopped within minutes. */
const INACTIVITY_TIMEOUT_MS = 6 * 60 * 60 * 1000;

/** Owns the one container of the test, as the real Worker will own one container per job. */
export class LinkTest extends DurableObject<Env> {
  constructor(ctx: DurableObjectState, env: Env) {
    super(ctx, env);
    // A restarted object starts without a timeout, while its container may still run.
    if (this.container.running) {
      void ctx.blockConcurrencyWhile(() => this.container.setInactivityTimeout(INACTIVITY_TIMEOUT_MS));
      this.recordHowContainerEnds();
    }
  }

  async startTest(link: Link, hours: number) {
    if (this.container.running) {
      return { started: false, reason: "A test is running. Stop it first." };
    }
    this.container.start({
      image: this.container.images.base,
      instance: "basic",
      enableInternet: true,
      env: buildContainerEnv(this.env, link, hours),
    });
    await this.container.setInactivityTimeout(INACTIVITY_TIMEOUT_MS);
    await this.ctx.storage.deleteAll();
    await this.ctx.storage.put("startedAt", new Date().toISOString());
    this.recordHowContainerEnds();
    return { started: true, link, hours };
  }

  async readReport() {
    const startedAt = await this.ctx.storage.get<string>("startedAt");
    if (!this.container.running) {
      return { running: false, startedAt, ended: await this.ctx.storage.get<string>("ended") };
    }
    try {
      const response = await this.container.getTcpPort(REPORT_PORT).fetch("http://container/");
      return { running: true, startedAt, report: await response.json<Record<string, unknown>>() };
    } catch (error) {
      return { running: true, startedAt, error: `No report yet: ${String(error)}` };
    }
  }

  async stopTest() {
    await this.container.destroy();
    return { stopped: true };
  }

  private get container(): Container {
    if (!this.ctx.container) {
      throw new Error("No container is configured for this Durable Object");
    }
    return this.ctx.container;
  }

  private recordHowContainerEnds() {
    const saveEnding = (how: string) => this.ctx.storage.put("ended", `${new Date().toISOString()} ${how}`);
    this.container.monitor().then(
      () => saveEnding("exited normally"),
      (error) => saveEnding(String(error)),
    );
  }
}
