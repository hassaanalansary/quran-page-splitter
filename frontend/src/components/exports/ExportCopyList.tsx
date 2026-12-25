import { Download, Trash2 } from "lucide-react";
import { useTranslation } from "react-i18next";

import { fmtDate, humanSize } from "@/components/app/details/helpers";
import { mediaUrl, type ExportCopy } from "@/lib/api";

type Props = {
  copies: ExportCopy[];
  /** Given to the owner only. */
  onDelete?: (copy: ExportCopy) => void;
};

/** The finished copies, newest first: the settings each was made with, and its two zips. */
export function ExportCopyList({ copies, onDelete }: Props) {
  const { t } = useTranslation();
  return (
    <ul className="m-0 flex list-none flex-col gap-2.5 p-0">
      {copies.map((copy) => (
        <li
          key={copy.id}
          className="flex flex-wrap items-center justify-between gap-x-5 gap-y-3 rounded-card border border-rule bg-sheet px-4 py-3"
        >
          <div className="flex min-w-0 flex-col gap-0.5">
            <span className="flex flex-wrap items-center gap-2 text-[14px] font-semibold">
              {t("exports.settings", {
                dpi: copy.line_png_dpi,
                size: t(`details.ex_size_${copy.line_png_size}`),
              })}
              {copy.is_outdated && (
                <span className="rounded-pill bg-warn-wash px-2 py-0.5 text-[12px] font-semibold text-warn-text">
                  {t("exports.outdated")}
                </span>
              )}
            </span>
            <span className="text-[12.5px] text-ink-3">
              {t("exports.copyFacts", {
                pages: copy.page_count.toLocaleString(),
                date: fmtDate(copy.exported_at),
              })}
            </span>
          </div>
          <div className="flex flex-wrap gap-2">
            <ZipLink
              url={copy.lines_zip_url}
              label={t("gallery.detail.imagesTitle")}
              bytes={copy.lines_zip_bytes}
            />
            <ZipLink
              url={copy.data_zip_url}
              label={t("gallery.detail.fullTitle")}
              bytes={copy.data_zip_bytes}
            />
            {onDelete && (
              <button
                type="button"
                onClick={() => onDelete(copy)}
                className="inline-flex min-h-10 cursor-pointer items-center gap-2 rounded-control border border-rule-2 bg-card px-3.5 text-[13.5px] font-semibold text-stop-text transition-colors hover:bg-stop-wash"
              >
                <Trash2 className="h-[14px] w-[14px] flex-none" aria-hidden="true" />
                {t("common.delete")}
              </button>
            )}
          </div>
        </li>
      ))}
    </ul>
  );
}

function ZipLink({ url, label, bytes }: { url: string; label: string; bytes: number }) {
  return (
    <a
      href={mediaUrl(url)}
      download
      className="inline-flex min-h-10 items-center gap-2 rounded-control border border-rule-2 bg-card px-3.5 text-[13.5px] font-semibold text-ink no-underline transition-colors hover:bg-sunk"
    >
      <Download className="h-[14px] w-[14px] flex-none" aria-hidden="true" />
      {label}
      <span dir="ltr" className="font-mono text-[12px] font-normal text-ink-3">
        {humanSize(bytes)}
      </span>
    </a>
  );
}
