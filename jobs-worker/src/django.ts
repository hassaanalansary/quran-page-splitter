/** What the Worker says to Django (backend/api/views/containers.py). */

const SECONDS_TO_WAIT = 30;

interface EndOfContainer {
  /** How many containers of this task ended by themselves so far, this one included. */
  failures: number;
  reason: string;
}

/** Raises an error when Django cannot be asked, or does not answer properly. */
export async function askDjangoWhetherToStartAgain(
  env: Env,
  kind: "jobs" | "drawings",
  id: string,
  end: EndOfContainer,
): Promise<boolean> {
  const response = await postToDjango(env, `${kind}/${id}/ended`, JSON.stringify(end));
  if (!response.ok) {
    throw new Error(`Django answered ${response.status}`);
  }
  return (await response.json<{ start_again: boolean }>()).start_again;
}

/** Django's answer goes back to the container as it is. 410 tells it to stop. */
export function passReportToDjango(env: Env, drawingId: string, report: string): Promise<Response> {
  return postToDjango(env, `drawings/${drawingId}/reports`, report);
}

function postToDjango(env: Env, path: string, body: string): Promise<Response> {
  return fetch(`${env.SITE_URL}/api/containers/${path}`, {
    method: "POST",
    headers: { Authorization: `Bearer ${env.JOBS_WORKER_TOKEN}`, "Content-Type": "application/json" },
    body,
    // The token must not follow a redirect to somewhere else.
    redirect: "manual",
    signal: AbortSignal.timeout(SECONDS_TO_WAIT * 1000),
  });
}
