import { Link } from "@tanstack/react-router";
import { Library } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { MushafStatusBadge } from "@/components/app/MushafStatusBadge";
import { CardSkeleton, EmptyState, ErrorState, STATE_PRIMARY } from "@/components/app/States";
import { useNewestPublished, type GalleryItem } from "@/lib/api";

import {
  GRID_OF_260,
  SECTION_BOX,
  SECTION_HEADING,
  SECTION_INTRO,
  TEXT_LINK,
} from "./landingStyles";

/** How many of the newest published mushafs the strip shows. */
const NEWEST_COUNT = 3;

/** "Published mushafs": the newest few from the gallery, each opening in the viewer,
 * and the way to the full gallery. */
export function LandingGallery() {
  const { t } = useTranslation();
  const newest = useNewestPublished(NEWEST_COUNT);

  return (
    <section
      id="gallery"
      aria-labelledby="landing-gallery"
      className={`${SECTION_BOX} scroll-mt-4 py-16`}
    >
      <div className="mb-6 flex flex-wrap items-end justify-between gap-x-6 gap-y-3">
        <div>
          <h2 id="landing-gallery" className={`mb-2 ${SECTION_HEADING}`}>
            {t("landing.gallery.title")}
          </h2>
          <p className={`max-w-[620px] ${SECTION_INTRO}`}>{t("landing.gallery.intro")}</p>
        </div>
        <Link to="/gallery" className={`text-[15px] ${TEXT_LINK}`}>
          {t("landing.gallery.all")}
        </Link>
      </div>

      {newest.isError ? (
        <ErrorState title={t("landing.gallery.loadFailed")} className="max-w-[460px]">
          <button type="button" onClick={() => void newest.refetch()} className={STATE_PRIMARY}>
            {t("errorPage.tryAgain")}
          </button>
        </ErrorState>
      ) : newest.isPending ? (
        <div aria-busy="true" className={GRID_OF_260}>
          {Array.from({ length: NEWEST_COUNT }).map((_, index) => (
            <CardSkeleton key={index} tall />
          ))}
        </div>
      ) : newest.data.items.length === 0 ? (
        <EmptyState
          icon={<Library size={28} strokeWidth={1.6} aria-hidden="true" />}
          title={t("gallery.empty")}
        />
      ) : (
        <ul className={`m-0 list-none p-0 ${GRID_OF_260}`}>
          {newest.data.items.map((item) => (
            <li key={item.id} className="flex">
              <PublishedCard item={item} />
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

/** One published mushaf: its first page, name, qiraa, size and author, how far it
 * got, and the whole card opens the viewer at page 1. */
function PublishedCard({ item }: { item: GalleryItem }) {
  const { t } = useTranslation();
  const [imageFailed, setImageFailed] = useState(false);
  const by = item.is_owner ? t("gallery.byYou") : t("gallery.by", { name: item.owner_name });

  return (
    <Link
      to="/gallery/$mushafId/view"
      params={{ mushafId: item.id }}
      search={{ page: 1 }}
      className="flex w-full flex-col overflow-hidden rounded-card border border-rule bg-card text-ink no-underline transition hover:border-rule-2 hover:shadow-[var(--shadow-lift)]"
    >
      <div className="relative h-[150px] overflow-hidden bg-well">
        {item.thumbnail_url && !imageFailed ? (
          <img
            src={item.thumbnail_url}
            alt=""
            loading="lazy"
            draggable={false}
            onError={() => setImageFailed(true)}
            className="absolute start-1/2 top-[18px] w-[132px] -translate-x-1/2 bg-page shadow-[var(--shadow-card)] rtl:translate-x-1/2"
          />
        ) : (
          <div className="absolute start-1/2 top-[18px] flex h-[176px] w-[132px] -translate-x-1/2 items-start justify-center bg-page pt-12 text-[11px] text-ink-3 shadow-[var(--shadow-card)] rtl:translate-x-1/2">
            {t("home.noPreview")}
          </div>
        )}
      </div>
      <div className="flex flex-col gap-1.5 px-[18px] py-4">
        <span dir="auto" className="text-[16px] font-semibold">
          {item.name}
        </span>
        <span className="text-[13px] text-ink-3">
          {item.qiraa && (
            <>
              <span className="capitalize">{item.qiraa}</span>
              {" · "}
            </>
          )}
          {t("landing.gallery.pages", { total: item.logical_page_count })}
          {" · "}
          {by}
        </span>
        <div className="mt-1 flex flex-wrap gap-2">
          <MushafStatusBadge mushaf={item} size="md" />
          <span className="rounded-pill bg-lapis-wash px-2.5 py-1 text-[11px] font-semibold text-lapis-text">
            {t("landing.gallery.openViewer")}
          </span>
        </div>
      </div>
    </Link>
  );
}
