import { useCallback, useState } from "react";

import { readFlag, writeFlag } from "@/lib/prefs";

/** Stored when they are *off*, so a browser that never chose sees them. */
const OFF_KEY = "calibration-change-notices-off";

/** Whether Ink says that something changed around a page since it was read. Only the
 * saying is switched: nothing here ever stops an edit, a preview or a confirmation. */
export function useChangeNotices() {
  const [shown, setShown] = useState(() => !readFlag(OFF_KEY));
  const show = useCallback((next: boolean) => {
    writeFlag(OFF_KEY, !next);
    setShown(next);
  }, []);
  return { shown, show };
}
