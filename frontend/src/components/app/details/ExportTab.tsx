import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { useState, type ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { toast } from "sonner";

import { BundlePanel } from "@/components/app/details/BundlePanel";
import { PublishPanel } from "@/components/app/details/PublishPanel";
import { DeleteExportCopyDialog } from "@/components/exports/DeleteExportCopyDialog";
import { ExportCopyList } from "@/components/exports/ExportCopyList";
import { ExportProgress } from "@/components/exports/ExportProgress";
import { LastExportFailure } from "@/components/exports/LastExportFailure";
import { LinePngSettingsPicker } from "@/components/exports/LinePngSettingsPicker";
import { useExportEnd } from "@/hooks/use-export-end";
import {
  ApiError,
  cancelExport,
  coordinatesUrl,
  queryKeys,
  startExport,
  updateMushaf,
  useCalibrationPages,
  useExports,
  type ExportCopy,
  type ExportJob,
  type LinePngDpi,
  type LinePngSize,
  type MushafDetail,
  type MushafStats,
  type PageSummary,
} from "@/lib/api";

const PRIMARY =
  "inline-flex h-10 cursor-pointer items-center justify-center rounded-control bg-lapis px-4 text-[13.5px] font-semibold text-on-lapis no-underline transition-colors hover:bg-lapis/90 disabled:cursor-not-allowed disabled:opacity-50";
const SECONDARY =
  "inline-flex h-10 cursor-pointer items-center justify-center rounded-control border border-rule-2 bg-card px-4 text-[13.5px] font-semibold text-ink no-underline transition-colors hover:bg-sheet disabled:cursor-not-allowed disabled:opacity-50";

/** One export: its title and state, the headline number, then the rest. */
function ExportSection({
  title,
  pill,
  children,
}: {
  title: string;
  pill: { label: string; tone: "done" | "warn" | "plain" };
  children: ReactNode;
}) {
  const tone =
    pill.tone === "done"
      ? "bg-done-wash text-done-text"
      : pill.tone === "warn"
        ? "bg-warn-wash text-warn-text"
        : "bg-sunk text-ink-2";
  const dot = pill.tone === "done" ? "bg-done" : pill.tone === "warn" ? "bg-warn" : "bg-ink-4";
  return (
    <section className="flex flex-col gap-3.5 rounded-panel border border-rule bg-card p-[22px]">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="m-0 font-display text-[22px] font-semibold">{title}</h2>
        <span
          className={`inline-flex items-center gap-1.5 rounded-pill px-2.5 py-[3px] text-[12px] font-semibold ${tone}`}
        >
          <span className={`h-1.5 w-1.5 rounded-full ${dot}`} />
          {pill.label}
        </span>
      </div>
      {children}
    </section>
  );
}

function Headline({ value, label }: { value: number; label: string }) {
  return (
    <div className="flex flex-wrap items-baseline gap-2">
      <span className="font-display text-[32px] font-semibold leading-none">
        {value.toLocaleString()}
      </span>
      <span className="text-[13.5px] text-ink-3">{label}</span>
    </div>
  );
}

function KvList({ rows }: { rows: [string, string][] }) {
  return (
    <dl className="m-0 grid grid-cols-[repeat(auto-fit,minmax(180px,1fr))] gap-x-6 gap-y-1.5">
      {rows.map(([k, v]) => (
        <div key={k} className="flex justify-between gap-2 border-b border-rule-soft py-1">
          <dt className="font-mono text-[12px] text-ink-3">{k}</dt>
          <dd className="m-0 truncate font-mono text-[12px] font-semibold">{v}</dd>
        </div>
      ))}
    </dl>
  );
}

export function ExportTab({
  mushaf,
  stats,
  summaries,
}: {
  mushaf: MushafDetail;
  stats: MushafStats | undefined;
  summaries: PageSummary[] | undefined;
}) {
  const { t } = useTranslation();
  const queryClient = useQueryClient();
  const { data: exports } = useExports(mushaf.id);

  const pngSize = useMutation({
    mutationFn: (value: LinePngSize) => updateMushaf(mushaf.id, { line_png_size: value }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: queryKeys.mushaf(mushaf.id) }),
    onError: (e) => toast.error(e instanceof ApiError ? e.message : t("details.ex_sizeFailed")),
  });
  const pngDpi = useMutation({
    mutationFn: (value: LinePngDpi) => updateMushaf(mushaf.id, { line_png_dpi: value }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: queryKeys.mushaf(mushaf.id) }),
    onError: (e) => toast.error(e instanceof ApiError ? e.message : t("details.ex_dpiFailed")),
  });

  const refreshExports = () =>
    queryClient.invalidateQueries({ queryKey: queryKeys.exports(mushaf.id) });
  const start = useMutation({
    mutationFn: (reviewedOnly: boolean) => startExport(mushaf.id, reviewedOnly),
    onError: (e) => toast.error(e instanceof ApiError ? e.message : t("exports.startFailed")),
    onSettled: refreshExports,
  });
  const stop = useMutation({
    mutationFn: (job: ExportJob) => cancelExport(mushaf.id, job.id),
    onError: (e) => toast.error(e instanceof ApiError ? e.message : t("exports.stopFailed")),
    onSettled: refreshExports,
  });
  useExportEnd(exports, (job) => {
    if (job?.state === "completed") toast.success(t("exports.done"));
    if (job?.state === "cancelled") toast.info(t("exports.stopped"));
    // Everything under the mushaf's key: the counts, the activity, and the pages, whose
    // line images were written anew.
    queryClient.invalidateQueries({ queryKey: queryKeys.mushaf(mushaf.id) });
  });

  const processed = summaries ?? [];
  const reviewedPages = processed.filter((s) => s.reviewed);
  const linesCut = stats?.lines_cut ?? 0;
  const exported = stats?.exported_pngs ?? 0;
  const ayat = stats?.ayat_found ?? 0;
  const pngShare = linesCut > 0 ? Math.min(1, exported / linesCut) : 0;

  // The settings are saved on the mushaf, and an export reads them from there.
  const cannotStart = start.isPending || pngSize.isPending || pngDpi.isPending;

  return (
    <div className="flex flex-wrap items-start gap-6">
      <div className="flex min-w-0 flex-[999_1_560px] flex-col gap-6">
        <ExportSection
          title={t("details.ex_pngTitle")}
          pill={
            exported === 0
              ? { label: t("details.ex_notStarted"), tone: "plain" }
              : exported >= linesCut
                ? { label: t("details.ex_complete"), tone: "done" }
                : { label: t("details.ex_partial"), tone: "warn" }
          }
        >
          <Headline value={exported} label={t("details.ex_ofLines", { count: linesCut })} />
          <div className="h-1.5 rounded-[3px] bg-sunk">
            <div className="h-1.5 rounded-[3px] bg-done" style={{ width: `${pngShare * 100}%` }} />
          </div>
          <KvList
            rows={[
              [t("details.kv_format"), "transparent PNG"],
              [t("details.kv_path"), "media/mushafs/{id}/lines/…"],
              [t("details.kv_naming"), "page-{page}/line-{line}.png"],
            ]}
          />

          {/* Saved on the mushaf rather than asked per export: a page exported on its
              own, in Finalize, then has the size of the rest. */}
          <LinePngSettingsPicker
            audience="owner"
            size={mushaf.line_png_size}
            dpi={mushaf.line_png_dpi}
            onSizeChange={(size) => pngSize.mutate(size)}
            onDpiChange={(dpi) => pngDpi.mutate(dpi)}
            disabled={pngSize.isPending || pngDpi.isPending}
            note={exports?.copies.length ? t("exports.sizeNote") : undefined}
            dpiNote={t("exports.dpiNote")}
          />

          {processed.length > 0 && reviewedPages.length < processed.length && (
            <div className="flex items-start gap-2.5 rounded-lg bg-warn-wash px-3.5 py-[11px] text-[13.5px] leading-[1.45] text-warn-text">
              <span aria-hidden="true">⚠</span>
              <span>
                <strong>
                  {t("details.ex_onlyReviewed", {
                    reviewed: reviewedPages.length,
                    total: processed.length,
                  })}
                </strong>{" "}
                {t("details.ex_reviewWarn")}{" "}
                <Link
                  to="/mushafs/$mushafId/review"
                  params={{ mushafId: mushaf.id }}
                  search={{ page: processed.find((s) => !s.reviewed)?.page_number ?? 1 }}
                  className="font-semibold text-warn-text underline"
                >
                  {t("details.ex_goReview")}
                </Link>
              </span>
            </div>
          )}

          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              disabled={cannotStart || reviewedPages.length === 0}
              onClick={() => start.mutate(true)}
              className={PRIMARY}
            >
              {t("details.ex_reviewedBtn", { count: reviewedPages.length })}
            </button>
            <button
              type="button"
              disabled={cannotStart || processed.length === 0}
              onClick={() => start.mutate(false)}
              className={SECONDARY}
            >
              {t("details.ex_exportAll")}
            </button>
          </div>
          {exports && (
            <>
              <LastExportFailure latest={exports.latest} />
              <ExportProgress running={exports.running} onStop={(job) => stop.mutate(job)} />
            </>
          )}
        </ExportSection>

        {exports && <ExportCopies mushaf={mushaf} copies={exports.copies} />}

        <ExportSection
          title={t("details.ex_jsonTitle")}
          pill={
            ayat > 0
              ? { label: t("details.ex_ready"), tone: "done" }
              : { label: t("details.ex_noData"), tone: "plain" }
          }
        >
          <Headline value={ayat} label={t("details.ex_ayatAcross", { count: processed.length })} />
          <KvList
            rows={[
              [t("details.kv_schema"), "aya-bbox/v1"],
              [t("details.kv_perAya"), "{ sura, aya, rects[] }"],
              [t("details.kv_rect"), "{ x, y, w, h }"],
            ]}
          />
          <div>
            <a href={coordinatesUrl(mushaf.id)} download className={PRIMARY}>
              {t("details.ex_downloadJson")}
            </a>
          </div>
        </ExportSection>

        <FullExport mushafId={mushaf.id} />
      </div>

      <aside className="flex min-w-0 flex-[1_1_320px] flex-col gap-5">
        <PublishPanel mushaf={mushaf} />
        {/* The work itself, portable, as opposed to the rendered artifacts. */}
        <BundlePanel mushaf={mushaf} summaries={summaries} />
      </aside>
    </div>
  );
}

