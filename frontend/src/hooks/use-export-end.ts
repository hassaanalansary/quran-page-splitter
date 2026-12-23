import { useEffect, useRef } from "react";

import type { ExportJob, MushafExports } from "@/lib/api";

/** Calls `onEnd` when an export this page has seen running is no longer running: with
 * the export itself when it is the latest one, else with null. */
export function useExportEnd(
  exports: MushafExports | undefined,
  onEnd: (job: ExportJob | null) => void,
): void {
  const seenRunning = useRef<string[]>([]);
  const latestOnEnd = useRef(onEnd);
  useEffect(() => {
    latestOnEnd.current = onEnd;
  });
  useEffect(() => {
    if (!exports) return;
    const running = exports.running.map((job) => job.id);
    const ended = seenRunning.current.filter((id) => !running.includes(id));
    seenRunning.current = running;
    if (ended.length === 0) return;
    const { latest } = exports;
    latestOnEnd.current(latest && ended.includes(latest.id) ? latest : null);
  }, [exports]);
}
