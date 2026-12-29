import { vi } from "vitest";

/** A container that runs until the test ends it. */
export class PretendContainer {
  running = false;
  images = { django: "django@sha256:1", pageDrawer: "page-drawer@sha256:2" };
  starts: Record<string, unknown>[] = [];
  timeouts: number[] = [];
  interceptedHosts: string[] = [];
  private settleMonitor: { resolve: () => void; reject: (error: unknown) => void } | null = null;

  start(options: Record<string, unknown>) {
    this.starts.push(options);
    this.running = true;
  }

  monitor(): Promise<void> {
    return new Promise((resolve, reject) => {
      this.settleMonitor = { resolve, reject };
    });
  }

  async setInactivityTimeout(milliseconds: number) {
    this.timeouts.push(milliseconds);
  }

  async interceptOutboundHttp(host: string) {
    this.interceptedHosts.push(host);
  }

  async destroy() {
    this.end();
  }

  /** As the container's own process would end. */
  end(exitCode = 0) {
    this.running = false;
    if (exitCode === 0) {
      this.settleMonitor?.resolve();
    } else {
      this.settleMonitor?.reject(Object.assign(new Error(`exit code ${exitCode}`), { exitCode }));
    }
  }

  /** The object that watched it was restarted, so nobody hears of it. */
  endUnseen() {
    this.running = false;
    this.settleMonitor = null;
  }
}

export class PretendStorage {
  values = new Map<string, unknown>();
  alarmAt: number | null = null;

  async get(key: string) {
    return this.values.get(key);
  }
  async put(key: string | Record<string, unknown>, value?: unknown) {
    const entries = typeof key === "string" ? [[key, value] as const] : Object.entries(key);
    for (const [name, content] of entries) {
      this.values.set(name, content);
    }
  }
  async delete(key: string) {
    this.values.delete(key);
  }
  async deleteAll() {
    this.values.clear();
  }
  async setAlarm(at: number) {
    this.alarmAt = at;
  }
  async deleteAlarm() {
    this.alarmAt = null;
  }
}

export function makeContext() {
  const container = new PretendContainer();
  const storage = new PretendStorage();
  const ctx = {
    container,
    storage,
    waitUntil: () => undefined,
    blockConcurrencyWhile: (work: () => Promise<unknown>) => work(),
    exports: { DrawingGateway: vi.fn((options: unknown) => options) },
  };
  return { ctx, container, storage };
}

/** Lets everything that waits for a promise go on. */
export async function letItHappen() {
  for (let turn = 0; turn < 50; turn += 1) {
    await Promise.resolve();
  }
}