/** The copies ready to download, each one a pair of zips made with its own settings. */
function ExportCopies({ mushaf, copies }: { mushaf: MushafDetail; copies: ExportCopy[] }) {
  const { t } = useTranslation();
  const [copyToDelete, setCopyToDelete] = useState<ExportCopy | null>(null);
  return (
    <ExportSection
      title={t("exports.title")}
      pill={
        copies.length === 0
          ? { label: t("exports.none"), tone: "plain" }
          : copies.every((copy) => copy.is_outdated)
            ? { label: t("exports.outdated"), tone: "warn" }
            : { label: t("exports.count", { number: copies.length }), tone: "done" }
      }
    >
      <p className="m-0 text-[13.5px] leading-normal text-ink-2">
        {copies.length > 0 ? t("exports.copiesBody") : t("exports.noneBody")}
      </p>
      {copies.length > 0 && <ExportCopyList copies={copies} onDelete={setCopyToDelete} />}
      {copyToDelete && (
        <DeleteExportCopyDialog
          mushafId={mushaf.id}
          copy={copyToDelete}
          isOnlyPublicCopy={mushaf.visibility === "published" && copies.length === 1}
          onClose={() => setCopyToDelete(null)}
        />
      )}
    </ExportSection>
  );
}

/**
 * The full data export (schema mushaf-export/v2): every line, aya, word and blob — each
 * blob with its class and, for a mark, its type — in page pixels and in each line PNG's
 * own, with every line's word map and blob map. Calibrated pages carry the blobs; the
 * rest carry their word boxes. See backend/api/services/data_export.py.
 */
