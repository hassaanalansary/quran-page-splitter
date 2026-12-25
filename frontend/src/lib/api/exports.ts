// A mushaf's export copies: `lines.zip` and `export.zip` made once by a job, stored, and
// downloaded from then on. Each choice of line image size and DPI has a copy of its own.
// See backend/api/services/exports/.
import { apiDelete, apiGet, apiJson } from "./http";
import {
  PROCESS_JOB_DONE,
  type LinePngDpi,
  type LinePngSize,
  type ProcessJobPhase,
  type ProcessJobState,
} from "./types";

export type LinePngSettings = { line_png_size: LinePngSize; line_png_dpi: LinePngDpi };

/** One finished copy: two zips made with the same settings. */
export type ExportCopy = LinePngSettings & {
  id: string;
  page_count: number;
  exported_at: string;
  /** The mushaf was edited after this copy was made. */
  is_outdated: boolean;
  lines_zip_url: string;
  lines_zip_bytes: number;
  data_zip_url: string;
  data_zip_bytes: number;
};

/** One export being made, or the last one that ended. */
export type ExportJob = LinePngSettings & {
  id: string;
  state: ProcessJobState;
  phase: ProcessJobPhase;
  /** How many queued jobs are ahead of it. Null once it is no longer queued. */
  queue_position: number | null;
  total: number;
  pages_saved: number;
  /** The page that could not be exported, when that is why the export failed. */
  stopped_on_page: number | null;
  cancel_requested: boolean;
  requested_at: string;
  run_started_at: string | null;
  ended_at: string | null;
};

export type MushafExports = {
  /** Newest first. */
  copies: ExportCopy[];
  running: ExportJob[];
  /** The export asked for last, whatever became of it. */
  latest: ExportJob | null;
};

/** What a gallery visitor gets. */
export type GalleryExports = MushafExports & {
  /** Visitors may make a copy, in any size and resolution that has none yet. */
  visitor_can_export: boolean;
};

export function isExportEnded(job: ExportJob): boolean {
  return PROCESS_JOB_DONE.includes(job.state);
}

export function listExports(mushafId: string, signal?: AbortSignal): Promise<MushafExports> {
  return apiGet<MushafExports>(`/api/mushafs/${mushafId}/exports`, signal);
}

/** Make a copy with the settings saved on the mushaf: its reviewed pages, or every
 * processed one. It replaces the copy made with the same settings before. */
export function startExport(mushafId: string, reviewedOnly: boolean): Promise<ExportJob> {
  return apiJson<ExportJob>("POST", `/api/mushafs/${mushafId}/exports`, {
    reviewed_only: reviewedOnly,
  });
}

export function cancelExport(mushafId: string, jobId: string): Promise<ExportJob> {
  return apiJson<ExportJob>("POST", `/api/mushafs/${mushafId}/exports/${jobId}/cancel`);
}

/** Delete one finished copy, with both its zips. */
export function deleteExportCopy(mushafId: string, copyId: string): Promise<void> {
  return apiDelete(`/api/mushafs/${mushafId}/exports/${copyId}`);
}

/** The copies of a published mushaf. Works signed out. */
export function listGalleryExports(
  mushafId: string,
  signal?: AbortSignal,
): Promise<GalleryExports> {
  return apiGet<GalleryExports>(`/api/gallery/${mushafId}/exports`, signal);
}

/** Make a copy of a published mushaf, in settings that have none. Works signed out. */
export function startGalleryExport(
  mushafId: string,
  settings: LinePngSettings,
): Promise<ExportJob> {
  return apiJson<ExportJob>("POST", `/api/gallery/${mushafId}/exports`, settings);
}
