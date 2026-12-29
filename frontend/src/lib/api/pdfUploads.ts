// Uploading a PDF straight to the storage, in parts (backend api/views/pdf_uploads.py).
import { apiJson } from "./http";
import type { CreateMushafInput } from "./mushafs";
import type { MushafCreateResult } from "./types";

export type PdfUploadPlan = {
  /** "stored": the server has the file, nothing to send. "parts": `PUT` each part to its
   * link. "form": send the file through `createMushaf`. */
  way: "stored" | "parts" | "form";
  part_bytes: number;
  /** Part number, from 1, to its link. Parts that have arrived are left out. */
  part_urls: Record<string, string>;
};

/** What there is to send. Ask again to go on with an upload that stopped, or for new links. */
export function planPdfUpload(input: {
  sha256: string;
  size_bytes: number;
  mushaf_name: string;
}): Promise<PdfUploadPlan> {
  return apiJson<PdfUploadPlan>("POST", "/api/pdf-uploads", input);
}

/** Make the mushaf of a PDF whose parts have all arrived, or that was there already. */
export function createMushafOfStoredPdf(
  sha256: string,
  { pdf, ...input }: CreateMushafInput,
): Promise<MushafCreateResult> {
  return apiJson<MushafCreateResult>("POST", `/api/pdf-uploads/${sha256}/mushaf`, {
    ...input,
    pdf_original_name: pdf.name,
  });
}
