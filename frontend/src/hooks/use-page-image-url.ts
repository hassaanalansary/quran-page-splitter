import { useState } from "react";

import { pageImageUrl, useMushaf, usePageImages } from "@/lib/api";
import { findDrawnImageUrl, findPdfPage } from "@/lib/pageImages";

/** How to get the image of each page of the mushaf: from the storage itself when it is
 * drawn, else from the API, which draws it first.
 *
 * A page keeps the URL it got first. Otherwise a page on the screen would load a second
 * time as soon as the list of drawn pages is read again. */
export function usePageImageUrl(mushafId: string): (page: number) => string {
  const { data: mushaf } = useMushaf(mushafId);
  const { data: images } = usePageImages(mushafId);
  const [chosenUrls] = useState(() => new Map<string, string>());

  return (page) => {
    const pdfPage = findPdfPage(page, mushaf?.first_quran_pdf_page ?? 1, images);
    // Without kept images a page is drawn anew each time, so a changed mushaf asks again.
    const key = images?.is_kept ? `${page}:${pdfPage}` : `${page}:${mushaf?.updated_at}`;
    const url =
      chosenUrls.get(key) ??
      findDrawnImageUrl(pdfPage, images) ??
      pageImageUrl(mushafId, page, mushaf?.updated_at);
    chosenUrls.set(key, url);
    return url;
  };
}
