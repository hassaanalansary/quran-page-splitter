import { useQuery, useQueryClient } from "@tanstack/react-query";
import { createFileRoute, Link, useNavigate, useParams } from "@tanstack/react-router";
import { Play, Plus, Redo2, Trash2, Undo2 } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { toast } from "sonner";

import { Aside, Field, StatusLine, StepBody } from "@/components/app/Panel";
import { AyaPreviewDialog } from "@/components/app/AyaPreviewDialog";
import { CanvasHelp } from "@/components/app/CanvasHelp";
import { useLeaveGuard } from "@/components/app/LeaveGuard";
import { LineNavigator } from "@/components/app/LineNavigator";
import { BusyLabel, LoadingState } from "@/components/app/SatrLoader";
import { TourOverlay } from "@/components/app/tour/TourOverlay";
import { useStepTour, type TourStep } from "@/components/app/tour/useStepTour";
import { ReviewEditCanvas } from "@/components/canvas/ReviewEditCanvas";
import { RectInputs } from "@/components/canvas/RectInputs";
import { ToolButton } from "@/components/canvas/ToolToggle";
import { usePageImageUrl } from "@/hooks/use-page-image-url";
import {
  ApiError,
  bulkSavePages,
  getReviewData,
  queryKeys,
  useMushaf,
  useSuras,
  type BulkSaveInput,
  type Rect,
  type ReviewData,
  type Sura,
} from "@/lib/api";
import {
  editPageFromApiPage,
  fromApi,
  genId,
  reflowFrom,
  type EditLine,
  type EditLineType,
  type EditPage,
  type ReviewStore,
} from "@/lib/review/model";
import {
  ayaGroups,
  entrySignature,
  pageSignature,
  recompute,
  suraSpanPages,
  toApiPage,
  type DerivedLine,
} from "@/lib/review/recompute";

export const Route = createFileRoute("/mushafs/$mushafId/review")({
  validateSearch: (s: Record<string, unknown>) => ({ page: Math.max(1, Number(s.page) || 1) }),
  component: ReviewPage,
});

const HISTORY_LIMIT = 100;
const COALESCE_MS = 500;

const LINE_TYPE_VALUES: EditLineType[] = ["text", "sura_header", "besmella"];

/**
 * Match a shortcut by the PHYSICAL key, falling back to the character.
 *
 * `e.key` carries whatever the active layout produces, so on an Arabic keyboard
 * Ctrl+Z arrives as "ئ" and a `e.key === "z"` test silently fails — which is why
 * undo worked only some of the time. `e.code` is the key itself, independent of
 * layout. The `e.key` fallback covers layouts that move Z to another key (AZERTY)
 * and, because it lowercases, the shifted "Z" that Ctrl+Shift+Z actually sends.
 */
function matches(e: KeyboardEvent, code: string, letter: string): boolean {
  return e.code === code || e.key.toLowerCase() === letter;
}

