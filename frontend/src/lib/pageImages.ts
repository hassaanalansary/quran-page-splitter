import { mediaUrl, type PageImages } from "@/lib/api";

/** The page of the PDF that a page of the mushaf is on. */
export function findPdfPage(
  page: number,
  firstQuranPdfPage: number,
  images: PageImages | undefined,
): number {
  return images?.moved_pages[page] ?? firstQuranPdfPage + page - 1;
}

/** The image of a drawn PDF page, in the storage itself. Null for one not drawn yet.
 *
 * The storage may be on another domain, so an image whose pixels are read needs
 * `crossOrigin="anonymous"`. Then every other `<img>` of the same URL needs it too: a browser
 * that cached the file without its CORS header doesn't ask again, and refuses the pixels. */
export function findDrawnImageUrl(pdfPage: number, images: PageImages | undefined): string | null {
  if (!images?.folder_url || !images.drawn_pdf_pages.includes(pdfPage)) return null;
  return mediaUrl(`${images.folder_url}/${String(pdfPage).padStart(4, "0")}.png`);
}
