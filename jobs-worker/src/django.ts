/** What the Worker says to Django (backend/api/views/containers.py). */

const SECONDS_TO_WAIT = 30;

type Kind = "jobs" | "drawings";

interface EndOfContainer {
  /** How many containers of this task ended by themselves so far, this one included. */
  failures: number;
  reason: string;
}

/** False for a container that hangs, or whose work somebody else has. Raises an error when
 *  Django cannot be asked, as the next one does. */
export async function askDjangoWhetherContainerWorks(env: Env, kind: Kind, id: string): Promise<boolean> {
  const response = await callDjango(env, "GET", `${kind}/${id}/at-work`);
  return (await readAnswer<{ at_work: boolean }>(response)).at_work;
}

export async function askDjangoWhetherToStartAgain(
  env: Env,
  kind: Kind,
  id: string,
  end: EndOfContainer,
): Promise<boolean> {
  const response = await callDjango(env, "POST", `${kind}/${id}/ended`, JSON.stringify(end));
  return (await readAnswer<{ start_again: boolean }>(response)).start_again;
}

/** Django's answer goes back to the container as it is. 410 tells it to stop. */
export function passReportToDjango(env: Env, drawingId: string, report: string): Promise<Response> {
  return callDjango(env, "POST", `drawings/${drawingId}/reports`, report);
}

async function readAnswer<T>(response: Response): Promise<T> {
  if (!response.ok) {
    throw new Error(`Django answered ${response.status}`);
  }
  return response.json<T>();
}

function callDjango(env: Env, method: "GET" | "POST", path: string, body?: string): Promise<Response> {
  return fetch(`${env.SITE_URL}/api/containers/${path}`, {
    method,
    headers: { Authorization: `Bearer ${env.JOBS_WORKER_TOKEN}`, "Content-Type": "application/json" },
    body,
    // The token must not follow a redirect to somewhere else.
    redirect: "manual",
    signal: AbortSignal.timeout(SECONDS_TO_WAIT * 1000),
  });
}
