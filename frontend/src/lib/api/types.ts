// TypeScript mirror of the Django Ninja API contract (see backend/api/views/*).
// Bbox fields on lines/segments are FLAT (bbox_x/y/w/h); page/template bounds use
// the nested {x,y,w,h} RectSchema.

export type Rect = { x: number; y: number; w: number; h: number };

// ── Reference data ──────────────────────────────────────────────────────────
export type Sura = {
  number: number;
  name_arabic: string;
  transliteration: string;
  aya_count: number | null;
};

/** A qiraa (recitation school); `name` is the value stored on a mushaf. */
export type Qiraa = {
  name: string;
  counting_system: string;
};

// ── Mushaf ──────────────────────────────────────────────────────────────────
export type Mushaf = {
  id: string;
  name: string;
  qiraa: string | null;
  pdf_page_count: number;
  first_quran_pdf_page: number;
  last_quran_pdf_page: number;
  logical_page_count: number;
  processed_page_count: number;
  reviewed_page_count: number;
  /** Cover thumbnail (first physical PDF page); null until generated. */
  thumbnail_url: string | null;
  /** "published" means it is listed in the public gallery. */
  visibility: "private" | "published";
  created_at: string;
  updated_at: string;
};

export type MushafStatus = "empty" | "partial" | "processed" | "completed";

/** The page counts `mushafStatus` reads — shared by `Mushaf` and `GalleryItem`,
 * so a gallery card can show the same status as the owner's own card. */
export type PageCounts = Pick<
  Mushaf,
  "logical_page_count" | "processed_page_count" | "reviewed_page_count"
>;

/** Derive a coarse pipeline status from a mushaf's page counts. */
export function mushafStatus(m: PageCounts): MushafStatus {
  const total = m.logical_page_count;
  if (m.processed_page_count === 0) return "empty";
  if (total > 0 && m.reviewed_page_count >= total) return "completed";
  if (m.processed_page_count >= total) return "processed";
  return "partial";
}

/** Counting-system summary attached to the mushaf detail payload. */
export type CountingSystemInfo = {
  name: string;
  name_arabic: string;
  total_ayat: number;
};

/** GET /api/mushafs/{id} — the list shape plus detail-only fields. */
export type MushafDetail = Mushaf & {
  counting_system: CountingSystemInfo | null;
  pdf_url: string | null;
  pdf_file_size: number;
  pdf_original_name: string;
  published_at: string | null;
  description: string;
  /** How tall each exported line PNG is — see `LinePngSize`. */
  line_png_size: LinePngSize;
  /** The resolution exported line PNGs are written at — see `LinePngDpi`. */
  line_png_dpi: LinePngDpi;
  /** Pages whose line cuts a person marked checked in Finalize. */
  finalized_page_count: number;
  /** The padding the latest checked pages agree on, put on each page that opens
   * in Finalize with none yet; null while they differ. */
  usual_line_padding: number | null;
  /** How the latest checked pages finished their sura headers, for the headers of
   * a page that opens with its lines unpadded; null until there are enough. */
  usual_sura_header: UsualSuraHeader | null;
  /** Whether word detection checks a word against the dots its spelling expects.
   * A fact about the printing, not about the text — see `IjamMode`. */
  ijam_mode: IjamMode;
};

/** Whether this mushaf's script draws dots the way the stored text describes.
 *
 * The text says which letters are conventionally distinguished by dots and says
 * nothing about whether a given mushaf draws them. Maghribi puts fa's dot below
 * where the table puts it above, and a mushaf may leave a final ya undotted — so
 * on those, every word containing them would be reported short.
 *
 * There is no "enforce": a mode that let the expectation *reject* a reading was
 * built and removed, because by the time the check runs the engine has one
 * candidate left. See `core/word_boundary/inputs.py`. */
export type IjamMode = "report" | "ignore";

/** How tall an exported line PNG is; every line keeps the page column's width.
 * `box`: the line's own box. `uniform`: padded with transparent space to the
 * page's largest line. `tight`: cut to the line's first and last inked row.
 * `tight_uniform`: cut tight, then padded to the page's tallest tight line. */
export const LINE_PNG_SIZES = ["box", "uniform", "tight", "tight_uniform"] as const;
export type LinePngSize = (typeof LINE_PNG_SIZES)[number];

/** The resolution an exported line PNG is written at. Every page is worked on at
 * 300 DPI; only the finished line image is scaled down to this. */
export const LINE_PNG_DPIS = [300, 200, 150] as const;
export type LinePngDpi = (typeof LINE_PNG_DPIS)[number];

