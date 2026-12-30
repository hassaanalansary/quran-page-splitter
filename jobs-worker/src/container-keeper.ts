import { DurableObject } from "cloudflare:workers";

import { askDjangoWhetherContainerWorks, askDjangoWhetherToStartAgain } from "./django.ts";

/** What a container is for. It starts with the id that Django gave the job or the drawing. */
export interface Task {
  id: string;
}

/** Written down when a container ends, until Django has said what to do about it. */
interface Ending {
  reason: string;
  at: number;
}

/** This is not about a container that does nothing: `stopContainerThatHangs` is. "Inactive"
 *  is what Cloudflare calls this object while nobody sends it a request, which is all the time
 *  that its container works. So a job of two hours needs more than two hours here. Six are the
 *  most that Cloudflare allows. A container that is done ends by itself, at once. */
const INACTIVITY_TIMEOUT_MS = 6 * 60 * 60 * 1000;

/** How old a container may get, even one that works. No job takes this long. */
const MAX_AGE_MS = 6 * 60 * 60 * 1000;

/** How often this object looks after its container: whether it still runs, because nobody
 *  hears of an end while the object is restarted, and whether anything moves in it. */
const LOOK_AGAIN_MS = 60 * 1000;
const ASK_DJANGO_AGAIN_MS = 10 * 1000;

/** By then Django has given the job up by itself (JOB_HEARTBEAT_TIMEOUT_SECONDS). */
const GIVE_UP_ON_DJANGO_MS = 60 * 60 * 1000;

/** Cloudflare wanted the machine back, and the job stopped between two pages. That is no
 *  failure. (backend/api/services/jobs/container_stop.py) */
const EXIT_CODE_OF_A_STOPPED_CONTAINER = 75;

/** Keeps one container at work until its job or drawing is done:
 *
 *    startFor ─▶ a container ─▶ it ends ─▶ Django: "start another one?"
 *                     ▲                      ├ yes ─┐
 *                     └──────────────────────┼──────┘
 *                                            └ no ─▶ everything here is forgotten
 *
 *  Django decides, because only Django knows whether the job is done. */
export abstract class ContainerKeeper<T extends Task> extends DurableObject<Env> {
  /** Where Django hears about it: `/api/containers/<kind>/<id>/ended`. */
  protected abstract readonly kind: "jobs" | "drawings";

  /** The container for this task. Called for each new one. */
  protected abstract describeContainer(task: T): Promise<ContainerStartupOptions>;

  private isAskingDjango = false;

  constructor(ctx: DurableObjectState, env: Env) {
    super(ctx, env);
    // A restarted object starts without a timeout, while its container may still run.
    if (this.container.running) {
      void ctx.blockConcurrencyWhile(() => this.container.setInactivityTimeout(INACTIVITY_TIMEOUT_MS));
      this.watchContainer();
    }
  }

  /** Asked twice, there is still one container. */
  async startFor(task: T): Promise<void> {
    if (await this.ctx.storage.get("task")) {
      return;
    }
    await this.ctx.storage.put({ task, failures: 0 });
    try {
      await this.startContainer(task);
    } catch (error) {
      // The caller hears of it, and gives the task to Celery.
      await this.forgetEverything();
      if (this.container.running) {
        await this.container.destroy();
      }
      throw error;
    }
  }

  async describeState() {
    return {
      running: this.container.running,
      failures: (await this.ctx.storage.get<number>("failures")) ?? 0,
      lastEnding: (await this.ctx.storage.get<Ending>("ending"))?.reason,
    };
  }

  async alarm(): Promise<void> {
    const task = await this.ctx.storage.get<T>("task");
    if (!task) {
      return;
    }
    // The next one first, so that whatever happens below, somebody looks again.
    await this.ctx.storage.setAlarm(Date.now() + LOOK_AGAIN_MS);
    if (await this.ctx.storage.get("ending")) {
      await this.settleEnding();
    } else if (!this.container.running) {
      await this.noteEnding("it was found stopped");
    } else {
      await this.stopContainerThatHangs(task);
    }
  }

  /** A container is paid for until it ends, also when nothing moves in it. */
  private async stopContainerThatHangs(task: T): Promise<void> {
    const startedAt = (await this.ctx.storage.get<number>("startedAt")) ?? 0;
    if (Date.now() - startedAt <= MAX_AGE_MS && (await this.isAtWork(task))) {
      return;
    }
    // While Django was asked, the container may have ended, and another one may be here.
    if (this.container.running && (await this.ctx.storage.get("startedAt")) === startedAt) {
      console.error(`${this.kind}/${task.id}: nothing moves in its container. Stopping it.`);
      await this.container.destroy(); // `watchContainer` notes the ending
    }
  }

  private async isAtWork(task: T): Promise<boolean> {
    try {
      return await askDjangoWhetherContainerWorks(this.env, this.kind, task.id);
    } catch (error) {
      console.error(`${this.kind}/${task.id}: ${String(error)}`);
      return true; // Nobody knows. It is asked again in a minute.
    }
  }

  private async startContainer(task: T): Promise<void> {
    const options = await this.describeContainer(task);
    await this.ctx.storage.put("startedAt", Date.now());
    await this.ctx.storage.setAlarm(Date.now() + LOOK_AGAIN_MS);
    this.container.start(options);
    this.watchContainer();
    await this.container.setInactivityTimeout(INACTIVITY_TIMEOUT_MS);
  }

  private watchContainer(): void {
    this.ctx.waitUntil(
      this.container.monitor().then(
        () => this.noteEnding("exit code 0"),
        (error) => this.noteEnding(String(error), error?.exitCode),
      ),
    );
  }

  private async noteEnding(reason: string, exitCode?: number): Promise<void> {
    const { storage } = this.ctx;
    if (!(await storage.get("task")) || (await storage.get("ending"))) {
      return; // forgotten, or noted already
    }
    if (exitCode !== EXIT_CODE_OF_A_STOPPED_CONTAINER) {
      await storage.put("failures", ((await storage.get<number>("failures")) ?? 0) + 1);
    }
    await storage.put<Ending>("ending", { reason, at: Date.now() });
    await this.settleEnding();
  }

  private async settleEnding(): Promise<void> {
    const { storage } = this.ctx;
    const [task, ending] = [await storage.get<T>("task"), await storage.get<Ending>("ending")];
    if (!task || !ending || this.isAskingDjango) {
      return;
    }
    this.isAskingDjango = true;
    try {
      const failures = (await storage.get<number>("failures")) ?? 0;
      const startAgain = await askDjangoWhetherToStartAgain(this.env, this.kind, task.id, {
        failures,
        reason: ending.reason,
      });
      console.log(`${this.kind}/${task.id} ended (${ending.reason}). Another container: ${startAgain}`);
      if (startAgain) {
        await storage.delete("ending");
        await this.startContainer(task);
      } else {
        await this.forgetEverything();
      }
    } catch (error) {
      console.error(`${this.kind}/${task.id}: ${String(error)}`);
      if (Date.now() - ending.at > GIVE_UP_ON_DJANGO_MS) {
        await this.forgetEverything();
      } else {
        await storage.setAlarm(Date.now() + ASK_DJANGO_AGAIN_MS);
      }
    } finally {
      this.isAskingDjango = false;
    }
  }

  private async forgetEverything(): Promise<void> {
    await this.ctx.storage.deleteAlarm();
    await this.ctx.storage.deleteAll();
  }

  protected get container(): Container {
    if (!this.ctx.container) {
      throw new Error("No container is configured for this Durable Object");
    }
    return this.ctx.container;
  }
}
