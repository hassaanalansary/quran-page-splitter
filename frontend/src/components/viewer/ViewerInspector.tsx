import { useTranslation } from "react-i18next";

import type { CalibrationState, ExportPage, GalleryDetail, ViewerAya } from "@/lib/api";
import {
  countWordsOfPage,
  findSelectedWord,
  formatAyaRef,
  pageHasWords,
  type Selection,
} from "@/lib/viewer/model";

import { ViewerAyaDetails } from "./ViewerAyaDetails";
import { DetailHeading } from "./ViewerDetailParts";
import { ViewerWordDetails } from "./ViewerWordDetails";

/** Where the page's data stands: still coming, never made, unreadable, or here. */
export type PageDataState = "loading" | "unprocessed" | "failed" | "ready";

type Props = {
  item: GalleryDetail;
  pageNumber: number;
  state: PageDataState;
  page: ExportPage | null;
  ayat: ViewerAya[];
  selection: Selection;
  onSelect: (selection: Selection) => void;
  onPageChange: (page: number) => void;
};

const CALIBRATION_CHIP: Record<CalibrationState, string> = {
  confirmed: "bg-done-wash text-done-text",
  edited: "bg-lapis-wash text-lapis-text",
  draft: "bg-warn-wash text-warn-text",
  none: "bg-sunk text-ink-2",
};

const CHIP = "rounded-pill px-[9px] py-[3px] text-[12px] font-semibold";

/** The panel beside the page: the mushaf and how far this page got, then whatever
 * is picked, or the page's ayat to pick from. */
export function ViewerInspector({
  item,
  pageNumber,
  state,
  page,
  ayat,
  selection,
  onSelect,
  onPageChange,
}: Props) {
  const { t } = useTranslation();
  const picked = page ? findSelectedWord(page, selection) : null;
  const pickedAya =
    page && selection?.kind === "aya"
      ? ayat.find((aya) => aya.sura === selection.sura && aya.aya === selection.aya)
      : undefined;
  const clear = () => onSelect(null);

  return (
    <aside
      aria-label={t("viewer.inspector.label")}
      className="flex w-full flex-col gap-[18px] border-t border-rule bg-sheet px-[22px] py-5 lg:w-[340px] lg:flex-none lg:overflow-y-auto lg:border-s lg:border-t-0"
    >
      <section className="flex flex-col gap-1.5">
        <h1 dir="auto" className="m-0 font-display text-[22px] font-semibold leading-tight">
          {item.name}
        </h1>
        <div className="text-[13px] text-ink-2">
          {item.qiraa && <span className="capitalize">{item.qiraa} · </span>}
          {item.is_owner
            ? t("viewer.inspector.publishedByYou")
            : t("viewer.inspector.publishedBy", { name: item.owner_name })}
        </div>
        {page && (
          <div className="mt-1 flex flex-wrap gap-1.5">
            <span className={`${CHIP} ${CALIBRATION_CHIP[page.calibration.state]}`}>
              {t(`viewer.inspector.calibration.${page.calibration.state}`, { page: pageNumber })}
            </span>
            {page.calibration.stale && (
              <span className={`${CHIP} bg-warn-wash text-warn-text`}>
                {t("viewer.inspector.stale")}
              </span>
            )}
            <span className={`${CHIP} bg-lapis-wash text-lapis-text`}>
              {t("viewer.inspector.counts", {
                lines: page.lines.length,
                words: countWordsOfPage(page),
              })}
            </span>
          </div>
        )}
      </section>

      <div className="h-px bg-rule" />

      {state === "loading" && (
        <p className="m-0 text-[13px] text-ink-3">{t("viewer.canvas.loading")}</p>
      )}
      {state === "failed" && (
        <p className="m-0 text-[13px] text-ink-2">{t("viewer.canvas.dataFailed")}</p>
      )}
      {state === "unprocessed" && (
        <p className="m-0 text-[13px] leading-[1.55] text-ink-2">
          {t("viewer.inspector.unprocessed")}
        </p>
      )}

      {page && state === "ready" && (
        <>
          {!pageHasWords(page) && (
            <p className="m-0 rounded-card border border-rule bg-sunk px-3 py-2 text-[12.5px] leading-[1.5] text-ink-2">
              {t("viewer.wordsNotDone")}
            </p>
          )}
          {picked ? (
            <ViewerWordDetails page={page} line={picked.line} word={picked.word} onClear={clear} />
          ) : pickedAya ? (
            <ViewerAyaDetails
              page={page}
              aya={pickedAya}
              onClear={clear}
              onPageChange={onPageChange}
            />
          ) : (
            <section className="flex flex-col gap-2.5">
              <DetailHeading title={t("viewer.inspector.ayatOnPage")} />
              {ayat.length > 0 ? (
                <div className="flex flex-wrap gap-1.5">
                  {ayat.map((aya) => (
                    <button
                      key={formatAyaRef(aya.sura, aya.aya)}
                      type="button"
                      onClick={() => onSelect({ kind: "aya", sura: aya.sura, aya: aya.aya })}
                      dir="ltr"
                      className="h-[34px] cursor-pointer rounded-control border border-rule-2 bg-card px-3 font-mono text-[13px] text-ink transition-colors hover:bg-sunk"
                    >
                      {formatAyaRef(aya.sura, aya.aya)}
                    </button>
                  ))}
                </div>
              ) : (
                <p className="m-0 text-[13px] text-ink-3">{t("viewer.inspector.noAyat")}</p>
              )}
              <p className="m-0 text-[13px] leading-[1.55] text-ink-2">
                {t("viewer.inspector.hint")}
              </p>
            </section>
          )}
        </>
      )}
    </aside>
  );
}
