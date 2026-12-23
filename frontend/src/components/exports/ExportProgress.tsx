import type { TFunction } from "i18next";
import { useTranslation } from "react-i18next";

import type { ExportJob } from "@/lib/api";

type Props = {
  running: ExportJob[];
  /** Given to the owner only: a visitor's export belongs to every visitor waiting for it. */
  onStop?: (job: ExportJob) => void;
};

/** The exports being made now, each with how far it got. */
export function ExportProgress({ running, onStop }: Props) {
  const { t } = useTranslation();
  if (running.length === 0) return null;
  return (
    <div className="flex flex-col gap-2.5">
      {running.map((job) => (
        <div
          key={job.id}
          className="flex flex-col gap-2 rounded-card border border-lapis/30 bg-lapis-wash px-4 py-3"
        >
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex min-w-0 flex-col gap-0.5">
              <span className="text-[13.5px] font-semibold">
                {t("exports.settings", {
                  dpi: job.line_png_dpi,
                  size: t(`details.ex_size_${job.line_png_size}`),
                })}
              </span>
              <span className="text-[12.5px] text-ink-2">{describeProgress(job, t)}</span>
            </div>
            {onStop && !job.cancel_requested && (
              <button
                type="button"
                onClick={() => onStop(job)}
                className="inline-flex h-9 cursor-pointer items-center rounded-control border border-rule-2 bg-card px-3.5 text-[13px] font-semibold text-ink transition-colors hover:bg-sheet"
              >
                {t("exports.stop")}
              </button>
            )}
          </div>
          <div className="h-1.5 rounded-[3px] bg-sunk">
            <div
              className="h-1.5 rounded-[3px] bg-lapis"
              style={{ width: `${job.total > 0 ? (job.pages_saved / job.total) * 100 : 0}%` }}
            />
          </div>
        </div>
      ))}
      <span className="text-[12.5px] leading-snug text-ink-3">{t("exports.runsOnServer")}</span>
    </div>
  );
}

function describeProgress(job: ExportJob, t: TFunction): string {
  if (job.cancel_requested) return t("exports.stopping");
  if (job.state === "queued") {
    return job.queue_position
      ? t("exports.queuedBehind", { ahead: job.queue_position })
      : t("exports.queued");
  }
  if (job.phase === "saving") return t("exports.saving");
  return t("exports.pages", { done: job.pages_saved, total: job.total });
}
