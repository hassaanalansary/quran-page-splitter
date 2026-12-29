import { ContainerKeeper, type Task } from "./container-keeper.ts";
import { buildJobEnv } from "./job-env.ts";

/** Keeps the container of one long job: Django's own image, which runs that job and ends. */
export class JobContainer extends ContainerKeeper<Task> {
  protected readonly kind = "jobs";

  protected async describeContainer(job: Task): Promise<ContainerStartupOptions> {
    return {
      image: this.container.images.django,
      // One processor and 6 GB. The jobs keep one processor busy, no more.
      instance: "standard-2",
      // It needs the tunnel to the database, and R2.
      enableInternet: true,
      entrypoint: ["/start-container-job"],
      env: buildJobEnv(this.env, job.id),
    };
  }
}