export type MushafCreateResult = {
  mushaf: Mushaf;
  warnings: { duplicate_file: boolean };
};

export type MushafPatch = Partial<{
  name: string;
  qiraa: string | null;
  first_quran_pdf_page: number;
  last_quran_pdf_page: number;
  line_png_size: LinePngSize;
  line_png_dpi: LinePngDpi;
  ijam_mode: IjamMode;
}>;

// ── Templates ───────────────────────────────────────────────────────────────

/** Every template a mushaf can carry, in the order the capture step offers them.
 *
 * One list, because it was three: the capture step, the details rail and the
 * activity feed each hardcoded the same two types, and the last two did it as a
 * binary ternary that would have labelled anything new "Sura header". Anything
 * that needs to enumerate template types reads this. */
export const TEMPLATE_TYPES = ["sura_header", "aya_separator", "sajda", "rub_hizb"] as const;

export type TemplateType = (typeof TEMPLATE_TYPES)[number];

/** The two a mushaf cannot be processed without — `_required_templates` refuses
 * a run lacking either. The symbols are deliberately *not* here: they only affect
 * the lines that print them, and requiring them would mark every mushaf captured
 * before they existed incomplete. */
export const REQUIRED_TEMPLATE_TYPES = ["sura_header", "aya_separator"] as const;

export type Template = {
  id: string;
  type: TemplateType;
  image_url: string;
  /** `{x,y,w,h}` when an ignore region is set, else `{}`. */
  ignore_rects: Rect | Record<string, never>;
};

// ── Per-page coordinate model (review surface) ──────────────────────────────
export type LineType = "text" | "sura_header" | "besmella";

export type Segment = {
  id?: string;
  segment_order: number;
  bbox_x: number;
  bbox_w: number;
  has_separator: boolean;
  /** Derived server-side; ignored on save. */
  aya_number: number | null;
  /** Echoed from the parent line; ignored on save. */
  sura_number?: number | null;
};

export type Line = {
  id?: string;
  line_number: number;
  type: LineType;
  sura_number: number | null;
  bbox_x: number;
  bbox_y: number;
  bbox_w: number;
  bbox_h: number;
  segments: Segment[];
  /** Cut-layer erase strokes (from GET pages/{n}); absent on the review-save path. */
  erase_strokes?: EraseStroke[];
  /** Whether the export cuts the ink reaching over the line's top or bottom edge
   * (from GET pages/{n}); absent on the review-save path. */
  erase_edge_ink?: boolean;
  /** Media URL of the exported PNG, or null when this line was never exported. */
  line_png?: string | null;
};

export type PageData = {
  page_number: number;
  bbox: Rect | null;
  /** A person marked this page's line cuts checked in Finalize. */
  lines_finalized?: boolean;
  /** The padding the lines were given in Finalize as of the last save there;
   * null until then, and again once the lines are rebuilt. */
  line_padding?: number | null;
  /** The same for the page's sura headers; null on a page without one. */
  sura_header_padding?: number | null;
  lines: Line[];
};

/** Each null when the latest checked pages differ on it. */
export type UsualSuraHeader = {
  /** The padding they all gave their sura headers. */
  padding: number | null;
  /** Whether they all had their headers' edge ink erased. */
  erase_edge_ink: boolean | null;
};

export type PageSura = { number: number; transliteration: string; name_arabic: string };

/** Per-page summary (page rail indicator + the details Pages tab). */
export type PageSummary = {
  page_number: number;
  reviewed: boolean;
  /** A person marked this page's line cuts finished in Finalize. */
  lines_finalized: boolean;
  /** Resolved physical PDF page (override or derived from the Quran range). */
  source_pdf_page: number;
  lines: number;
  /** Aya-closing segments (has_separator=true). */
  ayat: number;
  segments: number;
  has_header: boolean;
  suras: PageSura[];
};

export type PageSave = {
  bbox: Rect;
  lines: Line[];
};

// ── Processing ──────────────────────────────────────────────────────────────
export type ProcessSettings = {
  padding: number;
  expected_lines: number;
  sura_header_slots: number;
  sura_header_threshold: number;
  max_sura_headers: number;
  match_threshold: number;
  alternate_horizontal_margin: boolean;
  prefer_acceleration: boolean;
};

export type ProcessRequest = ProcessSettings & {
  page_range_start: number;
  page_range_end: number;
  start_sura: number;
  start_aya: number;
  bounds: Rect;
};

/** One engine page dict (shape kept loose). */
export type ProcessPageResult = {
  page_number: number;
  [key: string]: unknown;
};

