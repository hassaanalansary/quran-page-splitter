// A published mushaf page by page, for the read-only viewer. Open to everyone,
// like the rest of the gallery (backend/api/views/gallery.py, services/gallery_pages.py).
//
// A page's data is its `mushaf-export/v2` document, exactly as `pages/page-NNNN.json`
// sits in the export zip (the /export-format page, docs/EXPORT_FORMAT.md), with two
// additions the viewer reads.

import { readDocumentFromServer } from "../calibration/contents";
import type { CalibrationDocument } from "../calibration/types";
import { API_BASE, apiGet } from "./http";
import type { LineType, PageSummary } from "./types";

/** `[x, y, w, h]`, y running down. */
export type ExportRect = [number, number, number, number];

/** One rectangle in both spaces: the 300-dpi page image, and the line's PNG
 * (`png_x = page_x - crop_x + offset_x`, and so for y — already done here). */
export type PlacedRect = { page: ExportRect; png: ExportRect };

/** How far a page got in Calibrate: approved and unchanged, approved then changed,
 * processed but never approved, or never calibrated (word boxes only, no blobs). */
export type CalibrationState = "confirmed" | "edited" | "draft" | "none";

export interface ExportCalibration {
  state: CalibrationState;
  revision?: number;
  confirmed_revision?: number | null;
  /** The page's lines moved since its calibration was made. */
  stale?: boolean;
}

export interface ExportLinePng {
  file: string | null;
  /** The PNG's own size, in its pixels (at the page's `png_dpi`). */
  size: [number, number];
  /** Where it was cut from the page, in page pixels. */
  crop: ExportRect;
  /** Where the cut sits on the PNG's canvas, in page pixels. */
  offset: [number, number];
  exported: boolean;
  /** What the stored file holds: "alpha" is ink as transparency, to be drawn in a
   * colour of the app's choosing; "colour" is drawn as it is. Null when not exported. */
  ink?: "alpha" | "colour" | null;
  /** The stored PNG no longer matches the line's box. */
  outdated?: boolean;
}

export interface ExportAya {
  sura: number | null;
  aya: number;
  /** The aya's ornament is on this line: it ends here. */
  ends_here: boolean;
  box: PlacedRect;
}

export interface ExportWord {
  /** The word's index in the Quran text. */
  id: number | null;
  /** `sura:aya:n`, n counted within the aya. */
  ref: string | null;
  text: string;
  /** Between the word's cuts, the line's full height. */
  box: PlacedRect;
  /** Tight round the word's ink; null without calibration. */
  ink: PlacedRect | null;
  /** Ids of the line's blobs that are this word's ink (calibrated pages only). */
  blobs?: number[];
}

export type BlobClass = "body" | "mark" | "ornament" | "symbol";

export interface ExportBlob {
  id: number;
  class: BlobClass;
  box: PlacedRect;
  area: number;
  /** Text blobs: the words this ink belongs to. */
  words?: number[];
  paws?: number;
  /** A body's marks printed touching it, as one name ("hamza+kasra"). */
  marks?: string;
  /** A mark's type ("fatha"), null while open. */
  type?: string | null;
  type_by?: "person" | "text" | null;
  set_by?: string;
  flag?: string;
  erased?: boolean;
  /** An ornament: the aya it closes, `sura:aya`. */
  aya?: string | null;
  /** A symbol: which sign it is. */
  symbol?: string | null;
}

export interface ExportLine {
  line: number;
  type: LineType;
  sura: number | null;
  box: PlacedRect;
  png: ExportLinePng;
  ayat: ExportAya[];
  words: ExportWord[];
  blobs: ExportBlob[];
}

export interface ExportPage {
  schema: "mushaf-export/v2";
  page: number;
  pdf_page: number;
  /** The page image's size in pixels; null when the PDF could not be read. */
  size: [number, number] | null;
  /** The resolution the line PNGs are placed at (the page itself is 300). */
  png_dpi: number;
  reviewed: boolean;
  calibration: ExportCalibration;
  lines: ExportLine[];
}

/** An aya on the page, with what only the whole text knows. */
export interface ViewerAya {
  sura: number;
  aya: number;
  /** The aya's full text; null when the mushaf has no riwaya set. */
  text: string | null;
  word_count: number | null;
  /** The page its ornament is on in this mushaf; null while no page closes it. */
  ends_on_page: number | null;
}

export interface GalleryPageData {
  page: ExportPage;
  /** Exported line PNG URLs, by line number. */
  line_images: Record<string, string>;
  ayat: ViewerAya[];
}

export function listGalleryPages(id: string, signal?: AbortSignal): Promise<PageSummary[]> {
  return apiGet<PageSummary[]>(`/api/gallery/${id}/pages`, signal);
}

export function getGalleryPage(
  id: string,
  page: number,
  signal?: AbortSignal,
): Promise<GalleryPageData> {
  return apiGet<GalleryPageData>(`/api/gallery/${id}/pages/${page}`, signal);
}

/** The landing page's sample: a random finished page of a published mushaf — what the
 * viewer reads for a page, and the page's approved Ink as the Ink step reads it. */
export interface SamplePageData extends GalleryPageData {
  mushaf: { id: string; name: string; qiraa: string | null };
  page_number: number;
  calibration: CalibrationDocument;
}

/** A random finished page, or null when no page is finished yet. */
export function getSamplePage(signal?: AbortSignal): Promise<SamplePageData | null> {
  return apiGet<SamplePageData | undefined>("/api/gallery/sample-page", signal).then((sample) =>
    sample ? { ...sample, calibration: readDocumentFromServer(sample.calibration) } : null,
  );
}

/** A page's scan at 300 dpi, the space every page rectangle is in. */
export function galleryPageImageUrl(id: string, page: number): string {
  return `${API_BASE}/api/gallery/${id}/pages/${page}/image`;
}
