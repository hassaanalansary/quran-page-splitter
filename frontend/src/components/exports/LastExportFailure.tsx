import { useTranslation } from "react-i18next";

import type { ExportJob } from "@/lib/api";

/** Says that the export asked for last did not finish. Nothing for one that did, that is
 * still running, or that was stopped on purpose. */
export function LastExportFailure({ latest }: { latest: ExportJob | null }) {
  const { t } = useTranslation();
  if (latest?.state !== "error" && latest?.state !== "interrupted") return null;
  return (
    <p
      role="status"
      className="m-0 rounded-lg bg-stop-wash px-3.5 py-[11px] text-[13.5px] leading-[1.45] text-stop-text"
    >
      {latest.state === "interrupted"
        ? t("exports.interrupted")
        : latest.stopped_on_page != null
          ? t("exports.failedOnPage", { page: latest.stopped_on_page })
          : t("exports.failed")}
    </p>
  );
}