function ReviewPage() {
  const { mushafId } = useParams({ from: "/mushafs/$mushafId/review" });
  const { page } = Route.useSearch();
  const navigate = useNavigate({ from: "/mushafs/$mushafId/review" });
  const queryClient = useQueryClient();
  const { t } = useTranslation();

  const { data: mushaf } = useMushaf(mushafId);
  const getPageImageUrl = usePageImageUrl(mushafId);
  const { data: suras } = useSuras(mushaf?.qiraa);
  // Own key (NOT under the mushaf prefix) so mushaf invalidations don't refetch
  // it, and no window-focus refetch — the store is authoritative for the session.
  const { data: reviewData } = useQuery({
    queryKey: ["review-data", mushafId],
    queryFn: ({ signal }) => getReviewData(mushafId, signal),
    refetchOnWindowFocus: false,
  });

  // ── editing store + undo/redo history ──────────────────────────────────────
  // history + index as ONE state so updates are atomic (see applyStore).
  const [hist, setHist] = useState<{ stack: ReviewStore[]; index: number }>({
    stack: [],
    index: -1,
  });
  const store = hist.stack[hist.index] ?? null;
  const [selectedUid, setSelectedUid] = useState<string | null>(null);
  // The selected separator (a cut within a text line), independent of the line
  // selection so its parent line's editor stays open while it's highlighted.
  const [selectedCut, setSelectedCut] = useState<{ uid: string; index: number } | null>(null);
  const [saving, setSaving] = useState(false);
  const [natural, setNatural] = useState<{ w: number; h: number } | null>(null);
  const [previewOpen, setPreviewOpen] = useState(false);
  // Bumped when the saved baseline changes without the store changing (post-save).
  const [baselineVersion, setBaselineVersion] = useState(0);

  const coalesceRef = useRef<{ key: string; at: number } | null>(null);
  const baselineRef = useRef<Map<number, string>>(new Map());
  // Saved numbering, page by page. Separate from `baselineRef` because a
  // renumber shifts a page's suras without touching its structure.
  const baselineEntryRef = useRef<Map<number, string>>(new Map());
  const baselineReviewedRef = useRef<Set<number>>(new Set());
  const builtForRef = useRef<string | null>(null);
  // Page whose first line we've already auto-selected, so entering a page selects
  // line 1 once (the navigator's "current line") without fighting later deselects.
  const selInitRef = useRef<number | null>(null);

  // Build the store for ALL logical pages exactly ONCE per mushaf. Later
  // refetches (focus, invalidations) must NOT rebuild — that would wipe local
  // edits. A different mushaf id (or a remount) triggers a fresh build.
  useEffect(() => {
    if (!reviewData || !mushaf) return;
    if (builtForRef.current === mushafId) return;
    builtForRef.current = mushafId;
    const next = fromApi(reviewData, mushaf.logical_page_count);
    baselineRef.current = new Map(next.pages.map((p) => [p.page_number, pageSignature(p)]));
    // Server data is self-consistent, so what it derives to now IS what it holds.
    // (Numbering doesn't depend on `suras` — only the overflow warnings do.)
    baselineEntryRef.current = new Map(
      recompute(next).pages.map((p) => [p.page_number, entrySignature(p)]),
    );
    baselineReviewedRef.current = new Set(
      next.pages.filter((p) => p.reviewed).map((p) => p.page_number),
    );
    coalesceRef.current = null;
    setHist({ stack: [next], index: 0 });
    setSelectedUid(null);
    setSelectedCut(null);
    selInitRef.current = null;
    setBaselineVersion((v) => v + 1);
  }, [reviewData, mushaf, mushafId]);

  // Push a store snapshot via a FUNCTIONAL update over the combined {stack,index}.
  // Rapid drag edits fire many events before React re-renders; a closure-based
  // update would read a stale index and corrupt the pointer (blanking the page
  // → "Loading…"). The functional updater always sees the latest state.
  const applyStore = useCallback((next: ReviewStore, key?: string) => {
    const now = Date.now();
    const prev = coalesceRef.current;
    const replace = !!key && !!prev && prev.key === key && now - prev.at < COALESCE_MS;
    coalesceRef.current = key ? { key, at: now } : null;
    setHist((h) => {
      if (replace && h.index >= 0) {
        const stack = h.stack.slice();
        stack[h.index] = next;
        return { stack, index: h.index };
      }
      const appended = [...h.stack.slice(0, h.index + 1), next];
      const stack = appended.length > HISTORY_LIMIT ? appended.slice(-HISTORY_LIMIT) : appended;
      return { stack, index: stack.length - 1 };
    });
  }, []);

  const canUndo = hist.index > 0;
  const canRedo = hist.index >= 0 && hist.index < hist.stack.length - 1;
  const undo = useCallback(() => {
    coalesceRef.current = null;
    setHist((h) => ({ ...h, index: Math.max(0, h.index - 1) }));
  }, []);
  const redo = useCallback(() => {
    coalesceRef.current = null;
    setHist((h) => ({ ...h, index: Math.min(h.stack.length - 1, h.index + 1) }));
  }, []);

  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      if (!(e.ctrlKey || e.metaKey)) return;
      const el = e.target as HTMLElement | null;
      // Defer only to a real native undo. A <select> has none, and bailing on it
      // meant Ctrl+Z did nothing at all right after picking a sura.
      const tag = el?.tagName ?? "";
      if (tag === "INPUT" || tag === "TEXTAREA" || el?.isContentEditable) return;
      if (matches(e, "KeyZ", "z") && !e.shiftKey) {
        e.preventDefault();
        if (canUndo) undo();
      } else if ((matches(e, "KeyZ", "z") && e.shiftKey) || matches(e, "KeyY", "y")) {
        e.preventDefault();
        if (canRedo) redo();
      }
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [undo, redo, canUndo, canRedo]);

  // ── derived numbering (mirrors the server) ─────────────────────────────────
  const derived = useMemo(() => (store ? recompute(store, suras) : null), [store, suras]);
  const currentEdit = store?.pages.find((p) => p.page_number === page) ?? null;
  const currentDerived = derived?.pages.find((p) => p.page_number === page) ?? null;
  const selectedEdit = currentEdit?.lines.find((l) => l.uid === selectedUid) ?? null;
  const selectedDerived = currentDerived?.lines.find((l) => l.uid === selectedUid) ?? null;
  const summarizeLine = useLineSummary();
  // The page's ayat as the downstream app sees them — one entry per aya, with
  // every rect it spans. Feeds the preview player.
  const previewAyat = useMemo(() => ayaGroups(currentDerived), [currentDerived]);
  const suraName = (n: number) =>
    suras?.find((s) => s.number === n)?.transliteration ?? t("review.suraFallback", { n });

  // Selection helpers: a line and a separator are selected independently, but
  // picking one clears the incompatible parts (a line-select drops any cut; a
  // cut-select pins its parent line so the editor stays open).
  const selectLine = useCallback((uid: string | null) => {
    setSelectedUid(uid);
    setSelectedCut(null);
  }, []);
  const selectCut = useCallback((uid: string, index: number) => {
    setSelectedUid(uid);
    setSelectedCut({ uid, index });
  }, []);

  // Landing on a page selects its first line — the navigator's starting "current
  // line" — once per page, so later manual deselection isn't undone.
  useEffect(() => {
    if (!currentEdit) return;
    if (selInitRef.current === page) return;
    selInitRef.current = page;
    setSelectedUid(currentEdit.lines[0]?.uid ?? null);
    setSelectedCut(null);
  }, [currentEdit, page]);

  // Content-dirty pages: structure changed, OR the numbering moved under them.
  // The second case is what a renumber from a sura header does to every page
  // after it — untouched structurally, but the suras the server holds are now
  // wrong, so they have to go back too.
  const dirtyPages = useMemo(() => {
    if (!store) return [] as number[];
    return store.pages
      .filter((p) => {
        if (pageSignature(p) !== baselineRef.current.get(p.page_number)) return true;
        // An empty page has no numbering to save; skip it so a renumber doesn't
        // drag every unprocessed page into the payload.
        if (!p.lines.length) return false;
        const d = derived?.pages.find((x) => x.page_number === p.page_number);
        return !!d && entrySignature(d) !== baselineEntryRef.current.get(p.page_number);
      })
      .map((p) => p.page_number);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [store, derived, baselineVersion]);

  // Pages marked reviewed in the client but not yet persisted.
  const reviewedPending = useMemo(() => {
    if (!store) return [] as number[];
    return store.pages
      .filter((p) => p.reviewed && !baselineReviewedRef.current.has(p.page_number))
      .map((p) => p.page_number);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [store, baselineVersion]);

  const unsavedCount = dirtyPages.length + reviewedPending.length;

  // Rail indicators derive from the live store (all pages are present).
  const railProcessed = useMemo(
    () => new Set((store?.pages ?? []).filter((p) => p.lines.length > 0).map((p) => p.page_number)),
    [store],
  );
  const railReviewed = useMemo(
    () => new Set((store?.pages ?? []).filter((p) => p.reviewed).map((p) => p.page_number)),
    [store],
  );

  const logicalCount = mushaf?.logical_page_count ?? 1;

  function goto(n: number) {
    navigate({ search: { page: Math.max(1, Math.min(logicalCount, n)) } });
  }

  // ── leave guard (free within the route; confirm on real navigation) ─────────
  const leaveDialog = useLeaveGuard({
    dirty: () => unsavedCount > 0,
    body: t("review.leaveBody", { count: unsavedCount }),
  });

  // ── mutation helpers (keyed by line uid; every edit lands in history) ───────
  const mutatePage = useCallback(
    (fn: (p: EditPage) => EditPage, key?: string) => {
      if (!store) return;
      applyStore(
        { ...store, pages: store.pages.map((p) => (p.page_number === page ? fn(p) : p)) },
        key,
      );
    },
    [store, page, applyStore],
  );

  const updateLine = useCallback(
    (uid: string, patch: Partial<EditLine>, key?: string) => {
      mutatePage(
        (p) => ({ ...p, lines: p.lines.map((l) => (l.uid === uid ? { ...l, ...patch } : l)) }),
        key,
      );
    },
    [mutatePage],
  );

  const updateLineBbox = (uid: string, bbox: Rect) => updateLine(uid, { bbox }, `bbox:${uid}`);
  // Double-click adds a cut and selects it, so its delete button is right there.
  const addCut = (uid: string, x: number) => {
    const line = currentEdit?.lines.find((l) => l.uid === uid);
    if (!line) return;
    const index = line.cuts.length;
    updateLine(uid, { cuts: [...line.cuts, Math.round(x)] });
    selectCut(uid, index);
  };
  const moveCut = (uid: string, i: number, x: number) => {
    const line = currentEdit?.lines.find((l) => l.uid === uid);
    if (!line) return;
    const cuts = line.cuts.slice();
    cuts[i] = Math.round(x);
    updateLine(uid, { cuts }, `sep:${uid}:${i}`);
  };
  const removeCut = (uid: string, i: number) => {
    const line = currentEdit?.lines.find((l) => l.uid === uid);
    if (line) updateLine(uid, { cuts: line.cuts.filter((_, idx) => idx !== i) });
    // Indices shift after a removal — drop the selection rather than mis-point it.
    setSelectedCut(null);
  };

  // Edit a line AND renumber every sura header after it, to the end of the
  // mushaf. Used for the three edits that move where a sura begins — see
  // `reflowFrom` for why the later anchors have to be released.
  const editLineAndReflow = useCallback(
    (uid: string, edit: (l: EditLine) => EditLine | null) => {
      if (!store) return;
      applyStore(reflowFrom(store, uid, edit));
    },
    [store, applyStore],
  );

  const setLineType = (uid: string, type: EditLineType) => {
    const line = currentEdit?.lines.find((l) => l.uid === uid);
    if (!line) return;
    const patch = (l: EditLine): EditLine => ({
      ...l,
      type,
      cuts: type === "text" ? l.cuts : [],
      sura: type === "sura_header" ? l.sura : undefined,
    });
    // Gaining or losing a header shifts every sura after it, so those two cases
    // renumber as well — not just an explicit sura pick.
    if (type === "sura_header" || line.type === "sura_header") editLineAndReflow(uid, patch);
    else updateLine(uid, patch(line));
    // A non-text line has no separators; clear any selection pointing at one.
    if (type !== "text" && selectedCut?.uid === uid) setSelectedCut(null);
  };

  // Anchor the running sura at a header. Every later header gives up its own
  // anchor so the correction carries across the whole mushaf.
  const setSura = (uid: string, sura: number) => editLineAndReflow(uid, (l) => ({ ...l, sura }));

  const deleteLine = (uid: string) => {
    const line = currentEdit?.lines.find((l) => l.uid === uid);
    if (line?.type === "sura_header") editLineAndReflow(uid, () => null);
    else mutatePage((p) => ({ ...p, lines: p.lines.filter((l) => l.uid !== uid) }));
    if (selectedUid === uid) setSelectedUid(null);
    if (selectedCut?.uid === uid) setSelectedCut(null);
  };

  const addLineAfter = (uid: string | null, type: EditLineType) => {
    const newUid = genId("line");
    // A sensible default box for a fresh line (esp. on a blank/manual page).
    const fresh: Rect = natural
      ? {
          x: Math.round(natural.w * 0.08),
          y: Math.round(natural.h * 0.08),
          w: Math.round(natural.w * 0.84),
          h: Math.max(40, Math.round(natural.h * 0.05)),
        }
      : { x: 20, y: 20, w: 600, h: 60 };
    mutatePage((p) => {
      const idx = uid ? p.lines.findIndex((l) => l.uid === uid) : p.lines.length - 1;
      const ref = idx >= 0 ? p.lines[idx] : null;
      const bbox: Rect = ref
        ? { x: ref.bbox.x, y: ref.bbox.y + ref.bbox.h + 10, w: ref.bbox.w, h: ref.bbox.h }
        : fresh;
      const lines = p.lines.slice();
      lines.splice(idx + 1, 0, { uid: newUid, type, bbox, cuts: [] });
      return { ...p, lines };
    });
    selectLine(newUid);
  };

  // ── persistence (fire-and-forget: never blocks navigation) ──────────────────
  function persist(input: BulkSaveInput): Promise<ReviewData | null> {
    return bulkSavePages(mushafId, input)
      .then((fresh) => {
        queryClient.invalidateQueries({ queryKey: queryKeys.processedPages(mushafId) });
        queryClient.invalidateQueries({ queryKey: queryKeys.stats(mushafId) });
        queryClient.invalidateQueries({ queryKey: queryKeys.activity(mushafId) });
        queryClient.invalidateQueries({ queryKey: queryKeys.mushaf(mushafId) });
        return fresh;
      })
      .catch((e) => {
        toast.error(e instanceof ApiError ? e.message : t("review.saveFailed"));
        return null;
      });
  }

  // Re-sync saved pages from the server's authoritative bulk-save response — the
  // backend is the source of truth between saves. A page edited DURING the save
  // (its signature no longer matches what we sent) is left local + dirty for the
  // next save; only cleanly round-tripped pages adopt the server version.
  function reconcileSaved(fresh: ReviewData, sent: Map<number, string>) {
    const freshByNum = new Map(fresh.pages.map((p) => [p.page_number, p]));
    const rebuilt = new Map<number, EditPage>();
    sent.forEach((_sig, n) => {
      const fp = freshByNum.get(n);
      if (fp) rebuilt.set(n, editPageFromApiPage(fp));
    });
    // Baseline = the server version's signature: reconciled pages become clean,
    // while a page re-edited mid-save keeps a different local signature → dirty.
    rebuilt.forEach((ep, n) => baselineRef.current.set(n, pageSignature(ep)));
    setHist((h) => {
      const cur = h.stack[h.index];
      if (!cur) return h;
      const pages = cur.pages.map((p) => {
        const sig = sent.get(p.page_number);
        if (sig === undefined || pageSignature(p) !== sig) return p;
        return rebuilt.get(p.page_number) ?? p;
      });
      const stack = h.stack.slice();
      stack[h.index] = { ...cur, pages };
      return { stack, index: h.index };
    });
  }

  // Mark reviewed is CLIENT-ONLY (persisted later by Save) → instant navigation.
  function markReviewedAndNext() {
    if (!store || !derived) return;
    const span = suraSpanPages(derived, page);
    const targets = new Set([page, ...span]);
    applyStore({
      ...store,
      pages: store.pages.map((p) => (targets.has(p.page_number) ? { ...p, reviewed: true } : p)),
    });
    if (span.length)
      toast.success(t("review.markedReviewed", { from: Math.min(...targets), to: page }));
    goto(page + 1);
  }

  function saveChanges() {
    if (!store || !derived || saving) return;
    const contentDirty = dirtyPages;
    const reviewedToSave = reviewedPending;
    if (!contentDirty.length && !reviewedToSave.length) {
      toast.info(t("review.nothingToSave"));
      return;
    }
    // Capture what we send so edits made after clicking Save stay dirty.
    const sent = new Map(
      contentDirty.map((n) => [n, pageSignature(store.pages.find((p) => p.page_number === n)!)]),
    );
    // The numbering going out with them becomes the new saved numbering.
    const sentEntries = new Map(
      contentDirty.map((n) => [n, entrySignature(derived.pages.find((p) => p.page_number === n)!)]),
    );
    const pages = contentDirty.map((n) => {
      const ep = store.pages.find((p) => p.page_number === n)!;
      const dp = derived.pages.find((p) => p.page_number === n)!;
      return toApiPage(ep, dp);
    });
    setSaving(true);
    persist({ pages, reviewed_pages: reviewedToSave }).then((fresh) => {
      setSaving(false);
      if (!fresh) return;
      reconcileSaved(fresh, sent);
      sentEntries.forEach((sig, n) => baselineEntryRef.current.set(n, sig));
      reviewedToSave.forEach((n) => baselineReviewedRef.current.add(n));
      setBaselineVersion((v) => v + 1);
      toast.success(
        reviewedToSave.length
          ? t("review.savedToastReviewed", {
              count: pages.length,
              reviewed: reviewedToSave.length,
            })
          : t("review.savedToast", { count: pages.length }),
      );
    });
  }

  function nextWarningPage() {
    if (!derived) return;
    const ordered = derived.pages.filter((p) => p.warnings > 0).map((p) => p.page_number);
    const target = ordered.find((n) => n > page) ?? ordered[0];
    if (target != null) goto(target);
  }

  const tourSteps: TourStep[] = [
    { target: "review-canvas", title: t("tour.review.t1_title"), body: t("tour.review.t1_body") },
    { target: "review-lines", title: t("tour.review.t2_title"), body: t("tour.review.t2_body") },
    { target: "review-save", title: t("tour.review.t3_title"), body: t("tour.review.t3_body") },
  ];
  const tour = useStepTour("review", tourSteps, (mushaf?.reviewed_page_count ?? 1) === 0);

  if (!mushaf) return null;

  // Plain instructions, not a checklist — reviewing a page isn't a linear
  // tick-list (you revisit lines, split, renumber), so nothing is "done" here.
  const guideItems = [
    t("guide.review.s1"),
    t("guide.review.s2"),
    t("guide.review.s3"),
    t("guide.review.s4"),
    t("guide.review.s5"),
  ];
  const status = !store ? undefined : unsavedCount > 0 ? (
    <StatusLine tone="warning">{t("stepStatus.reviewUnsaved", { count: unsavedCount })}</StatusLine>
  ) : derived && derived.totalWarnings > 0 ? (
    <StatusLine tone="warning">
      {t("stepStatus.reviewWarnings", { count: derived.totalWarnings })}
    </StatusLine>
  ) : (
    <StatusLine tone="success">{t("stepStatus.reviewClean")}</StatusLine>
  );

  const warnings = derived?.totalWarnings ?? 0;
  const pdf = mushaf.first_quran_pdf_page + page - 1;
  const entryLine = currentDerived ? (
    <>
      {t("review.entersShort")}{" "}
      <span dir="ltr" className="font-mono">
        {currentDerived.entry.sura}:{currentDerived.entry.aya}
      </span>{" "}
      · {t("review.exitsShort")}{" "}
      <span dir="ltr" className="font-mono">
        {currentDerived.exit.sura}:{Math.max(1, currentDerived.exit.aya - 1)}
      </span>
      {currentEdit?.reviewed && (
        <span className="ms-1 font-semibold text-done-text">{t("review.reviewedTag")}</span>
      )}
      {currentDerived.warnings > 0 && (
        <span className="ms-1 font-semibold text-warn-text">
          {t("review.warnTag", { count: currentDerived.warnings })}
        </span>
      )}
    </>
  ) : undefined;

  return (
    <StepBody>
      <div data-tour="review-canvas" className="relative flex flex-1 overflow-hidden">
        <ReviewEditCanvas
          imageUrl={getPageImageUrl(page)}
          lines={currentDerived?.lines ?? []}
          selectedUid={selectedUid}
          onSelectLine={selectLine}
          selectedCut={selectedCut}
          onSelectCut={selectCut}
          onRemoveCut={removeCut}
          removeSepTitle={t("review.removeSeparator")}
          onUpdateLineBbox={updateLineBbox}
          onAddCut={addCut}
          onMoveCut={moveCut}
          page={page}
          pageCount={logicalCount}
          onPageChange={goto}
          processed={railProcessed}
          reviewed={railReviewed}
          onNatural={setNatural}
          label={t("canvas.pdfShort", { page: pdf })}
          pageExtra={
            <button
              type="button"
              onClick={nextWarningPage}
              disabled={warnings === 0}
              title={t("review.warningTitle")}
              aria-label={t("review.warningTitle")}
              className={`h-[30px] cursor-pointer rounded-[6px] px-[9px] text-[12.5px] font-medium transition-colors hover:bg-sunk disabled:cursor-default disabled:hover:bg-transparent ${
                warnings > 0 ? "text-warn-text" : "text-ink-3"
              }`}
            >
              ⚠ {warnings}
            </button>
          }
          zoomExtra={
            <>
              <ToolButton
                onClick={undo}
                disabled={!canUndo}
                title={t("review.undoTitle")}
                aria-label={t("review.undoTitle")}
              >
                <Undo2 size={16} aria-hidden="true" />
              </ToolButton>
              <ToolButton
                onClick={redo}
                disabled={!canRedo}
                title={t("review.redoTitle")}
                aria-label={t("review.redoTitle")}
              >
                <Redo2 size={16} aria-hidden="true" />
              </ToolButton>
            </>
          }
        />
        <CanvasHelp
          guideItems={guideItems}
          coachText={t("coach.review")}
          onReplayTour={tour.start}
        />
      </div>

      <Aside
        title={t("review.pageTitle", { page })}
        meta={t("canvas.pdfShort", { page: pdf })}
        intro={entryLine}
        status={status}
        footer={
          <div data-tour="review-save" className="flex flex-col gap-3">
            <button
              type="button"
              onClick={saveChanges}
              disabled={unsavedCount === 0 || saving}
              className="inline-flex h-11 cursor-pointer items-center justify-center rounded-control bg-lapis text-[14px] font-semibold text-on-lapis transition-colors hover:bg-lapis/90 disabled:cursor-default disabled:opacity-50"
            >
              {saving ? <BusyLabel>{t("common.saving")}</BusyLabel> : t("review.saveChanges")}
            </button>
            <button
              type="button"
              onClick={markReviewedAndNext}
              disabled={!store}
              className="inline-flex h-11 cursor-pointer items-center justify-center rounded-control border border-ink bg-transparent text-[14px] font-semibold text-ink transition-colors hover:bg-sunk disabled:cursor-default disabled:opacity-50"
            >
              {t("review.markReviewedNext")}
            </button>
            <Link
              to="/mushafs/$mushafId/finalize"
              params={{ mushafId }}
              search={{ page }}
              className="text-center text-[13px] font-semibold text-lapis-text no-underline hover:underline"
            >
              {t("review.finalize")}
            </Link>
          </div>
        }
      >
        {!store ? (
          <LoadingState className="py-6 text-[13px] text-ink-3">
            {t("review.loadingData")}
          </LoadingState>
        ) : (
          <>
            <div data-tour="review-lines" className="flex flex-col gap-4">
              <LineNavigator
                lines={(currentDerived?.lines ?? []).map((l) => ({
                  key: l.uid,
                  line_number: l.line_number,
                  type: l.type,
                  summary: summarizeLine(l),
                }))}
                selectedKey={selectedUid}
                onSelect={selectLine}
                emptyText={t("review.noLines")}
                actions={
                  <>
                    <button
                      type="button"
                      onClick={() => addLineAfter(selectedUid, "text")}
                      title={t("review.addLine")}
                      aria-label={t("review.addLine")}
                      className={LINE_ACTION}
                    >
                      <Plus size={14} aria-hidden="true" />
                    </button>
                    {selectedEdit && (
                      <button
                        type="button"
                        onClick={() => deleteLine(selectedEdit.uid)}
                        className={`${LINE_ACTION} px-2.5`}
                      >
                        {t("review.deleteLine")}
                      </button>
                    )}
                  </>
                }
              />

              {selectedEdit && selectedDerived ? (
                <SelectedLineEditor
                  edit={selectedEdit}
                  derived={selectedDerived}
                  suras={suras ?? []}
                  selectedCutIndex={
                    selectedCut?.uid === selectedEdit.uid ? selectedCut.index : null
                  }
                  onSetType={(t) => setLineType(selectedEdit.uid, t)}
                  onSetSura={(n) => setSura(selectedEdit.uid, n)}
                  onUpdateBbox={(b) => updateLineBbox(selectedEdit.uid, b)}
                  onSelectCut={(i) => selectCut(selectedEdit.uid, i)}
                  onRemoveCut={(i) => removeCut(selectedEdit.uid, i)}
                  onAddCut={() =>
                    addCut(selectedEdit.uid, selectedEdit.bbox.x + selectedEdit.bbox.w / 2)
                  }
                />
              ) : (
                <p className="m-0 py-2 text-center text-[12.5px] text-ink-3">
                  {currentEdit && currentEdit.lines.length === 0
                    ? t("review.blankPage")
                    : t("review.selectLine")}
                </p>
              )}
            </div>

            <button
              type="button"
              onClick={() => setPreviewOpen(true)}
              disabled={previewAyat.length === 0}
              title={t("review.previewHint")}
              className="inline-flex h-[42px] cursor-pointer items-center justify-center gap-2 rounded-lg bg-deep text-[14px] font-semibold text-on-deep transition-colors hover:bg-deep/90 disabled:cursor-default disabled:opacity-50"
            >
              <Play size={14} aria-hidden="true" />
              {t("review.previewButton", { count: previewAyat.length })}
            </button>
          </>
        )}
      </Aside>

      <AyaPreviewDialog
        open={previewOpen}
        onOpenChange={setPreviewOpen}
        imageUrl={getPageImageUrl(page)}
        natural={natural}
        ayat={previewAyat}
        title={t("review.previewTitle", { page })}
        suraName={suraName}
      />

      {leaveDialog}
      <TourOverlay tour={tour} />
    </StepBody>
  );
}

/** A small button in the line card (add, delete). */
const LINE_ACTION =
  "inline-flex h-8 min-w-8 cursor-pointer items-center justify-center rounded-control border border-rule bg-sheet text-[12.5px] font-medium text-ink transition-colors hover:bg-sunk";

/** A section label in the inspector: small, uppercase, ink-3. */
function Label({ children }: { children: React.ReactNode }) {
  return (
    <span className="text-[11.5px] font-semibold uppercase tracking-[0.08em] text-ink-3">
      {children}
    </span>
  );
}

// ── sidebar sub-components ────────────────────────────────────────────────────

/** Short summary of a line for the navigator: the ayat it covers for a text
 * line (no "segments" jargon), the sura for a header/besmella. */
function useLineSummary() {
  const { t } = useTranslation();
  return (l: DerivedLine) => {
    if (l.type !== "text") return t("review.suraSummary", { sura: l.sura });
    if (!l.segments.length) return t("common.dash");
    const from = l.segments[0].aya;
    const to = l.segments[l.segments.length - 1].aya;
    return from === to ? t("review.lineAya", { n: from }) : t("review.lineAyaRange", { from, to });
  };
}

function SelectedLineEditor({
  edit,
  derived,
  suras,
  selectedCutIndex,
  onSetType,
  onSetSura,
  onUpdateBbox,
  onSelectCut,
  onRemoveCut,
  onAddCut,
}: {
  edit: EditLine;
  derived: DerivedLine;
  suras: Sura[];
  /** Index of the separator selected on this line, or null. */
  selectedCutIndex: number | null;
  onSetType: (t: EditLineType) => void;
  onSetSura: (n: number) => void;
  onUpdateBbox: (b: Rect) => void;
  onSelectCut: (i: number) => void;
  onRemoveCut: (i: number) => void;
  onAddCut: () => void;
}) {
  const { t } = useTranslation();
  // The aya a cut ends: the segment that starts at it (segments run right to
  // left, each from the cut on its left). A cut too close to its neighbour cuts
  // no segment, and ends nothing.
  const endsAya = (i: number) =>
    derived.segments.find((seg) => seg.has_separator && seg.bbox.x === derived.cuts[i])?.aya;

  return (
    <>
      <div className="flex flex-col gap-2">
        <Label>{t("review.typeLabel")}</Label>
        <div
          role="group"
          aria-label={t("review.typeLabel")}
          className="flex rounded-lg bg-sunk p-[3px]"
        >
          {LINE_TYPE_VALUES.map((value) => {
            const on = edit.type === value;
            return (
              <button
                key={value}
                type="button"
                aria-pressed={on}
                onClick={() => !on && onSetType(value)}
                className={`h-8 flex-1 cursor-pointer rounded-control text-[13px] transition-colors ${
                  on
                    ? "bg-card font-semibold text-ink shadow-[0_1px_2px_rgba(0,0,0,0.08)]"
                    : "font-medium text-ink-2 hover:text-ink"
                }`}
              >
                {t(`review.type_${value}`)}
              </button>
            );
          })}
        </div>
      </div>

      {edit.type === "sura_header" && (
        <Field label={t("review.suraAnchorLabel")}>
          <select
            value={edit.sura ?? derived.sura}
            onChange={(e) => onSetSura(Number(e.target.value))}
            className="h-9 w-full cursor-pointer rounded-control border border-rule-2 bg-card px-2 text-[13.5px] text-ink outline-none focus:border-lapis"
          >
            {suras.map((s) => (
              <option key={s.number} value={s.number}>
                {s.number}. {s.transliteration}
              </option>
            ))}
          </select>
        </Field>
      )}

      {edit.type === "besmella" && (
        <p className="m-0 rounded-lg border border-rule-soft bg-card px-3 py-2 text-[12.5px] text-ink-2">
          {t("review.besmellaNote", { sura: derived.sura })}
        </p>
      )}

      <div className="flex flex-col gap-2">
        <Label>{t("review.bbox")}</Label>
        <RectInputs rect={edit.bbox} onChange={onUpdateBbox} />
      </div>

      {edit.type === "text" && (
        <div className="flex flex-col overflow-hidden rounded-card border border-rule bg-card">
          <div className="flex items-center justify-between gap-2 border-b border-rule-soft px-3.5 py-2.5">
            <Label>{t("review.separatorsCount", { count: edit.cuts.length })}</Label>
            <button
              type="button"
              onClick={onAddCut}
              className="flex h-7 cursor-pointer items-center gap-1 px-1 text-[13px] font-semibold text-lapis-text hover:underline"
            >
              <Plus size={13} aria-hidden="true" /> {t("review.addSeparator")}
            </button>
          </div>
          {edit.cuts.length === 0 ? (
            <p className="m-0 px-3.5 py-2.5 text-[12.5px] text-ink-3">
              {t("review.separatorsEmpty")}
            </p>
          ) : (
            <ul className="m-0 flex list-none flex-col p-0">
              {edit.cuts.map((cx, i) => {
                const sel = i === selectedCutIndex;
                const aya = endsAya(i);
                return (
                  <li
                    key={i}
                    className={`flex items-center gap-2.5 border-b border-rule-soft px-3.5 last:border-b-0 ${
                      sel ? "bg-gold-wash" : ""
                    }`}
                  >
                    <button
                      type="button"
                      onClick={() => onSelectCut(i)}
                      aria-pressed={sel}
                      className="flex min-w-0 flex-1 cursor-pointer items-center gap-2.5 py-2.5 text-start"
                    >
                      <span
                        className="h-[18px] w-1 flex-none rounded-[2px]"
                        style={{ background: "var(--ov-aya-cut)" }}
                        aria-hidden="true"
                      />
                      <span
                        className={`font-mono text-[13px] ${sel ? "font-semibold" : ""}`}
                        dir="ltr"
                      >
                        {t("review.separatorX", { x: Math.round(cx) })}
                      </span>
                      {aya != null && (
                        <span
                          className={`text-[12.5px] ${sel ? "font-semibold text-gold-text" : "text-ink-3"}`}
                        >
                          {t("review.separatorEnds", { n: aya })}
                        </span>
                      )}
                    </button>
                    <button
                      type="button"
                      title={t("review.removeSeparator")}
                      aria-label={t("review.removeSeparator")}
                      onClick={() => onRemoveCut(i)}
                      className={`flex h-7 w-7 flex-none cursor-pointer items-center justify-center rounded-control transition-colors hover:bg-stop-wash hover:text-stop-text ${
                        sel ? "text-stop-text" : "text-ink-3"
                      }`}
                    >
                      <Trash2 size={14} aria-hidden="true" />
                    </button>
                  </li>
                );
              })}
            </ul>
          )}
        </div>
      )}
    </>
  );
}
