import { useTranslation } from "react-i18next";

import type { ExportPage, ViewerAya } from "@/lib/api";
import {
  countWordsOfAyaOnPage,
  findLinesOfAya,
  formatAyaRef,
  formatLineSpan,
} from "@/lib/viewer/model";

import { DetailGrid, DetailHeading, DetailItem } from "./ViewerDetailParts";

type Props = {
  page: ExportPage;
  aya: ViewerAya;
  onClear: () => void;
  onPageChange: (page: number) => void;
};

/** A picked aya: its text, the lines it has a box on here, and where it ends. */
export function ViewerAyaDetails({ page, aya, onClear, onPageChange }: Props) {
  const { t } = useTranslation();
  const lines = findLinesOfAya(page, aya.sura, aya.aya);
  const here = countWordsOfAyaOnPage(page, aya.sura, aya.aya);

  let ends;
  if (aya.ends_on_page == null) {
    ends = t("viewer.aya.endsNowhere");
  } else if (aya.ends_on_page === page.page) {
    ends = t("viewer.aya.endsHere");
  } else {
    const target = aya.ends_on_page;
    ends = (
      <button
        type="button"
        onClick={() => onPageChange(target)}
        className="cursor-pointer border-0 bg-transparent p-0 font-semibold text-lapis-text hover:underline"
      >
        {t("viewer.aya.endsOn", { page: target })}
      </button>
    );
  }

  return (
    <section className="flex flex-col gap-3">
      <DetailHeading
        title={t("viewer.aya.heading", { ref: formatAyaRef(aya.sura, aya.aya) })}
        onClear={onClear}
      />
      {aya.text ? (
        <div
          dir="rtl"
          lang="ar"
          className="rounded-card border border-rule bg-page px-3 py-1.5 font-quran text-[24px] leading-[2] text-ink"
        >
          {aya.text}
        </div>
      ) : (
        <p className="m-0 text-[12.5px] text-ink-3">{t("viewer.aya.noText")}</p>
      )}
      <DetailGrid>
        <DetailItem label={t("viewer.aya.lines")} value={formatLineSpan(lines)} mono />
        <DetailItem
          label={t("viewer.aya.words")}
          value={
            <>
              {aya.word_count ?? "—"}
              {here > 0 && aya.word_count !== here && (
                <span className="ms-1.5 text-[12px] text-ink-3">
                  {t("viewer.aya.wordsHere", { count: here })}
                </span>
              )}
            </>
          }
        />
        <DetailItem label={t("viewer.aya.ends")} value={ends} wide />
      </DetailGrid>
      <p className="m-0 text-[12.5px] leading-[1.5] text-ink-2">{t("viewer.aya.note")}</p>
    </section>
  );
}