/** Detection diagnostics attached to an abort — all positions are page-pixel
 * coordinates; helps the user see WHY detection missed. */
export type AbortDiagnostics = {
  headers: { x: number; y: number; w: number; h: number; score: number; slots: number }[];
  text_regions: { x: number; y: number; w: number; h: number; expected_lines: number }[];
  lines: {
    index: number;
    x: number;
    y: number;
    w: number;
    h: number;
    slots: number;
    is_sura: boolean;
  }[];
};

/** Engine abort detail — a line-count mismatch on one page. */
export type AbortInfo = {
  page_index: number;
  filename: string;
  status: string;
  expected_lines: number | null;
  detected_lines: number | null;
  detected_slots: number | null;
  diagnostics: AbortDiagnostics | null;
  /** URLs of the aborted page's per-line debug PNGs. */
  debug_images: string[];
};

/** A job's state. `queued` and `running` are active: the job holds its mushaf.
 * Every other state is one a job settles in. */
export type ProcessJobState =
  /** Requested, and waiting for a worker to start it. */
  | "queued"
  | "running"
  | "completed"
  | "aborted_line_detection"
  | "cancelled"
  | "error"
  /** The worker that owned the run stopped reporting — a restart or a crash.
   * Set by whichever process notices the silence, never by the run itself. */
  | "interrupted";

/** What the run is doing right now — drives the progress label. */
export type ProcessJobPhase = "starting" | "rendering" | "detecting" | "saving" | "finished";

/** Which engine a run drives: detection walks pages, calibration processes one page
 * for review — or, as `calibration_batch`, a range of pages. `words` names the word
 * runs of old, which history still lists. */
export type ProcessJobKind =
  | "detection"
  | "words"
  | "calibration"
  | "calibration_batch"
  | "library_rebuild"
  | "line_export";

/** Why a calibration batch processes a page, or leaves it alone — see
 * backend/api/services/calibration_batch.py. `drafted` is only a plan's word: such a
 * draft is processed again if its lines changed (`stale`), else left (`current`). */
export type BatchReason =
  | "new"
  | "refresh"
  | "stale"
  | "drafted"
  | "current"
  | "confirmed"
  | "not_reviewed"
  | "not_numbered"
  | "missing";

/** A calibration batch's account of its range, written as it goes. */
export type CalibrationBatchReport = {
  first: number;
  last: number;
  refresh: boolean;
  /** Pages the plan expected to process when the batch started. */
  planned: number;
  processed: number[];
  skipped: Partial<Record<BatchReason, number[]>>;
  failed: { page: number; error: string }[];
  /** Seconds spent processing, over the pages processed so far. */
  busy_seconds: number;
};

/** Live state of a processing run (POST /process, GET /process/job).
 *
 * The backend owns the run; the client only starts it, polls this, and may ask
 * it to stop. Keyed by mushaf server-side, so a reload finds a run in flight. */
export type ProcessJob = {
  id: string;
  mushaf_id: string;
  state: ProcessJobState;
  /** A queued job's place in the queue: how many queued jobs were requested
   * before it. Null once the job is no longer queued. */
  queue_position: number | null;
  phase: ProcessJobPhase;
  page_range_start: number;
  page_range_end: number;
  /** Pages in the requested range. */
  total: number;
  /** Pages already written to the database — durable, survives a cancel. */
  pages_saved: number;
  current_page: number | null;
  /** A cancel has been asked for but the run hasn't settled yet. */
  cancel_requested: boolean;
  /** When the job was asked for. */
  requested_at: string;
  /** When a worker began it. Null while the job is queued, and for a job that was
   * cancelled before it started. */
  run_started_at: string | null;
  ended_at: string | null;
  run_id: string | null;
  log_url: string | null;
  /** Page to resume from: the one detection failed on, or the one a cancel
   * stopped before. */
  stopped_on_page: number | null;
  abort_info: AbortInfo | null;
  error: string | null;
  start_sura: number | null;
  start_aya: number | null;
  end_sura: number | null;
  end_aya: number | null;
  /** Which engine this run drives. Both share the table — see ProcessJob in
   * backend/api/models.py — so a poller must know which one it is looking at. */
  kind: ProcessJobKind;
  /** Word runs count lines, not pages: read this against `total`, and leave
   * `pages_saved` alone (it stays 0 for the whole run). */
  lines_done: number;
  /** Calibration batches only: what has happened to each page of the range. */
  report?: CalibrationBatchReport | null;
};

export const PROCESS_JOB_DONE: readonly ProcessJobState[] = [
  "completed",
  "aborted_line_detection",
  "cancelled",
  "error",
  "interrupted",
];