function FullExport({ mushafId }: { mushafId: string }) {
  const { t } = useTranslation();
  const { data: states } = useCalibrationPages(mushafId);
  const confirmed = (states ?? []).filter((row) => row.confirmed_revision !== null).length;
  const drafts = (states ?? []).filter(
    (row) => row.processed && row.confirmed_revision === null,
  ).length;

  return (
    <ExportSection
      title={t("details.ex_fullTitle")}
      pill={
        confirmed + drafts > 0
          ? { label: t("details.ex_fullPill", { count: confirmed + drafts }), tone: "done" }
          : { label: t("details.ex_fullWordsOnly"), tone: "plain" }
      }
    >
      <Headline value={confirmed} label={t("details.ex_fullConfirmed")} />
      <p className="m-0 text-[13.5px] leading-normal text-ink-2">
        {drafts > 0
          ? t("details.ex_fullDrafts", { count: drafts })
          : confirmed > 0
            ? t("details.ex_fullAllConfirmed")
            : t("details.ex_fullNone")}
      </p>
      <KvList
        rows={[
          [t("details.kv_schema"), "mushaf-export/v2"],
          [t("details.kv_spaces"), "page px + line-PNG px"],
          [t("details.kv_perWord"), "{ id, ref, text, box, ink }"],
          [t("details.kv_perBlob"), "{ class, type, words, box }"],
          [t("details.kv_maps"), "words + blobs PNG"],
        ]}
      />
      <p className="m-0 text-[12.5px] leading-snug text-ink-3">
        {t("details.ex_fullHelp")} {t("exports.inEachCopy", { title: t("exports.title") })}
      </p>
    </ExportSection>
  );
}
