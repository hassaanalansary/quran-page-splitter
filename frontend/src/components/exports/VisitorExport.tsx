import { useState } from "react";
import { useTranslation } from "react-i18next";

import {
  LINE_PNG_DPIS,
  LINE_PNG_SIZES,
  type ExportCopy,
  type ExportJob,
  type LinePngSettings,
} from "@/lib/api";

import { VisitorExportForm } from "./VisitorExportForm";

type Props = { mushafId: string; copies: ExportCopy[]; running: ExportJob[] };

/** A visitor's way to a copy that is not there. With nothing to download yet it is the
 * form itself; beside other copies, a button that opens it. Nothing once every size and
 * resolution has its copy. */
export function VisitorExport({ mushafId, copies, running }: Props) {
  const { t } = useTranslation();
  const [isOpen, setIsOpen] = useState(false);

  const isTaken = (settings: LinePngSettings) =>
    [...copies, ...running].some(
      (made) =>
        made.line_png_size === settings.line_png_size &&
        made.line_png_dpi === settings.line_png_dpi,
    );
  const firstFree = listEverySetting().find((settings) => !isTaken(settings));
  if (!firstFree) return null;

  if (copies.length === 0 && running.length === 0) {
    return (
      <VisitorExportForm
        mushafId={mushafId}
        title={t("exports.visitorTitle")}
        body={t("exports.visitorBody")}
        initial={firstFree}
        isTaken={isTaken}
      />
    );
  }
  if (!isOpen) {
    return (
      <button
        type="button"
        aria-expanded={false}
        onClick={() => setIsOpen(true)}
        className="inline-flex h-10 cursor-pointer items-center self-start rounded-control border border-rule-2 bg-card px-4 text-[13.5px] font-semibold text-ink transition-colors hover:bg-sheet"
      >
        {t("exports.visitorOtherTitle")}
      </button>
    );
  }
  return (
    <VisitorExportForm
      mushafId={mushafId}
      title={t("exports.visitorOtherTitle")}
      body={t("exports.visitorOtherBody")}
      initial={firstFree}
      isTaken={isTaken}
      onStarted={() => setIsOpen(false)}
    />
  );
}

/** Every size and resolution there is, the usual 200 DPI ones first. */
function listEverySetting(): LinePngSettings[] {
  const dpis = [...LINE_PNG_DPIS].sort((a, b) => Number(b === 200) - Number(a === 200));
  return dpis.flatMap((dpi) =>
    LINE_PNG_SIZES.map((size) => ({ line_png_size: size, line_png_dpi: dpi })),
  );
}
