// React Query hooks + shared query keys for the API.
import { keepPreviousData, useInfiniteQuery, useQuery } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";

import { baseLanguage } from "@/i18n/config";

import { getSession } from "./auth";
import {
  listExports,
  listGalleryExports,
  type GalleryExports,
  type MushafExports,
} from "./exports";
import { GALLERY_PAGE_SIZE, getGalleryItem, listGallery, type GalleryQuery } from "./gallery";
import { getGalleryPage, getSamplePage, listGalleryPages } from "./galleryPages";
import { ApiError } from "./http";
import { getMushaf, getStats, listActivity, listMushafs, listTemplates } from "./mushafs";
import { getPageImages, type PageImages } from "./pageImages";
import { getPage, listPages } from "./pages";
import { getProcessJob, listRuns } from "./processing";
import { listQiraat } from "./qiraat";
import { DEFAULT_QIRAA, listSuras } from "./suras";
import { isJobActive, type ProcessJob } from "./types";

export const queryKeys = {
  session: ["session"] as const,
  mushafs: ["mushafs"] as const,
  gallery: (query: GalleryQuery) => ["gallery", query] as const,
  galleryItem: (id: string) => ["gallery", id] as const,
  galleryNewest: (limit: number) => ["gallery", "newest", limit] as const,
  galleryPages: (id: string) => ["gallery", id, "pages"] as const,
  galleryPage: (id: string, pageNumber: number) => ["gallery", id, "page", pageNumber] as const,
  galleryExports: (id: string) => ["gallery", id, "exports"] as const,
  samplePage: ["gallery", "sample-page"] as const,
  mushaf: (id: string) => ["mushaf", id] as const,
  pageImages: (id: string) => ["mushaf", id, "page-images"] as const,
  templates: (id: string) => ["mushaf", id, "templates"] as const,
  processedPages: (id: string) => ["mushaf", id, "processed-pages"] as const,
  runs: (id: string) => ["mushaf", id, "runs"] as const,
  processJob: (id: string) => ["mushaf", id, "process-job"] as const,
  exports: (id: string) => ["mushaf", id, "exports"] as const,
  stats: (id: string) => ["mushaf", id, "stats"] as const,
  activity: (id: string) => ["mushaf", id, "activity"] as const,
  qiraat: (lang: string) => ["qiraat", lang] as const,
  suras: (qiraa: string, lang: string) => ["suras", qiraa, lang] as const,
  page: (mushafId: string, pageNumber: number) => ["mushaf", mushafId, "page", pageNumber] as const,
};

export function useMushafs() {
  return useQuery({ queryKey: queryKeys.mushafs, queryFn: ({ signal }) => listMushafs(signal) });
}

export function useMushaf(id: string) {
  return useQuery({
    queryKey: queryKeys.mushaf(id),
    queryFn: ({ signal }) => getMushaf(id, signal),
  });
}

/** How often the app asks which pages are drawn, while they are being drawn. */
const PAGE_IMAGES_POLL_MS = 3000;

/** Which pages of the mushaf have their image, polled while the others are being drawn. */
export function usePageImages(id: string) {
  return useQuery<PageImages>({
    queryKey: queryKeys.pageImages(id),
    queryFn: ({ signal }) => getPageImages(id, signal),
    refetchInterval: (query) => (query.state.data?.is_drawing ? PAGE_IMAGES_POLL_MS : false),
  });
}

export function useTemplates(id: string) {
  return useQuery({
    queryKey: queryKeys.templates(id),
    queryFn: ({ signal }) => listTemplates(id, signal),
  });
}

/** Processed/reviewed/lines-finalized logical page numbers, as sets, for the
 * page-rail indicator. */
