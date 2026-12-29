import { ApiError, planPdfUpload } from "@/lib/api";

import { sendParts } from "./sendParts";

/** How long to wait before each new try, when nothing arrives. After the last one the
 * upload is given up. */
const WAITS_MS = [1_000, 3_000, 10_000, 30_000];

/** The upload was given up. What arrived is kept: starting again goes on from there. */
export class UploadInterruptedError extends Error {}

/** Get the PDF into the storage, sending only the parts that are missing there.
 *
 * Each round asks the server what is missing and sends that, so a lost connection, a
 * failed part and a link that ran out are all handled the same way: by the next round.
 *
 * Returns "form" when the server takes the file through its own form instead. */
export async function uploadPdf(
  { file, sha256, mushafName }: { file: File; sha256: string; mushafName: string },
  onProgress: (fraction: number) => void,
): Promise<"stored" | "form"> {
  let failedRounds = 0;
  for (;;) {
    try {
      const plan = await planPdfUpload({
        sha256,
        size_bytes: file.size,
        mushaf_name: mushafName,
      });
      if (plan.way === "form") return "form";
      const missing = Object.keys(plan.part_urls).length;
      const arrived = await sendParts(file, plan, onProgress);
      if (arrived === missing) return "stored";
      if (arrived > 0) failedRounds = 0;
    } catch (error) {
      // The server answered, and said no. Anything else is the connection.
      if (error instanceof ApiError) throw error;
    }
    if (failedRounds === WAITS_MS.length) throw new UploadInterruptedError();
    await new Promise((resolve) => setTimeout(resolve, WAITS_MS[failedRounds]));
    failedRounds += 1;
  }
}
