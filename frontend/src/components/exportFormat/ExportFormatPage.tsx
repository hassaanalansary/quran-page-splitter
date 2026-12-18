import { Link } from "@tanstack/react-router";
import { useTranslation } from "react-i18next";

import { OrnamentStrip } from "@/components/app/Ornament";
import { TextWithAppName } from "@/components/app/TextWithAppName";
import { SECTION_BOX } from "@/components/landing/landingStyles";
import { PublicFooter } from "@/components/landing/PublicFooter";
import { PUBLIC_NAV_LINK, PublicTopBar } from "@/components/landing/PublicTopBar";

import { FormatContents } from "./FormatContents";
import { FormatCoordinates, FormatLineImages } from "./FormatCoordinates";
import { FormatDownloads, FormatWhere } from "./FormatDownloads";
import { FormatFullExport } from "./FormatFullExport";
import { FormatHeights } from "./FormatHeights";
import { FormatManifest } from "./FormatManifest";
import { FormatMaps } from "./FormatMaps";
import { FormatPageFile } from "./FormatPageFile";
import { FormatSpaces } from "./FormatSpaces";

/**
 * The export format, at /export-format: what each download holds and how to read it,
 * for whoever builds a Mushaf app on it. The same text lives in docs/EXPORT_FORMAT.md;
 * change both together. It scrolls the document like the tutorial, so the contents
 * are in-page anchors.
 */
export function ExportFormatPage() {
  const { t } = useTranslation();

  return (
    <div className="min-h-screen bg-paper text-ink">
      <PublicTopBar navLabel={t("tutorial.nav.label")}>
        <Link to="/about" className={PUBLIC_NAV_LINK}>
          <TextWithAppName text={t("tutorial.nav.about")} />
        </Link>
        <Link to="/tutorial" className={PUBLIC_NAV_LINK}>
          {t("landing.nav.tutorial")}
        </Link>
        <Link to="/gallery" className={PUBLIC_NAV_LINK}>
          {t("landing.nav.gallery")}
        </Link>
      </PublicTopBar>

      <section aria-labelledby="export-format-title" className="bg-deep text-on-deep">
        <OrnamentStrip />
        <div className={`${SECTION_BOX} flex flex-col gap-3.5 pb-12 pt-11`}>
          <p className="m-0 text-[13px] font-semibold uppercase tracking-[0.12em] text-gold-on-deep rtl:tracking-normal">
            {t("exportFormat.hero.eyebrow")}
          </p>
          <h1
            id="export-format-title"
            className="m-0 max-w-[820px] font-display text-[32px] font-semibold leading-[1.12] sm:text-[44px]"
          >
            {t("exportFormat.hero.title")}
          </h1>
          <p className="m-0 max-w-[700px] text-[17px] leading-[1.6] text-on-deep-2">
            {t("exportFormat.hero.intro")}
          </p>
        </div>
      </section>

      <main
        className={`${SECTION_BOX} flex flex-col gap-8 pb-16 pt-9 lg:flex-row lg:items-start lg:gap-12`}
      >
        <FormatContents />
        <div className="flex min-w-0 flex-1 flex-col gap-7">
          <FormatDownloads />
          <FormatWhere />
          <FormatHeights />
          <FormatCoordinates />
          <FormatLineImages />
          <FormatFullExport />
          <FormatSpaces />
          <FormatPageFile />
          <FormatMaps />
          <FormatManifest />
        </div>
      </main>

      <PublicFooter />
    </div>
  );
}