export function useProcessedPages(id: string) {
  return useQuery({
    queryKey: queryKeys.processedPages(id),
    queryFn: ({ signal }) => listPages(id, signal),
    select: (rows) => ({
      processed: new Set(rows.map((r) => r.page_number)),
      reviewed: new Set(rows.filter((r) => r.reviewed).map((r) => r.page_number)),
      finalized: new Set(rows.filter((r) => r.lines_finalized).map((r) => r.page_number)),
    }),
  });
}

/** Full per-page summaries (details page); shares the cache entry of useProcessedPages. */
export function usePageSummaries(id: string) {
  return useQuery({
    queryKey: queryKeys.processedPages(id),
    queryFn: ({ signal }) => listPages(id, signal),
  });
}

export function useRuns(id: string) {
  return useQuery({ queryKey: queryKeys.runs(id), queryFn: ({ signal }) => listRuns(id, signal) });
}

/** The mushaf's processing run, polled while it is working.
 *
 * Fetching on mount is what makes a run survive a page reload or a second tab:
 * the server, not this component, holds the state. Polling stops the moment the
 * job settles, so an idle Process page makes exactly one request. */
export function useProcessJob(id: string, intervalMs = 1000) {
  // The type argument is required, not decoration: `refetchInterval` reads
  // `query.state.data`, which makes inferring the data type from `queryFn`
  // circular — without it TanStack resolves `data` to `never`.
  return useQuery<ProcessJob | null>({
    queryKey: queryKeys.processJob(id),
    queryFn: ({ signal }) => getProcessJob(id, signal),
    refetchInterval: (query) => (isJobActive(query.state.data) ? intervalMs : false),
    // A poll is the point — never serve it from cache.
    staleTime: 0,
    refetchOnWindowFocus: true,
  });
}

/** How often a page asks again while an export runs. A page of it takes about a second. */
const EXPORTS_POLL_MS = 2000;

/** The mushaf's export copies and the exports being made, polled while one runs. */
export function useExports(id: string) {
  return useQuery<MushafExports>({
    queryKey: queryKeys.exports(id),
    queryFn: ({ signal }) => listExports(id, signal),
    refetchInterval: (query) => (query.state.data?.running.length ? EXPORTS_POLL_MS : false),
    staleTime: 0,
  });
}

/** The same for a published mushaf's gallery page. Works signed out. */
export function useGalleryExports(id: string) {
  return useQuery<GalleryExports>({
    queryKey: queryKeys.galleryExports(id),
    queryFn: ({ signal }) => listGalleryExports(id, signal),
    refetchInterval: (query) => (query.state.data?.running.length ? EXPORTS_POLL_MS : false),
    staleTime: 0,
  });
}

export function useStats(id: string) {
  return useQuery({ queryKey: queryKeys.stats(id), queryFn: ({ signal }) => getStats(id, signal) });
}

export function useActivity(id: string) {
  return useQuery({
    queryKey: queryKeys.activity(id),
    queryFn: ({ signal }) => listActivity(id, 50, signal),
  });
}

/** All qiraat (recitation schools) for the mushaf picker; names localized per language. */
export function useQiraat() {
  const { i18n } = useTranslation();
  const lang = baseLanguage(i18n.language);
  return useQuery({
    queryKey: queryKeys.qiraat(lang),
    queryFn: ({ signal }) => listQiraat(lang, signal),
    staleTime: Infinity,
  });
}

export function useSuras(qiraa: string | null | undefined) {
  const { i18n } = useTranslation();
  const lang = baseLanguage(i18n.language);
  const resolved = qiraa || DEFAULT_QIRAA;
  return useQuery({
    queryKey: queryKeys.suras(resolved, lang),
    queryFn: ({ signal }) => listSuras(resolved, lang, signal),
    staleTime: Infinity,
  });
}

export function usePage(mushafId: string, pageNumber: number, enabled = true) {
  return useQuery({
    queryKey: queryKeys.page(mushafId, pageNumber),
    queryFn: ({ signal }) => getPage(mushafId, pageNumber, signal),
    enabled,
  });
}

