import { useMemo } from "react";

import { WordPlayer } from "@/components/calibration/WordPlayback";
import type { SamplePageData } from "@/lib/api";
import { typesOfDocument } from "@/lib/calibration/contents";
import { expectationsOf } from "@/lib/calibration/model";

/** The sample's words: Ink's word player for a visitor — paused until they press play,
 * a click on a word naming its pieces and marks. A mark nobody typed takes the type
 * its text gives it, as in the Ink step. */
export function SampleWordsView({ sample }: { sample: SamplePageData }) {
  const expectations = useMemo(
    () => expectationsOf(typesOfDocument(sample.calibration).suggestions),
    [sample.calibration],
  );
  return (
    <WordPlayer
      page={sample.page_number}
      lines={sample.calibration.lines}
      expectations={expectations}
      audience="visitor"
    />
  );
}
