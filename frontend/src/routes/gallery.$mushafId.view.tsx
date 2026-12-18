import { createFileRoute, Link } from "@tanstack/react-router";
import { useEffect } from "react";
import { useTranslation } from "react-i18next";

import { ErrorState, STATE_SECONDARY } from "@/components/app/States";
import { MushafViewer } from "@/components/viewer/MushafViewer";
import { ApiError, useGalleryItem } from "@/lib/api";

/** A published mushaf's pages, read only: `/gallery/<id>/view?page=N`.
 *
 * Public, like the rest of the gallery. Its owner can open it for an unpublished
 * mushaf too (the server's check, not this page's), to see what visitors will see.
 * Like the detail page, it links to no editing screen.
 */
export const Route = createFileRoute("/gallery/$mushafId/view")({
  validateSearch: (search: Record<string, unknown>) => ({
    page: Math.max(1, Math.round(Number(search.page)) || 1),
  }),
  component: GalleryViewerPage,
});

function GalleryViewerPage() {
  const { mushafId } = Route.useParams();
  const { page } = Route.useSearch();
  const navigate = Route.useNavigate();
  const { t } = useTranslation();
  const { data: item, isPending, isError, error } = useGalleryItem(mushafId);
  const pageCount = item?.logical_page_count ?? 0;

  // A page past the end, from an old link or a hand-typed URL: the last page instead.
  useEffect(() => {
    if (pageCount > 0 && page > pageCount) {
      void navigate({ search: { page: pageCount }, replace: true });
    }
  }, [page, pageCount, navigate]);

  if (isPending) {
    return (
      <div className="flex h-full flex-col">
        <div className="h-[58px] animate-pulse border-b border-rule bg-sheet" />
        <div className="h-[58px] animate-pulse border-b border-rule bg-card" />
        <div className="canvas-well flex-1" />
      </div>
    );
  }

  if (isError) {
    const gone = error instanceof ApiError && error.status === 404;
    return (
      <div className="mx-auto max-w-[1240px] px-7 py-7">
        <ErrorState
          tone={gone ? "gone" : undefined}
          title={gone ? t("gallery.detail.gone") : t("gallery.loadFailed")}
          body={gone ? t("gallery.detail.goneHint") : error.message}
          className="max-w-[460px]"
        >
          <Link to="/gallery" className={STATE_SECONDARY}>
            {t("gallery.backToGallery")}
          </Link>
        </ErrorState>
      </div>
    );
  }

  return (
    <MushafViewer
      item={item}
      page={Math.min(page, Math.max(1, pageCount))}
      onPageChange={(next) => void navigate({ search: { page: next } })}
    />
  );
}
