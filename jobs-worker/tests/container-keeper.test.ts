import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { DrawingContainer } from "../src/drawing-container.ts";
import { JobContainer } from "../src/job-container.ts";
import { letItHappen, makeContext } from "./pretend-cloudflare.ts";

const MINUTE = 60 * 1000;
const HOUR = 60 * MINUTE;
// Made up for the tests. On Cloudflare the values come from cloudflare.config.ts and .secrets.
const env = { SITE_URL: "https://satr.example.com", JOBS_WORKER_TOKEN: "worker-token" } as Env;
const django = vi.fn<typeof fetch>();

function answerOfDjango(startAgain: boolean) {
  return Response.json({ start_again: startAgain });
}

function answerWhetherAtWork(atWork: boolean) {
  return Response.json({ at_work: atWork });
}

/** What Django was told about the ends of containers, one entry for each time. */
function listToldToDjango() {
  const told = django.mock.calls.filter(([url]) => String(url).endsWith("/ended"));
  return told.map(([url, options]) => ({ url, ...JSON.parse(String(options?.body)) }));
}

function makeJobContainer() {
  const pretend = makeContext();
  const jobContainer = new JobContainer(pretend.ctx as never, env);
  /** The object is gone from memory and comes back: its storage and its container remain. */
  const restart = () => new JobContainer(pretend.ctx as never, env);
  return { ...pretend, jobContainer, restart };
}

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.stubGlobal("fetch", django);
  vi.spyOn(console, "log").mockImplementation(() => undefined);
  vi.spyOn(console, "error").mockImplementation(() => undefined);
});

afterEach(() => {
  django.mockReset();
  vi.useRealTimers();
});

test("a job gets one container, however often it is asked for", async () => {
  const { jobContainer, container } = makeJobContainer();
  await jobContainer.startFor({ id: "job-1" });
  await jobContainer.startFor({ id: "job-1" });
  expect(container.starts).toHaveLength(1);
  expect(container.starts[0]).toMatchObject({
    image: "django@sha256:1",
    instance: "standard-2",
    enableInternet: true,
    env: { JOB_ID: "job-1", POSTGRES_USER: "satr_jobs" },
  });
  expect(container.timeouts).toEqual([6 * HOUR]);
  expect(await jobContainer.describeState()).toMatchObject({ running: true, failures: 0 });
});

test("a container whose job is done is forgotten", async () => {
  const { jobContainer, container, storage } = makeJobContainer();
  django.mockResolvedValueOnce(answerOfDjango(false));
  await jobContainer.startFor({ id: "job-1" });
  container.end();
  await letItHappen();

  expect(django.mock.calls[0][0]).toBe("https://satr.example.com/api/containers/jobs/job-1/ended");
  expect(django.mock.calls[0][1]?.headers).toMatchObject({ Authorization: "Bearer worker-token" });
  expect(container.starts).toHaveLength(1);
  expect(storage.values.size).toBe(0);
  expect(storage.alarmAt).toBeNull();
});

test("a lost container is replaced as long as Django says so, and the losses are counted", async () => {
  const { jobContainer, container } = makeJobContainer();
  django.mockImplementation(async (_url, options) => answerOfDjango(JSON.parse(String(options?.body)).failures < 3));
  await jobContainer.startFor({ id: "job-1" });
  for (let loss = 0; loss < 3; loss += 1) {
    container.end(137);
    await letItHappen();
  }
  expect(listToldToDjango().map((told) => told.failures)).toEqual([1, 2, 3]);
  expect(container.starts).toHaveLength(3);
});

test("a container that Cloudflare took back is no failure", async () => {
  const { jobContainer, container } = makeJobContainer();
  django.mockImplementation(async () => answerOfDjango(true));
  await jobContainer.startFor({ id: "job-1" });
  container.end(75);
  await letItHappen();
  container.end(1);
  await letItHappen();
  expect(listToldToDjango().map((told) => told.failures)).toEqual([0, 1]);
});

test("Django is asked again until it answers", async () => {
  const { jobContainer, container, storage } = makeJobContainer();
  django.mockRejectedValueOnce(new Error("no route"));
  django.mockResolvedValueOnce(new Response(null, { status: 502 }));
  django.mockResolvedValueOnce(answerOfDjango(true));
  await jobContainer.startFor({ id: "job-1" });
  container.end(1);
  await letItHappen();
  for (let time = 0; time < 2; time += 1) {
    expect(storage.alarmAt).toBe(Date.now() + 10 * 1000);
    vi.advanceTimersByTime(10 * 1000);
    await jobContainer.alarm();
  }
  expect(listToldToDjango().map((told) => told.failures)).toEqual([1, 1, 1]);
  expect(container.starts).toHaveLength(2);
});

test("after an hour without Django, nobody asks any more", async () => {
  const { jobContainer, container, storage } = makeJobContainer();
  django.mockImplementation(async () => new Response(null, { status: 502 }));
  await jobContainer.startFor({ id: "job-1" });
  container.end(1);
  await letItHappen();
  vi.advanceTimersByTime(HOUR + 1);
  await jobContainer.alarm();
  expect(storage.values.size).toBe(0);
  expect(storage.alarmAt).toBeNull();
});

