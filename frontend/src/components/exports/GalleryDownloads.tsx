import { Link } from "@tanstack/react-router";
import { useEffect, type ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { toast } from "sonner";

import { useExportEnd } from "@/hooks/use-export-end";
import { galleryCoordinatesUrl, type GalleryExports } from "@/lib/api";

import { ExportCopyList } from "./ExportCopyList";
import { ExportProgress } from "./ExportProgress";
import { LastExportFailure } from "./LastExportFailure";
import { VisitorExport } from "./VisitorExport";

/** The viewer and the gallery cards link here for a whole mushaf's files. */
export const GALLERY_DOWNLOADS_ID = "downloads";

type Props = {
  mushafId: string;
  /** Undefined while loading, or when they could not be read. */
  exports: GalleryExports | undefined;
};

/** A published mushaf's downloads: what each file is, then the finished copies to pick
 * from, and a way to have one made in other settings. */
export function GalleryDownloads({ mushafId, exports }: Props) {
  const { t } = useTranslation();
  // The router looks for the link's target before this page has loaded its mushaf.
  useEffect(() => {
    if (window.location.hash === `#${GALLERY_DOWNLOADS_ID}`) {
      document.getElementById(GALLERY_DOWNLOADS_ID)?.scrollIntoView();
    }
  }, []);
  return (
    <section id={GALLERY_DOWNLOADS_ID} className="flex scroll-mt-6 flex-col gap-3.5">
      <div className="flex flex-wrap items-baseline justify-between gap-x-6 gap-y-1">
        <h2 className="m-0 font-display text-[24px] font-semibold">
          {t("gallery.detail.downloads")}
        </h2>
        <Link
          to="/export-format"
          className="text-[14px] font-semibold text-lapis-text no-underline hover:underline"
        >
          {t("gallery.detail.formatLink")}
        </Link>
      </div>
      <div className="grid grid-cols-[repeat(auto-fit,minmax(300px,1fr))] gap-4">
        <DownloadCard
          title={t("gallery.detail.coordinatesTitle")}
          format="JSON"
          body={t("gallery.detail.coordinatesBody")}
        >
          <a
            href={galleryCoordinatesUrl(mushafId)}
            download
            className="mt-auto inline-flex h-10 items-center justify-center rounded-control bg-lapis text-[14px] font-semibold text-on-lapis no-underline transition-colors hover:bg-lapis/90"
          >
            {t("gallery.detail.downloadJson")}
          </a>
        </DownloadCard>
        <DownloadCard
          title={t("gallery.detail.imagesTitle")}
          format="ZIP"
          body={t("gallery.detail.imagesBody")}
        />
        <DownloadCard
          title={t("gallery.detail.fullTitle")}
          format="mushaf-export/v2"
          body={t("gallery.detail.fullBody")}
        />
      </div>
      {exports && <WholeMushafFiles mushafId={mushafId} exports={exports} />}
    </section>
  );
}

/** Line images, and words, marks & maps: both zips of each copy, the copies being made,
 * and the way to another. */
function WholeMushafFiles({ mushafId, exports }: { mushafId: string; exports: GalleryExports }) {
  const { t } = useTranslation();
  const { copies, running, latest, visitor_can_export } = exports;
  const isEmpty = copies.length === 0 && running.length === 0;
  // Told to whoever watched it. The line below stays, so it is only for a mushaf that has
  // nothing else to show: a failed export is no news to someone who came for a copy.
  useExportEnd(exports, (job) => {
    if (job?.state === "completed") toast.success(t("exports.done"));
    if (job?.state === "error" || job?.state === "interrupted") toast.error(t("exports.failed"));
  });
  return (
    <>
      {copies.length > 0 && <ExportCopyList copies={copies} />}
      <ExportProgress running={running} />
      {isEmpty && <LastExportFailure latest={latest} />}
      {visitor_can_export && (
        <VisitorExport mushafId={mushafId} copies={copies} running={running} />
      )}
      {isEmpty && !visitor_can_export && (
        <p className="m-0 text-[13.5px] text-ink-3">{t("gallery.detail.noLineImages")}</p>
      )}
    </>
  );
}

function DownloadCard({
  title,
  format,
  body,
  children,
}: {
  title: string;
  format: string;
  body: string;
  children?: ReactNode;
}) {
  return (
    <div className="flex flex-col gap-2.5 rounded-card border border-rule bg-card p-[18px]">
      <div className="flex items-center justify-between gap-3">
        <span className="text-[16px] font-semibold">{title}</span>
        <span
          dir="ltr"
          className="rounded-[4px] bg-sunk px-2 py-0.5 font-mono text-[12px] text-ink-2"
        >
          {format}
        </span>
      </div>
      <p className="m-0 text-[13.5px] leading-[1.55] text-ink-2">{body}</p>
      {children}
    </div>
  );
}
