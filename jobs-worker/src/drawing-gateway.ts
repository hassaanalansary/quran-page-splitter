import { WorkerEntrypoint } from "cloudflare:workers";

import { passReportToDjango } from "./django.ts";
import type { DrawingTask } from "./drawing-task.ts";

/** Everything a drawing container can do in the world:
 *
 *    GET  /mushaf.pdf       its own PDF, from R2
 *    PUT  /pages/0005.png   a page of that PDF, to R2
 *    POST /report           a report about its own drawing, to Django
 *
 *  Which PDF and which drawing is in the props. The container has no say in it. */
export class DrawingGateway extends WorkerEntrypoint<Env, DrawingTask> {
  async fetch(request: Request): Promise<Response> {
    const { pathname } = new URL(request.url);
    const pageImage = pathname.match(/^\/pages\/(\d{4,}\.png)$/)?.[1];

    if (request.method === "GET" && pathname === "/mushaf.pdf") {
      return this.readPdf();
    }
    if (request.method === "PUT" && pageImage) {
      return this.storePageImage(pageImage, await request.arrayBuffer());
    }
    if (request.method === "POST" && pathname === "/report") {
      return passReportToDjango(this.env, this.ctx.props.id, await request.text());
    }
    return new Response("Not found\n", { status: 404 });
  }

  private async readPdf(): Promise<Response> {
    const pdf = await this.env.FILES.get(this.ctx.props.pdf);
    if (!pdf) {
      return new Response("This PDF is not in the bucket\n", { status: 404 });
    }
    // The length lets the container notice a download that was cut off.
    return new Response(pdf.body, { headers: { "Content-Length": String(pdf.size) } });
  }

  private async storePageImage(name: string, png: ArrayBuffer): Promise<Response> {
    await this.env.FILES.put(`${this.ctx.props.pagesFolder}/${name}`, png, {
      // As Django stores them (config/settings.py, STORAGES).
      httpMetadata: { contentType: "image/png", cacheControl: "public, max-age=2592000, immutable" },
    });
    return new Response(null, { status: 204 });
  }
}
