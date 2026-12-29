// The images of a mushaf's pages: which are drawn, and where (backend api/views/page_images.py).
import { apiGet, apiGetFile } from "./http";

export type PageImages = {
  /** False when the server draws a page each time it is asked for: every page then comes
   * from `pageImageUrl`. */
  is_kept: boolean;
  /** Where the drawn pages are; see `findDrawnImageUrl`. */
  folder_url: string | null;
  pdf_page_count: number;
  drawn_pdf_pages: number[];
  /** Whether the missing ones are being drawn now. */
  is_drawing: boolean;
  /** Page number to PDF page, for the pages that are not where counting puts them. */
  moved_pages: Record<string, number>;
};

/** When the owner of the mushaf asks, the server also starts to draw what is missing. */
export function getPageImages(id: string, signal?: AbortSignal): Promise<PageImages> {
  return apiGet<PageImages>(`/api/mushafs/${id}/page-images`, signal);
}

/** One page as a PDF of its own, to draw here while its image is not ready. */
export function getPageAsPdf(id: string, page: number, signal?: AbortSignal): Promise<ArrayBuffer> {
  return apiGetFile(`/api/mushafs/${id}/pages/${page}/pdf`, signal);
}
