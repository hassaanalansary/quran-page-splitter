import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useMemo, useState } from "react";
import { useTranslation } from "react-i18next";

import type { Zoom } from "@/components/canvas/ZoomControl";
import {
  galleryPageImageUrl,
  galleryPageQuery,
  useGalleryPage,
  useGalleryPages,
  type GalleryDetail,
} from "@/lib/api";
import {
  DEFAULT_LAYERS,
  findSuraStarts,
  listAyatOfPage,
  pageHasMarks,
  pageHasWords,
  type LayerKey,
  type Layers,
  type Selection,
} from "@/lib/viewer/model";

import { ViewerCanvas } from "./ViewerCanvas";
import { ViewerHeader } from "./ViewerHeader";
import { ViewerInspector, type PageDataState } from "./ViewerInspector";
import { ViewerLegend } from "./ViewerLegend";
import { ViewerLineStrips } from "./ViewerLineStrips";
import { ViewerToolbar, type ViewMode } from "./ViewerToolbar";

type Props = {
  item: GalleryDetail;
  page: number;
  onPageChange: (page: number) => void;
};

function isTyping(target: EventTarget | null): boolean {
  const el = target as HTMLElement | null;
  if (!el) return false;
  return (
    el.tagName === "INPUT" ||
    el.tagName === "TEXTAREA" ||
    el.tagName === "SELECT" ||
    el.isContentEditable ||
    // An open menu moves its own focus with the arrow keys.
    el.closest('[role="menu"]') !== null
  );
}

/**
 * A published mushaf, read only: a page at a time, its scan with the work drawn
 * over it — lines, cuts, ayat, words, marks — and a panel that says what each
 * piece is. Nothing here changes anything; owners edit in their own workspace.
 *
 * The URL carries the page (`?page=N`), so a page can be shared. Escape clears
 * the selection; the arrow keys turn pages in mushaf order, like the page pill's
 * arrows: left is the next page.
 */
export function MushafViewer({ item, page, onPageChange }: Props) {
  const { t } = useTranslation();
  const queryClient = useQueryClient();
  const pageCount = item.logical_page_count;

  const pages = useGalleryPages(item.id);
  const processed = useMemo(
    () => new Set((pages.data ?? []).map((summary) => summary.page_number)),
    [pages.data],
  );
  const isProcessed = processed.has(page);
  const data = useGalleryPage(item.id, page, pages.isSuccess && isProcessed);

  const [mode, setMode] = useState<ViewMode>("page");
  const [layers, setLayers] = useState<Layers>(DEFAULT_LAYERS);
  const [selection, setSelection] = useState<Selection>(null);
  const [zoom, setZoom] = useState<Zoom>(-1);
  // A selection belongs to the page it was made on.
  const [selectionPage, setSelectionPage] = useState(page);
  if (selectionPage !== page) {
    setSelectionPage(page);
    setSelection(null);
  }

  const exportPage = data.data?.page ?? null;
  const lineImages = data.data?.line_images ?? {};
  const ayat = exportPage ? listAyatOfPage(exportPage, data.data?.ayat ?? []) : [];
  const hasLineImages = Object.keys(lineImages).length > 0;
  const showLines = mode === "lines" && hasLineImages && exportPage !== null;
  const available: Layers = {
    lines: true,
    cuts: true,
    ayat: true,
    words: exportPage ? pageHasWords(exportPage) : false,
    harakat: exportPage ? pageHasMarks(exportPage) : false,
  };
  const shown: Layers = {
    lines: layers.lines,
    cuts: layers.cuts,
    ayat: layers.ayat,
    words: layers.words && available.words,
    harakat: layers.harakat && available.harakat,
  };

  let state: PageDataState;
  if (pages.isPending || (isProcessed && data.isPending)) state = "loading";
  else if (pages.isError || data.isError) state = "failed";
  else if (!isProcessed) state = "unprocessed";
  else state = "ready";

  // The pages either side, ready before they are asked for. Only their data: their
  // scans are rendered on demand, and rendering two more per page turn is not free.
  useEffect(() => {
    for (const next of [page - 1, page + 1]) {
      if (processed.has(next)) void queryClient.prefetchQuery(galleryPageQuery(item.id, next));
    }
  }, [item.id, page, processed, queryClient]);

  useEffect(() => {
    function onKey(event: KeyboardEvent) {
      if (event.ctrlKey || event.metaKey || event.altKey || isTyping(event.target)) return;
      if (event.key === "Escape") setSelection(null);
      else if (event.key === "ArrowLeft" && page < pageCount) onPageChange(page + 1);
      else if (event.key === "ArrowRight" && page > 1) onPageChange(page - 1);
      else return;
      event.preventDefault();
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [page, pageCount, onPageChange]);

  const unavailableReason = (layer: LayerKey) => {
    if (layer === "words") return t("viewer.wordsNotDone");
    if (layer === "harakat") return t("viewer.marksNotDone");
    return undefined;
  };

  const currentSura = pages.data?.find((summary) => summary.page_number === page)?.suras[0]?.number;

  let notice: string | undefined;
  if (state === "unprocessed") notice = t("viewer.canvas.unprocessed");
  else if (state === "failed") notice = t("viewer.canvas.dataFailed");

  return (
    <div className="flex min-h-full flex-col lg:h-full">
      <ViewerHeader item={item} pageNumber={page} pageHasLineImages={hasLineImages} />
      <ViewerToolbar
        page={page}
        pageCount={pageCount}
        onPageChange={onPageChange}
        suraStarts={findSuraStarts(pages.data ?? [])}
        currentSura={currentSura ?? null}
        mode={showLines ? "lines" : "page"}
        onModeChange={setMode}
        canShowLines={hasLineImages}
        layers={shown}
        available={available}
        onToggleLayer={(layer) =>
          setLayers((current) => ({ ...current, [layer]: !current[layer] }))
        }
        unavailableReason={unavailableReason}
        zoom={zoom}
        onZoomChange={setZoom}
      />
      <div className="flex flex-col lg:min-h-0 lg:flex-1 lg:flex-row">
        <section
          aria-label={t("viewer.canvasLabel", { page })}
          className="flex min-w-0 flex-1 flex-col lg:min-h-0"
        >
          {showLines && exportPage ? (
            <ViewerLineStrips page={exportPage} lineImages={lineImages} />
          ) : (
            <>
              <ViewerCanvas
                imageUrl={galleryPageImageUrl(item.id, page)}
                pageNumber={page}
                page={exportPage}
                ayat={ayat}
                layers={shown}
                selection={selection}
                onSelect={setSelection}
                zoom={zoom}
                onZoomChange={setZoom}
                notice={notice}
              />
              <ViewerLegend />
            </>
          )}
        </section>
        <ViewerInspector
          item={item}
          pageNumber={page}
          state={state}
          page={exportPage}
          ayat={ayat}
          selection={selection}
          onSelect={setSelection}
          onPageChange={onPageChange}
        />
      </div>
    </div>
  );
}
