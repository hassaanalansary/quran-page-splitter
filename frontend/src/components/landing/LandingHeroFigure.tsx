import { useTranslation } from "react-i18next";

import { TextWithAppName } from "@/components/app/TextWithAppName";
import wordBoxesImage from "@/assets/landing/baqara-1-3-word-boxes.png";

// The screenshot's size in pixels, so the page keeps its place while it loads.
const IMAGE_WIDTH = 810;
const IMAGE_HEIGHT = 379;

/**
 * The hero's picture: a screenshot of a processed mushaf, al-Baqara 1 to 3 with the
 * word boxes SATR found. A scan stays light in both themes, so one image does for both.
 */
export function LandingHeroFigure() {
  const { t } = useTranslation();

  return (
    <figure className="m-0 flex min-w-0 flex-[1_1_440px] flex-col gap-3">
      <img
        src={wordBoxesImage}
        alt={t("landing.hero.imageAlt")}
        width={IMAGE_WIDTH}
        height={IMAGE_HEIGHT}
        decoding="async"
        className="block h-auto w-full border border-page-frame shadow-[0_16px_40px_rgba(0,0,0,0.35)]"
      />
      <figcaption className="text-[13px] text-on-deep-2">
        <TextWithAppName text={t("landing.hero.caption")} onDeep />
      </figcaption>
    </figure>
  );
}
