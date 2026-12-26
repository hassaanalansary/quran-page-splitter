import { useCallback, useState } from "react";

import { readFlag, writeFlag } from "@/lib/prefs";

/** Whether this browser shows one closable part of the screen, remembered between
 * visits. Stored under `offKey` when it is *off*, so whoever never chose sees it. */
export function useShownPreference(offKey: string) {
  const [shown, setShown] = useState(() => !readFlag(offKey));
  const show = useCallback(
    (next: boolean) => {
      writeFlag(offKey, !next);
      setShown(next);
    },
    [offKey],
  );
  return { shown, show };
}
