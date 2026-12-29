import type { Task } from "./container-keeper.ts";

/** One PDF whose pages are to be drawn. The names are those of the files in the bucket. */
export interface DrawingTask extends Task {
  pdf: string;
  pdfSha256: string;
  pagesFolder: string;
}

/** What Django sends (backend/api/services/page_images/container_drawing.py), or null when it
 *  is anything else. */
export function parseDrawingTask(id: string, body: unknown): DrawingTask | null {
  const { pdf, pdf_sha256: pdfSha256, pages_folder: pagesFolder } = (body ?? {}) as Record<string, unknown>;
  if (typeof pdf !== "string" || typeof pdfSha256 !== "string" || typeof pagesFolder !== "string") {
    return null;
  }
  if (!pdf.endsWith(".pdf") || !/^[0-9a-f]{64}$/.test(pdfSha256) || pagesFolder !== `pages/${pdfSha256}`) {
    return null;
  }
  return { id, pdf, pdfSha256, pagesFolder };
}