test("a restarted object watches its container again", async () => {
  const { jobContainer, container, restart } = makeJobContainer();
  django.mockResolvedValueOnce(answerOfDjango(false));
  await jobContainer.startFor({ id: "job-1" });
  restart();
  expect(container.timeouts).toEqual([6 * HOUR, 6 * HOUR]);
  container.end(1);
  await letItHappen();
  expect(listToldToDjango()).toHaveLength(1);
});

test("an end that nobody saw is found within a minute", async () => {
  const { jobContainer, container, storage, restart } = makeJobContainer();
  django.mockResolvedValueOnce(answerOfDjango(true));
  await jobContainer.startFor({ id: "job-1" });
  expect(storage.alarmAt).toBe(Date.now() + MINUTE);
  container.endUnseen();
  await restart().alarm();
  expect(listToldToDjango()).toMatchObject([{ failures: 1, reason: "it was found stopped" }]);
  expect(container.starts).toHaveLength(2);
});

test("a container that hangs is stopped, and another one goes on", async () => {
  const { jobContainer, container, storage } = makeJobContainer();
  await jobContainer.startFor({ id: "job-1" });
  django.mockResolvedValueOnce(answerWhetherAtWork(true));
  await jobContainer.alarm();
  expect(django.mock.calls[0][0]).toBe("https://satr.example.com/api/containers/jobs/job-1/at-work");
  expect(django.mock.calls[0][1]).toMatchObject({ method: "GET", headers: { Authorization: "Bearer worker-token" } });
  expect(storage.alarmAt).toBe(Date.now() + MINUTE);
  expect(container.starts).toHaveLength(1);

  django.mockResolvedValueOnce(answerWhetherAtWork(false)).mockResolvedValueOnce(answerOfDjango(true));
  await jobContainer.alarm();
  await letItHappen();
  expect(listToldToDjango()).toMatchObject([{ failures: 1 }]);
  expect(container.starts).toHaveLength(2);
});

test("a container goes on while Django does not answer, but not for more than six hours", async () => {
  const { jobContainer, container } = makeJobContainer();
  await jobContainer.startFor({ id: "job-1" });
  django.mockRejectedValueOnce(new Error("no route"));
  django.mockResolvedValueOnce(new Response(null, { status: 502 }));
  await jobContainer.alarm();
  vi.advanceTimersByTime(5 * HOUR);
  await jobContainer.alarm();
  expect(container.running).toBe(true);

  vi.advanceTimersByTime(HOUR + 1);
  django.mockResolvedValueOnce(answerOfDjango(false));
  await jobContainer.alarm();
  await letItHappen();
  expect(container.running).toBe(false);
});

test("a new container is not stopped for the silence of the old one", async () => {
  const { jobContainer, container } = makeJobContainer();
  await jobContainer.startFor({ id: "job-1" });
  vi.advanceTimersByTime(MINUTE);
  django.mockImplementationOnce(async () => {
    // The old one ends while Django looks at it, and another one takes its place.
    django.mockResolvedValueOnce(answerOfDjango(true));
    container.end(1);
    await letItHappen();
    return answerWhetherAtWork(false);
  });
  await jobContainer.alarm();
  await letItHappen();
  expect(container.starts).toHaveLength(2);
  expect(container.running).toBe(true);
});

test("a container that cannot be started leaves nothing behind", async () => {
  const { jobContainer, container, storage } = makeJobContainer();
  container.start = () => {
    throw new TypeError("unknown instance");
  };
  await expect(jobContainer.startFor({ id: "job-1" })).rejects.toThrow("unknown instance");
  expect(storage.values.size).toBe(0);
  expect(storage.alarmAt).toBeNull();
});

test("each container of a drawing gets its gateway, no internet and no keys", async () => {
  const { ctx, container } = makeContext();
  const drawingContainer = new DrawingContainer(ctx as never, env);
  django.mockResolvedValueOnce(answerOfDjango(true));
  const drawing = { id: "d-1", pdf: "pdfs/ab.pdf", pdfSha256: "ab", pagesFolder: "pages/ab" };
  await drawingContainer.startFor(drawing);
  container.end(1);
  await letItHappen();

  expect(container.interceptedHosts).toEqual(["satr.internal", "satr.internal"]);
  expect(ctx.exports.DrawingGateway).toHaveBeenLastCalledWith({ props: drawing });
  expect(django.mock.calls[0][0]).toBe("https://satr.example.com/api/containers/drawings/d-1/ended");
  expect(container.starts[1]).toEqual({
    image: "page-drawer@sha256:2",
    instance: { vcpu: 1, memoryMib: 2048, diskMb: 4000 },
    enableInternet: false,
    env: {
      PDF_URL: "http://satr.internal/mushaf.pdf",
      PDF_SHA256: "ab",
      PAGE_IMAGES_URL: "http://satr.internal/pages",
      REPORT_URL: "http://satr.internal/report",
    },
  });
});
