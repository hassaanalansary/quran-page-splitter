// The only module that imports pdf.js. It is loaded on demand: most visits never need it.
import { getDocument, PDFWorker, type PDFDocumentLoadingTask } from "pdfjs-dist";
import PdfJsWorker from "pdfjs-dist/build/pdf.worker.min.mjs?worker";
import jbig2Url from "pdfjs-dist/wasm/jbig2.wasm?url";
import openJpegUrl from "pdfjs-dist/wasm/openjpeg.wasm?url";
import qcmsUrl from "pdfjs-dist/wasm/qcms_bg.wasm?url";

/** The decoders that scans need: JBIG2, JPEG 2000 and colour profiles. */
const DECODERS: Record<string, string> = {
  "jbig2.wasm": jbig2Url,
  "openjpeg.wasm": openJpegUrl,
  "qcms_bg.wasm": qcmsUrl,
};

/** Gives pdf.js its decoders. It would look for them by name in one folder, and the build
 * gives each file a name of its own. */
class DecoderFiles {
  async fetch({ filename }: { filename: string }): Promise<Uint8Array> {
    const url = DECODERS[filename];
    if (!url) throw new Error(`${filename} is not part of the build`);
    const response = await fetch(url);
    if (!response.ok) throw new Error(`${filename}: ${response.status}`);
    return new Uint8Array(await response.arrayBuffer());
  }
}

let worker: PDFWorker | null = null;

/** Open a PDF. All of them share one worker, which stays for the next page. The caller
 * destroys the task when it is done with the document. */
export function openPdf(data: ArrayBuffer): PDFDocumentLoadingTask {
  worker ??= PDFWorker.create({ port: new PdfJsWorker() });
  return getDocument({
    data,
    worker,
    useWorkerFetch: false,
    BinaryDataFactory: DecoderFiles,
  });
}
