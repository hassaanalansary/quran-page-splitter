import { timingSafeEqual } from "node:crypto";
import { beforeAll, beforeEach, expect, test, vi } from "vitest";

import { DrawingGateway } from "../src/drawing-gateway.ts";
import worker from "../src/index.ts";

const JOB = "0b1f2a3c-0000-4000-8000-000000000001";
const SHA256 = "ab".repeat(32);
const DRAWING = { pdf: `pdfs/${SHA256}.pdf`, pdf_sha256: SHA256, pages_folder: `pages/${SHA256}` };

const files = { get: vi.fn(), put: vi.fn() };
// Made up for the tests. On Cloudflare the values come from cloudflare.config.ts and .secrets.
const env = { SITE_URL: "https://satr.example.com", JOBS_WORKER_TOKEN: "worker-token", FILES: files } as unknown as Env;
const [startJob, startDrawing, describeState] = [vi.fn(), vi.fn(), vi.fn(async () => ({ running: true }))];
const django = vi.fn<typeof fetch>();

beforeAll(() => {
  Object.assign(crypto.subtle, { timingSafeEqual });
  vi.stubGlobal("fetch", django);
});
beforeEach(() => vi.clearAllMocks());

function sendRequest(method: string, path: string, { token = "worker-token", body }: { token?: string; body?: unknown } = {}) {
  const namespace = (startFor: unknown) => ({
    jurisdiction: () => ({ getByName: (id: string) => ({ startFor, describeState, id }) }),
  });
  const ctx = { exports: { JobContainer: namespace(startJob), DrawingContainer: namespace(startDrawing) } };
  const request = new Request(`https://jobs.example.com${path}`, {
    method,
    headers: { Authorization: `Bearer ${token}` },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  return worker.fetch(request as never, env, ctx as never);
}

test("a job is started by its id", async () => {
  expect((await sendRequest("POST", `/jobs/${JOB}`)).status).toBe(202);
  expect(startJob).toHaveBeenCalledWith({ id: JOB });
  expect(await (await sendRequest("GET", `/jobs/${JOB}`)).json()).toEqual({ running: true });
});

test("a drawing is started with what Django says about the PDF", async () => {
  expect((await sendRequest("POST", `/drawings/${JOB}`, { body: DRAWING })).status).toBe(202);
  expect(startDrawing).toHaveBeenCalledWith({
    id: JOB,
    pdf: DRAWING.pdf,
    pdfSha256: SHA256,
    pagesFolder: DRAWING.pages_folder,
  });
});

test.each([undefined, {}, { ...DRAWING, pages_folder: "pages/other" }, { ...DRAWING, pdf: "mushafs/secret.zip" }])(
  "a drawing that makes no sense is refused: %j",
  async (body) => {
    expect((await sendRequest("POST", `/drawings/${JOB}`, { body })).status).toBe(400);
    expect(startDrawing).not.toHaveBeenCalled();
  },
);

test("nobody gets in without the token", async () => {
  for (const token of ["", "wrong", "worker-toke", "worker-tokens"]) {
    expect((await sendRequest("POST", `/jobs/${JOB}`, { token })).status).toBe(401);
  }
  expect(startJob).not.toHaveBeenCalled();
});

test("everything else is not found", async () => {
  for (const [method, path] of [["GET", "/"], ["DELETE", `/jobs/${JOB}`], ["POST", "/jobs/1"], ["POST", `/x/jobs/${JOB}`]]) {
    expect((await sendRequest(method, path)).status).toBe(404);
  }
});

function askGateway(method: string, path: string, body?: BodyInit) {
  const props = { id: JOB, pdf: DRAWING.pdf, pdfSha256: SHA256, pagesFolder: DRAWING.pages_folder };
  const gateway = new DrawingGateway({ props } as never, env);
  return gateway.fetch(new Request(`http://satr.internal${path}`, { method, body }) as never);
}

test("the gateway reads its own PDF", async () => {
  files.get.mockResolvedValueOnce({ body: "%PDF", size: 4 });
  const response = await askGateway("GET", "/mushaf.pdf");
  expect(files.get).toHaveBeenCalledWith(DRAWING.pdf);
  expect([await response.text(), response.headers.get("Content-Length")]).toEqual(["%PDF", "4"]);
  files.get.mockResolvedValueOnce(null);
  expect((await askGateway("GET", "/mushaf.pdf")).status).toBe(404);
});

test("the gateway stores a page as Django would", async () => {
  expect((await askGateway("PUT", "/pages/0005.png", "png")).status).toBe(204);
  const [name, , options] = files.put.mock.calls[0];
  expect(name).toBe(`pages/${SHA256}/0005.png`);
  expect(options.httpMetadata).toEqual({
    contentType: "image/png",
    cacheControl: "public, max-age=2592000, immutable",
  });
});

test("the gateway passes a report on, and Django's answer back", async () => {
  django.mockResolvedValueOnce(new Response(null, { status: 410 }));
  expect((await askGateway("POST", "/report", '{"drawn_page": 5}')).status).toBe(410);
  const [url, options] = django.mock.calls[0];
  expect(url).toBe(`https://satr.example.com/api/containers/drawings/${JOB}/reports`);
  expect(options).toMatchObject({ body: '{"drawn_page": 5}', headers: { Authorization: "Bearer worker-token" } });
});

test("the gateway leads nowhere else", async () => {
  for (const [method, path] of [
    ["GET", "/pages/0005.png"],
    ["PUT", "/pages/../pdfs/0001.png"],
    ["PUT", "/mushaf.pdf"],
    ["GET", "/report"],
    ["DELETE", "/pages/0005.png"],
  ]) {
    expect((await askGateway(method, path, method === "PUT" ? "x" : undefined)).status).toBe(404);
  }
  expect(files.put).not.toHaveBeenCalled();
});
