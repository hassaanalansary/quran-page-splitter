import { Link } from "@tanstack/react-router";
import { ChevronDown, Download, Eye } from "lucide-react";
import { useTranslation } from "react-i18next";

import { VIEWER_SECTION_ID } from "@/components/tutorial/tutorialSections";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import {
  galleryCoordinatesUrl,
  galleryExportUrl,
  galleryLinesZipUrl,
  type GalleryDetail,
} from "@/lib/api";

type Props = {
  item: GalleryDetail;
  pageNumber: number;
  /** The page has exported line images, so its own lines.zip has something in it. */
  pageHasLineImages: boolean;
};

const ITEM = "cursor-pointer gap-2 px-3 py-2 text-[13.5px] no-underline";

/** The viewer's own bar under the top bar: where you are, that nothing here
 * changes anything, the tutorial's section on reading it, and the downloads. */
export function ViewerHeader({ item, pageNumber, pageHasLineImages }: Props) {
  const { t } = useTranslation();
  const hasLines = item.exported_line_count > 0;

  return (
    <div className="flex flex-wrap items-center gap-x-5 gap-y-2.5 border-b border-rule bg-sheet px-6 py-2.5">
      <nav
        aria-label={t("viewer.breadcrumb")}
        className="flex min-w-0 flex-[1_1_260px] items-center gap-2 text-[14px] text-ink-2"
      >
        <Link to="/gallery" className="text-ink-2 no-underline hover:text-ink">
          {t("gallery.navLink")}
        </Link>
        <span aria-hidden="true">›</span>
        <Link
          to="/gallery/$mushafId"
          params={{ mushafId: item.id }}
          dir="auto"
          className="truncate font-semibold text-ink no-underline hover:text-lapis-text"
        >
          {item.name}
        </Link>
        <span className="inline-flex flex-none items-center gap-1.5 rounded-pill bg-sunk px-2.5 py-[3px] text-[12px] font-semibold text-ink-2">
          <Eye className="h-3 w-3" aria-hidden="true" />
          {t("viewer.readOnly")}
        </span>
      </nav>

      <div className="flex flex-wrap items-center gap-2">
        <Link
          to="/tutorial"
          hash={VIEWER_SECTION_ID}
          className="inline-flex h-[38px] items-center px-3 text-[13.5px] font-semibold text-ink-2 no-underline hover:text-ink"
        >
          {t("viewer.howToRead")}
        </Link>
        <DropdownMenu>
          <DropdownMenuTrigger asChild>
            <button
              type="button"
              className="inline-flex h-[38px] cursor-pointer items-center gap-2 rounded-control border border-rule-2 bg-card px-3.5 text-[13.5px] font-semibold text-ink transition-colors hover:bg-sunk"
            >
              <Download className="h-[14px] w-[14px]" aria-hidden="true" />
              {t("viewer.downloads")}
              <ChevronDown className="h-[14px] w-[14px] text-ink-3" aria-hidden="true" />
            </button>
          </DropdownMenuTrigger>
          <DropdownMenuContent align="end" className="min-w-[280px]">
            <DropdownMenuItem asChild className={ITEM}>
              <a href={galleryCoordinatesUrl(item.id)} download>
                {t("viewer.download.coordinates")}
              </a>
            </DropdownMenuItem>
            <DropdownMenuSeparator />
            <DropdownMenuItem asChild className={ITEM}>
              <a href={galleryExportUrl(item.id, { page: pageNumber })} download>
                {t("viewer.download.exportPage", { page: pageNumber })}
              </a>
            </DropdownMenuItem>
            <DropdownMenuItem asChild className={ITEM}>
              <a href={galleryExportUrl(item.id)} download>
                {t("viewer.download.exportAll")}
              </a>
            </DropdownMenuItem>
            <DropdownMenuSeparator />
            {pageHasLineImages ? (
              <DropdownMenuItem asChild className={ITEM}>
                <a href={galleryLinesZipUrl(item.id, pageNumber)} download>
                  {t("viewer.download.linesPage", { page: pageNumber })}
                </a>
              </DropdownMenuItem>
            ) : (
              <DropdownMenuItem disabled className={ITEM}>
                {t("viewer.download.linesPage", { page: pageNumber })}
              </DropdownMenuItem>
            )}
            {hasLines ? (
              <DropdownMenuItem asChild className={ITEM}>
                <a href={galleryLinesZipUrl(item.id)} download>
                  {t("viewer.download.linesAll")}
                </a>
              </DropdownMenuItem>
            ) : (
              <DropdownMenuItem disabled className={ITEM}>
                {t("viewer.download.linesAll")}
              </DropdownMenuItem>
            )}
            <DropdownMenuSeparator />
            <DropdownMenuItem asChild className={ITEM}>
              <Link to="/export-format">{t("viewer.download.format")}</Link>
            </DropdownMenuItem>
          </DropdownMenuContent>
        </DropdownMenu>
      </div>
    </div>
  );
}
