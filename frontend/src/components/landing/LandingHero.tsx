import { Link } from "@tanstack/react-router";
import { useTranslation } from "react-i18next";

import { TextWithAppName } from "@/components/app/TextWithAppName";
import { OrnamentStrip } from "@/components/app/Ornament";

import { LandingHeroFigure } from "./LandingHeroFigure";
import { SECTION_BOX } from "./landingStyles";

/** The deep band at the top: the name and what it stands for, the headline, what
 * SATR does, the two ways on (the gallery, the tutorial) and a real processed page. */
export function LandingHero() {
  const { t, i18n } = useTranslation();

  return (
    <section aria-labelledby="landing-title" className="bg-deep text-on-deep">
      <OrnamentStrip />
      <div className={`${SECTION_BOX} flex flex-wrap items-center gap-12 pb-[72px] pt-16`}>
        <div className="flex min-w-0 flex-[1_1_520px] flex-col gap-5">
          <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1 text-gold-on-deep">
            <span lang="ar" className="font-quran text-[30px]">
              {i18n.getFixedT("ar")("common.appName")}
            </span>
            <span className="text-[13px] font-semibold uppercase tracking-[0.12em] rtl:tracking-normal">
              {t("landing.hero.tagline")}
            </span>
          </div>
          <h1
            id="landing-title"
            className="m-0 font-display text-[34px] font-semibold leading-[1.12] sm:text-[44px] lg:text-[52px] lg:leading-[1.08]"
          >
            {t("landing.hero.title")}
          </h1>
          <p className="m-0 max-w-[560px] text-[17px] leading-[1.6] text-on-deep-2 sm:text-[18px]">
            <TextWithAppName text={t("landing.hero.body")} onDeep />
          </p>
          <div className="mt-1.5 flex flex-wrap gap-3">
            <Link
              to="/gallery"
              className="inline-flex h-12 items-center rounded-control bg-gold px-5 text-[15px] font-bold text-on-gold no-underline transition-colors hover:bg-gold/90"
            >
              {t("landing.hero.browse")}
            </Link>
            <Link
              to="/tutorial"
              className="inline-flex h-12 items-center rounded-control border border-on-deep/40 px-[18px] text-[15px] font-semibold text-on-deep no-underline transition-colors hover:bg-on-deep/10"
            >
              {t("landing.hero.tutorial")}
            </Link>
          </div>
        </div>
        <LandingHeroFigure />
      </div>
    </section>
  );
}
