import { useEffect, useMemo, useRef, useState } from "react";
import { useTranslation } from "react-i18next";

import type { Zoom } from "@/components/canvas/ZoomControl";
import { ViewerCanvas } from "@/components/viewer/ViewerCanvas";
import { galleryPageImageUrl, type SamplePageData, type ViewerAya } from "@/lib/api";
import { revealInScroller } from "@/lib/reveal";
import { formatAyaRef, listAyatOfPage, type Layers, type Selection } from "@/lib/viewer/model";

/** The scan with its ayat tinted and nothing else drawn. */
const AYAT_ONLY: Layers = { lines: false, cuts: false, ayat: true, words: false, harakat: false };

const isPicked = (aya: ViewerAya, selection: Selection) =>
  selection?.kind === "aya" && selection.sura === aya.sura && selection.aya === aya.aya;

/**
 * The sample's ayat: the scan with every aya tinted, beside the list of the page's
 * ayat. Picking one on either side lights it on the scan and opens its text.
 */
export function SampleAyatView({ sample }: { sample: SamplePageData }) {
  const { t } = useTranslation();
  const [selection, setSelection] = useState<Selection>(null);
  const [zoom, setZoom] = useState<Zoom>(-1);
  const list = useRef<HTMLOListElement>(null);
  const ayat = useMemo(() => listAyatOfPage(sample.page, sample.ayat), [sample]);

  // An aya picked on the scan comes into view in the list.
  useEffect(() => {
    if (selection?.kind !== "aya") return;
    const row = list.current?.querySelector<HTMLElement>('[aria-current="true"]');
    revealInScroller(list.current, row, { axis: "vertical" });
  }, [selection]);

  return (
    <div className="flex min-h-0 flex-1 flex-col md:flex-row">
      <div className="flex min-h-0 flex-1 flex-col border-rule md:max-w-[560px] md:border-e">
        <ViewerCanvas
          imageUrl={galleryPageImageUrl(sample.mushaf.id, sample.page_number)}
          pageNumber={sample.page_number}
          page={sample.page}
          ayat={ayat}
          layers={AYAT_ONLY}
          selection={selection}
          onSelect={setSelection}
          zoom={zoom}
          onZoomChange={setZoom}
        />
      </div>
      <ol
        ref={list}
        aria-label={t("landing.sample.ayatList")}
        className="m-0 flex max-h-[40%] min-h-0 flex-col gap-1 overflow-auto p-3 md:max-h-none md:flex-1"
      >
        {ayat.map((aya) => {
          const picked = isPicked(aya, selection);
          return (
            <li key={formatAyaRef(aya.sura, aya.aya)} className="list-none">
              <button
                type="button"
                aria-current={picked}
                onClick={() =>
                  setSelection(picked ? null : { kind: "aya", sura: aya.sura, aya: aya.aya })
                }
                className={`flex w-full cursor-pointer items-baseline gap-3 rounded-md px-3 py-2 text-start transition-colors ${
                  picked ? "bg-[var(--ov-aya-lit)]" : "hover:bg-sunk"
                }`}
              >
                <span dir="ltr" className="flex-none font-mono text-[12px] text-ink-2">
                  {formatAyaRef(aya.sura, aya.aya)}
                </span>
                {aya.text && (
                  <span
                    lang="ar"
                    dir="rtl"
                    className={`min-w-0 flex-1 font-quran text-[20px] leading-[1.9] text-ink ${
                      picked ? "" : "line-clamp-1"
                    }`}
                  >
                    {aya.text}
                  </span>
                )}
              </button>
            </li>
          );
        })}
      </ol>
    </div>
  );
}
