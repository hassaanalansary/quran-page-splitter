import { parseDrawingTask } from "./drawing-task.ts";
import { hasToken } from "./token.ts";

export { DrawingContainer } from "./drawing-container.ts";
export { DrawingGateway } from "./drawing-gateway.ts";
export { JobContainer } from "./job-container.ts";

const UUID = "[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}";
const ROUTE = new RegExp(`^(GET|POST) /(jobs|drawings)/(${UUID})$`);

/** `POST /jobs/<id>` and `POST /drawings/<id>` start a container: 202. `GET` says how it is.
 *  Only Django calls this, with the token (backend/api/services/jobs_worker.py). */
export default {
  async fetch(request, env, ctx) {
    if (!hasToken(request, env.JOBS_WORKER_TOKEN)) {
      return new Response("Wrong or missing token\n", { status: 401 });
    }
    const [, method, kind, id] = `${request.method} ${new URL(request.url).pathname}`.match(ROUTE) ?? [];
    if (!id) {
      return new Response("Not found\n", { status: 404 });
    }

    // One object for each job and each drawing. In the EU, as the droplet is: a job asks its
    // database many small questions.
    if (kind === "jobs") {
      const jobContainer = ctx.exports.JobContainer.jurisdiction("eu").getByName(id);
      if (method === "GET") {
        return Response.json(await jobContainer.describeState());
      }
      await jobContainer.startFor({ id });
    } else {
      const drawingContainer = ctx.exports.DrawingContainer.jurisdiction("eu").getByName(id);
      if (method === "GET") {
        return Response.json(await drawingContainer.describeState());
      }
      const task = parseDrawingTask(id, await request.json().catch(() => null));
      if (!task) {
        return new Response("Not a drawing\n", { status: 400 });
      }
      await drawingContainer.startFor(task);
    }
    return new Response(null, { status: 202 });
  },
} satisfies ExportedHandler<Env>;
