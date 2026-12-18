import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { toast } from "sonner";

import { useTypeName } from "@/components/calibration/labels";
import type { ExportLine, ExportPage, ExportWord } from "@/lib/api";
import { countMarksOfWord, describeWordAsJson, formatRect } from "@/lib/viewer/model";

import { DetailGrid, DetailHeading, DetailItem } from "./ViewerDetailParts";

type Props = {
  page: ExportPage;
  line: ExportLine;
  word: ExportWord;
  onClear: () => void;
};

/** A picked word: where it is in the text and on the page, its marks, and a copy of
 * its entry for someone writing code against the export. */
export function ViewerWordDetails({ page, line, word, onClear }: Props) {
  const { t } = useTranslation();
  const typeName = useTypeName();
  const [copied, setCopied] = useState(false);
  const marks = countMarksOfWord(line, word);
  const total = marks.reduce((sum, mark) => sum + mark.count, 0);

  useEffect(() => {
    if (!copied) return;
    const timer = window.setTimeout(() => setCopied(false), 2000);
    return () => window.clearTimeout(timer);
  }, [copied]);

  async function copy() {
    try {
      await navigator.clipboard.writeText(describeWordAsJson(page, line, word));
      setCopied(true);
    } catch {
      toast.error(t("viewer.word.copyFailed"));
    }
  }

  return (
    <section className="flex flex-col gap-3">
      <DetailHeading title={t("viewer.word.heading")} onClear={onClear} />
      <div
        dir="rtl"
        lang="ar"
        className="rounded-card border border-rule bg-page py-1 text-center font-quran text-[44px] leading-[1.7] text-ink"
      >
        {word.text || "—"}
      </div>
      <DetailGrid>
        <DetailItem label={t("viewer.word.reference")} value={word.ref ?? "—"} mono />
        <DetailItem label={t("viewer.word.line")} value={String(line.line)} mono />
        <DetailItem label={t("viewer.word.box")} value={formatRect(word.box.page)} mono wide />
        <DetailItem label={t("viewer.word.pngBox")} value={formatRect(word.box.png)} mono wide />
        {word.ink && (
          <>
            <DetailItem label={t("viewer.word.ink")} value={formatRect(word.ink.page)} mono wide />
            <DetailItem
              label={t("viewer.word.pngInk")}
              value={formatRect(word.ink.png)}
              mono
              wide
            />
          </>
        )}
      </DetailGrid>
      <div className="flex flex-col gap-2">
        <div className="text-[12px] text-ink-2">{t("viewer.word.marks", { count: total })}</div>
        {marks.length > 0 ? (
          <div className="flex flex-wrap gap-1.5">
            {marks.map((mark) => (
              <span
                key={mark.type ?? "untyped"}
                className="inline-flex items-center gap-1.5 rounded-pill border border-rule bg-card px-2.5 py-1 text-[12.5px] text-ink"
              >
                <span
                  aria-hidden="true"
                  className="h-2 w-2 rounded-[2px]"
                  style={{ background: "var(--ov-mark)" }}
                />
                {mark.type ? typeName(mark.type) : t("viewer.word.untyped")}
                <b className="text-ink-2">× {mark.count}</b>
              </span>
            ))}
          </div>
        ) : (
          <p className="m-0 text-[12.5px] text-ink-3">{t("viewer.word.noMarks")}</p>
        )}
      </div>
      <button
        type="button"
        onClick={() => void copy()}
        className="h-10 cursor-pointer rounded-control border border-rule-2 bg-card text-[13.5px] font-semibold text-ink transition-colors hover:bg-sunk"
      >
        {copied ? t("viewer.word.copied") : t("viewer.word.copy")}
      </button>
    </section>
  );
}