/** Has this run come to rest? Deliberately NOT a type predicate: a settled job
 * is still a job, so narrowing on it would resolve the other branch to `never`. */
export function isJobSettled(job: ProcessJob | null | undefined): boolean {
  return !!job && PROCESS_JOB_DONE.includes(job.state);
}

/** Is this job queued or running? An active job is the one to poll, and it
 * holds its mushaf: nothing else can be started there until it settles. */
export function isJobActive(job: ProcessJob | null | undefined): boolean {
  return !!job && !isJobSettled(job);
}

/** Is this job waiting for a worker? Nothing of it has run yet. */
export function isJobQueued(job: ProcessJob | null | undefined): boolean {
  return job?.state === "queued";
}

/** Did this job settle without ever starting? It was cancelled while it waited,
 * or no worker picked it up. */
export function didJobNeverStart(job: ProcessJob | null | undefined): boolean {
  return !!job && isJobSettled(job) && job.run_started_at === null;
}

/** One stored processing run (GET /api/mushafs/{id}/runs, newest first). */
export type Run = {
  id: string;
  /** Chronological (oldest = 1), stable regardless of display order. */
  run_number: number;
  created_at: string;
  status: "completed" | "aborted_line_detection" | "error" | string;
  page_range_start: number;
  page_range_end: number;
  /** Pages currently attributed to this run. */
  pages_saved: number;
  settings: Record<string, unknown>;
  abort_info: AbortInfo | null;
  log_url?: string | null;
};

/** One slice of a run's log (GET /api/mushafs/{id}/runs/{runId}/log/tail).
 * Polled while a run is in flight; `offset` is fed back in to resume. */
export type RunLogTail = {
  /** Send this back as `offset` on the next poll. */
  offset: number;
  /** Current size of the log; `offset < size` means more is already waiting. */
  size: number;
  text: string;
  /** The log was replaced or truncated — drop what you have and start over. */
  reset: boolean;
};

/** Aggregate detection counts (GET /api/mushafs/{id}/stats). */
export type MushafStats = {
  lines_cut: number;
  segments: number;
  ayat_found: number;
  sura_headers: number;
  besmella_lines: number;
  exported_pngs: number;
};

export type ActivityType =
  | "mushaf_created"
  | "bounds_set"
  | "template_saved"
  | "run_finished"
  | "review_saved"
  | "lines_exported"
  | "words_detected"
  | "words_edited";

/** One audit-feed entry (GET /api/mushafs/{id}/activity, newest first). */
export type ActivityEvent = {
  id: string;
  type: ActivityType | string;
  payload: Record<string, unknown>;
  created_at: string;
};

// ── Finalize + export ───────────────────────────────────────────────────────
export type EraseStroke = {
  brush_size: number;
  /** [x, y] points in source-image (page) pixel space. */
  points: [number, number][];
};

export type FinalizeLine = {
  line_number: number;
  bbox_override: Rect | null;
  erase_strokes: EraseStroke[];
  erase_edge_ink: boolean;
};

export type ExportResult = {
  page_number: number;
  exported: number;
  lines: { line_number: number; line_png: string }[];
};

export const DEFAULT_PROCESS_SETTINGS: ProcessSettings = {
  padding: 0,
  expected_lines: 15,
  sura_header_slots: 1,
  sura_header_threshold: 0.6,
  max_sura_headers: 3,
  match_threshold: 0.35,
  alternate_horizontal_margin: false,
  prefer_acceleration: true,
};

/** One line in the slim review payload — only what the review client consumes.
 * Ids, segment coordinates, and erase strokes are intentionally omitted. */
export type ReviewLine = {
  type: LineType;
  /** Anchor sura for header lines (null on text lines). */
  sura_number: number | null;
  bbox_x: number;
  bbox_y: number;
  bbox_w: number;
  bbox_h: number;
  /** Separator x-cuts (text lines only), ordered right→left by segment order. */
  cuts?: number[];
};

/** One page in the review payload — slim coordinate data, review flag, and the
 * (sura, aya) its processing run began at (null for manual pages). */
export type ReviewPage = {
  page_number: number;
  bbox: Rect | null;
  reviewed: boolean;
  run_start: { sura: number; aya: number } | null;
  lines: ReviewLine[];
};

/** Whole-document review payload (GET /api/mushafs/{id}/review-data). */
export type ReviewData = {
  start: { sura: number; aya: number };
  pages: ReviewPage[];
};

export type BulkSaveInput = {
  pages: { page_number: number; bbox: Rect; lines: Line[] }[];
  reviewed_pages: number[];
};
