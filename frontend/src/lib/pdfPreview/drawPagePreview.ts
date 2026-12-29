import { getPageAsPdf } from "@/lib/api";

/** Draw a page of the mushaf from the PDF, as tall as the canvas is on the screen. Returns
 * the page's width over its height. The canvas must be a new one, never drawn on before. */
export async function drawPagePreview(
  canvas: HTMLCanvasElement,
  { mushafId, page, signal }: { mushafId: string; page: number; signal: AbortSignal },
): Promise<number> {
  const [pdf, { openPdf }] = await Promise.all([
    getPageAsPdf(mushafId, page, signal),
    import("./pdfJs"),
  ]);
  const opening = openPdf(pdf);
  try {
    const pdfPage = await (await opening.promise).getPage(1);
    signal.throwIfAborted();
    const natural = pdfPage.getViewport({ scale: 1 });
    const height = Math.max(1, canvas.clientHeight) * (window.devicePixelRatio || 1);
    const viewport = pdfPage.getViewport({ scale: height / natural.height });
    canvas.width = Math.round(viewport.width);
    canvas.height = Math.round(viewport.height);
    const drawing = pdfPage.render({ canvas, viewport });
    signal.addEventListener("abort", () => drawing.cancel(), { once: true });
    await drawing.promise;
    return natural.width / natural.height;
  } finally {
    void opening.destroy();
  }
}
