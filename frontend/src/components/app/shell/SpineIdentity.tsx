import { Link } from "@tanstack/react-router";
import { ChevronLeft } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { OrnamentStrip } from "@/components/app/Ornament";
import type { StepSlug } from "@/components/app/details/helpers";
import { pageImageUrl, type MushafDetail } from "@/lib/api";
import { cn } from "@/lib/utils";

import type { StepStates } from "./context";

/** The identity block's line and bar: the progress of the phase you are in. */
function phaseProgress(
  slug: StepSlug,
  mushaf: MushafDetail,
  states: StepStates,
): { kind: "processed" | "reviewed" | "exported" | "ink"; done: number; total: number } {
  if (slug === "review") {
    return { kind: "reviewed", done: mushaf.reviewed_page_count, total: mushaf.logical_page_count };
  }
  if (slug === "finalize") {
    return {
      kind: "exported",
      done: states.stats?.exported_pngs ?? 0,
      total: states.stats?.lines_cut ?? 0,
    };
  }
  if (slug === "ink") {
    return { kind: "ink", done: states.inkProcessed, total: mushaf.logical_page_count };
  }
  return { kind: "processed", done: mushaf.processed_page_count, total: mushaf.logical_page_count };
}

/** The mushaf's block on deep lapis, atop the spine: its cover, the way back to its
 * overview, and the progress of the phase you are in. Folded, the cover is that way back
 * and carries the bar, and the words move to its tooltip. */
export function SpineIdentity({
  mushaf,
  active,
  states,
  folded,
}: {
  mushaf: MushafDetail;
  active: StepSlug;
  states: StepStates;
  folded: boolean;
}) {
  const { t } = useTranslation();
  const progress = phaseProgress(active, mushaf, states);
  const share = progress.total > 0 ? Math.min(1, progress.done / progress.total) : 0;
  const progressText =
    progress.kind === "ink"
      ? (states.steps.get("ink")?.detail ?? "")
      : progress.kind === "reviewed"
        ? t("shell.progressReviewed", { done: progress.done, total: progress.total })
        : progress.kind === "exported"
          ? t("shell.progressExported", { done: progress.done, total: progress.total })
          : t("shell.progressProcessed", { done: progress.done, total: progress.total });

  return (
    <div className="flex-none bg-deep text-on-deep max-lg:w-[236px]">
      {folded && (
        <Link
          to="/mushafs/$mushafId"
          params={{ mushafId: mushaf.id }}
          title={`${t("shell.overview")} · ${progressText}`}
          aria-label={t("shell.overview")}
          className="hidden flex-col items-center gap-2 px-2.5 pb-2.5 pt-3.5 lg:flex"
        >
          <MushafCover mushaf={mushaf} />
          <ProgressBar share={share} className="w-full" />
        </Link>
      )}
      <div className={cn("flex items-center gap-3 px-4 pb-3 pt-3.5", folded && "lg:hidden")}>
        <MushafCover mushaf={mushaf} />
        <span className="flex min-w-0 flex-1 flex-col gap-1">
          <Link
            to="/mushafs/$mushafId"
            params={{ mushafId: mushaf.id }}
            className="inline-flex items-center gap-1 text-[13.5px] font-semibold text-on-deep no-underline hover:underline"
          >
            <ChevronLeft className="h-3.5 w-3.5 flex-none rtl:rotate-180" aria-hidden="true" />
            {t("shell.overview")}
          </Link>
          <ProgressBar share={share} />
          <span className="text-[11.5px] text-on-deep-2">{progressText}</span>
        </span>
      </div>
      <OrnamentStrip height={8} />
    </div>
  );
}

function MushafCover({ mushaf }: { mushaf: MushafDetail }) {
  const [failed, setFailed] = useState(false);
  return (
    <span className="h-[46px] w-[34px] flex-none overflow-hidden bg-page shadow-[0_3px_8px_rgba(0,0,0,0.3)]">
      {!failed && (
        <img
          src={mushaf.thumbnail_url ?? pageImageUrl(mushaf.id, 1, mushaf.updated_at)}
          crossOrigin="anonymous"
          alt=""
          draggable={false}
          onError={() => setFailed(true)}
          className="h-full w-full object-cover object-top"
        />
      )}
    </span>
  );
}

function ProgressBar({ share, className }: { share: number; className?: string }) {
  return (
    <span className={cn("h-1 rounded-[2px] bg-on-deep/[0.16]", className)}>
      <span className="block h-1 rounded-[2px] bg-gold" style={{ width: `${share * 100}%` }} />
    </span>
  );
}
