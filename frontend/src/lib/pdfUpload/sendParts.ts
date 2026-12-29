import type { PdfUploadPlan } from "@/lib/api";

import { sendPart } from "./sendPart";

/** How many parts travel at the same time. */
const PARTS_AT_ONCE = 3;

/** Send the parts of the file that the plan lists, a few at a time. Returns how many
 * arrived: one that fails is left for the next plan, and the others go on.
 *
 * `onProgress` hears how much of the whole file is there, from 0 to 1. */
export async function sendParts(
  file: File,
  plan: PdfUploadPlan,
  onProgress: (fraction: number) => void,
): Promise<number> {
  const parts = Object.entries(plan.part_urls).map(([number, url]) => {
    const start = (Number(number) - 1) * plan.part_bytes;
    return { url, data: file.slice(start, start + plan.part_bytes), sent: 0 };
  });
  const alreadyThere = file.size - parts.reduce((sum, part) => sum + part.data.size, 0);
  const reportProgress = () =>
    onProgress((alreadyThere + parts.reduce((sum, part) => sum + part.sent, 0)) / file.size);
  reportProgress();

  const waiting = [...parts];
  let arrived = 0;
  async function sendWaitingParts() {
    for (let part = waiting.shift(); part; part = waiting.shift()) {
      const current = part;
      try {
        await sendPart(current.url, current.data, (bytes) => {
          current.sent = bytes;
          reportProgress();
        });
        arrived += 1;
      } catch {
        current.sent = 0;
        reportProgress();
      }
    }
  }
  await Promise.all(Array.from({ length: PARTS_AT_ONCE }, sendWaitingParts));
  return arrived;
}
