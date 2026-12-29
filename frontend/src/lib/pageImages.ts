import { mediaUrl, type PageImages } from "@/lib/api";

/** The page of the PDF that a page of the mushaf is on. */
export function findPdfPage(
  page: number,
  firstQuranPdfPage: number,
  images: PageImages | undefined,
): number {
  return images?.moved_pages[page] ?? firstQuranPdfPage + page - 1;
}

/** The image of a drawn PDF page, in the storage itself. Null for one not drawn yet. */
export function findDrawnImageUrl(pdfPage: number, images: PageImages | undefined): string | null {
  if (!images?.folder_url || !images.drawn_pdf_pages.includes(pdfPage)) return null;
  return mediaUrl(`${images.folder_url}/${String(pdfPage).padStart(4, "0")}.png`);
}
