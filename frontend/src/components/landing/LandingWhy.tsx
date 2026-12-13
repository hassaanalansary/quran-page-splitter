import { useTranslation } from "react-i18next";

import { EYEBROW, SECTION_BOX, SECTION_HEADING } from "./landingStyles";

const POINTS = ["hand", "tap", "fit"] as const;

/** Why SATR keeps the scan: calligraphy a font can't match, which then has to be
 * made tappable and made to fit any screen. */
export function LandingWhy() {
  const { t } = useTranslation();

  return (
    <section
      aria-labelledby="landing-why"
      className={`${SECTION_BOX} flex flex-wrap gap-x-14 gap-y-8 pb-6 pt-[72px]`}
    >
      <div className="min-w-0 flex-[1_1_340px]">
        <p className={EYEBROW}>{t("landing.why.eyebrow")}</p>
        <h2 id="landing-why" className={`mt-2.5 ${SECTION_HEADING}`}>
          {t("landing.why.title")}
        </h2>
      </div>
      <div className="grid min-w-0 flex-[2_1_560px] grid-cols-[repeat(auto-fit,minmax(min(240px,100%),1fr))] gap-5">
        {POINTS.map((point) => (
          <div key={point} className="flex flex-col gap-2">
            <h3 className="m-0 text-[17px] font-semibold">{t(`landing.why.${point}.title`)}</h3>
            <p className="m-0 text-[15px] leading-[1.6] text-ink-2">
              {t(`landing.why.${point}.body`)}
            </p>
          </div>
        ))}
      </div>
    </section>
  );
}