/** Published mushafs. Works signed out — the gallery is public. */
/** The gallery under ``query``, a page at a time: "Show more" appends the next. */
export function useGallery(query: GalleryQuery) {
  return useInfiniteQuery({
    queryKey: queryKeys.gallery(query),
    queryFn: ({ pageParam, signal }) =>
      listGallery({ ...query, offset: pageParam, limit: GALLERY_PAGE_SIZE }, signal),
    initialPageParam: 0,
    getNextPageParam: (last, pages) => {
      const loaded = pages.reduce((sum, page) => sum + page.items.length, 0);
      return loaded < last.total ? loaded : undefined;
    },
    // A new filter keeps the old cards up until the new ones land, so the grid
    // does not flash to skeletons on every keystroke.
    placeholderData: keepPreviousData,
  });
}

/** The newest few published mushafs, for the landing page's strip. Under the
 * "gallery" key like the rest, so publishing or unpublishing refreshes it too. */
export function useNewestPublished(limit: number) {
  return useQuery({
    queryKey: queryKeys.galleryNewest(limit),
    queryFn: ({ signal }) => listGallery({ sort: "published", limit, offset: 0 }, signal),
    staleTime: 5 * 60 * 1000,
  });
}

export function useGalleryItem(id: string, enabled = true) {
  return useQuery({
    queryKey: queryKeys.galleryItem(id),
    queryFn: ({ signal }) => getGalleryItem(id, signal),
    enabled,
  });
}

/** A published mushaf's work changes rarely, and the server lets caches keep it
 * five minutes: the viewer need not ask again sooner. */
const GALLERY_PAGES_STALE_MS = 5 * 60 * 1000;

/** A 404 is an answer (no such page yet, or not yours to see), not a hiccup. */
function retryUnlessNotFound(failures: number, error: Error): boolean {
  return !(error instanceof ApiError && error.status === 404) && failures < 2;
}

/** Every processed page's summary of a published mushaf, for the viewer. */
export function useGalleryPages(id: string) {
  return useQuery({
    queryKey: queryKeys.galleryPages(id),
    queryFn: ({ signal }) => listGalleryPages(id, signal),
    staleTime: GALLERY_PAGES_STALE_MS,
    retry: retryUnlessNotFound,
  });
}

/** One page of a published mushaf as the viewer draws it. */
export function useGalleryPage(id: string, pageNumber: number, enabled = true) {
  return useQuery({
    queryKey: queryKeys.galleryPage(id, pageNumber),
    queryFn: ({ signal }) => getGalleryPage(id, pageNumber, signal),
    staleTime: GALLERY_PAGES_STALE_MS,
    retry: retryUnlessNotFound,
    enabled,
  });
}

/** The landing page's sample, once `enabled`. One pick a visit: never refetched, so
 * the page does not change under the reader. Null when no page is finished. */
export function useSamplePage(enabled: boolean) {
  return useQuery({
    queryKey: queryKeys.samplePage,
    queryFn: ({ signal }) => getSamplePage(signal),
    staleTime: Infinity,
    retry: retryUnlessNotFound,
    enabled,
  });
}

/** The query `useGalleryPage` makes, for prefetching the pages either side. */
export function galleryPageQuery(id: string, pageNumber: number) {
  return {
    queryKey: queryKeys.galleryPage(id, pageNumber),
    queryFn: ({ signal }: { signal: AbortSignal }) => getGalleryPage(id, pageNumber, signal),
    staleTime: GALLERY_PAGES_STALE_MS,
  };
}

/** The signed-in user, or `null` when signed out.
 *
 * `data === undefined` still resolving, `data === null` anonymous. Not retried:
 * "signed out" is a definitive answer, not a transient failure. */
export function useSession() {
  return useQuery({
    queryKey: queryKeys.session,
    queryFn: ({ signal }) => getSession(signal),
    retry: false,
    staleTime: 5 * 60 * 1000,
  });
}
