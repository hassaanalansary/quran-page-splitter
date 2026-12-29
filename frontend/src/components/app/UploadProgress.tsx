import { useTranslation } from "react-i18next";

import type { UploadStage } from "@/lib/pdfUpload/createMushafFromPdf";

/** How far the upload of a PDF is. The bar is full while the server prepares the file. */
export function UploadProgress({ stage }: { stage: UploadStage }) {
  const { t } = useTranslation();
  const fraction = stage.name === "uploading" ? stage.fraction : stage.name === "preparing" ? 1 : 0;
  const percent = fraction === null ? null : Math.floor(fraction * 100);
  return (
    <div className="flex flex-col gap-1.5">
      <div className="flex items-center justify-between text-[13px] text-ink-2">
        <span role="status">{t(`createDialog.stage_${stage.name}`)}</span>
        {stage.name === "uploading" && percent !== null && (
          <span className="tabular-nums">{percent}%</span>
        )}
      </div>
      <div
        role="progressbar"
        aria-label={t("createDialog.creating")}
        aria-valuenow={percent ?? undefined}
        className="h-1.5 w-full overflow-hidden rounded-full bg-sunk"
      >
        <div
          className={`h-full rounded-full bg-lapis transition-[width] duration-300 ${
            stage.name === "uploading" && percent !== null ? "" : "animate-pulse"
          }`}
          style={{ width: `${percent ?? 100}%` }}
        />
      </div>
    </div>
  );
}
