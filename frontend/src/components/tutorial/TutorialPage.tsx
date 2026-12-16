import { Link } from "@tanstack/react-router";
import { useTranslation } from "react-i18next";

import { TextWithAppName } from "@/components/app/TextWithAppName";
import { OrnamentStrip } from "@/components/app/Ornament";
import { SECTION_BOX } from "@/components/landing/landingStyles";
import {
  PUBLIC_NAV_CURRENT,
  PUBLIC_NAV_LINK,
  PublicTopBar,
} from "@/components/landing/PublicTopBar";
import { PublicFooter } from "@/components/landing/PublicFooter";

import { TutorialContents } from "./TutorialContents";
import { TutorialPublish } from "./TutorialPublish";
import { TutorialStart } from "./TutorialStart";
import { TutorialSteps } from "./TutorialSteps";
import { TutorialViewer } from "./TutorialViewer";

/**
 * The tutorial, at /tutorial: before you start, the six steps by phase, export and
 * publish, and reading a published mushaf (#viewer, which the viewer links to). It
 * scrolls the document like the landing page, so the contents are in-page anchors.
 */
export function TutorialPage() {
  const { t } = useTranslation();

  return (
    <div className="min-h-screen bg-paper text-ink">
      <PublicTopBar navLabel={t("tutorial.nav.label")}>
        <Link to="/about" className={PUBLIC_NAV_LINK}>
          <TextWithAppName text={t("tutorial.nav.about")} />
        </Link>
        <Link to="/tutorial" aria-current="page" className={PUBLIC_NAV_CURRENT}>
          {t("landing.nav.tutorial")}
        </Link>
        <Link to="/gallery" className={PUBLIC_NAV_LINK}>
          {t("landing.nav.gallery")}
        </Link>
      </PublicTopBar>

      <section aria-labelledby="tutorial-title" className="bg-deep text-on-deep">
        <OrnamentStrip />
        <div className={`${SECTION_BOX} flex flex-col gap-3.5 pb-12 pt-11`}>
          <p className="m-0 text-[13px] font-semibold uppercase tracking-[0.12em] text-gold-on-deep rtl:tracking-normal">
            {t("tutorial.hero.eyebrow")}
          </p>
          <h1
            id="tutorial-title"
            className="m-0 max-w-[820px] font-display text-[32px] font-semibold leading-[1.12] sm:text-[44px]"
          >
            {t("tutorial.hero.title")}
          </h1>
          <p className="m-0 max-w-[700px] text-[17px] leading-[1.6] text-on-deep-2">
            {t("tutorial.hero.intro")}
          </p>
        </div>
      </section>

      <main
        className={`${SECTION_BOX} flex flex-col gap-8 pb-16 pt-9 lg:flex-row lg:items-start lg:gap-12`}
      >
        <TutorialContents />
        <div className="flex min-w-0 flex-1 flex-col gap-7">
          <TutorialStart />
          <TutorialSteps />
          <TutorialPublish />
          <TutorialViewer />
        </div>
      </main>

      <PublicFooter />
    </div>
  );
}
