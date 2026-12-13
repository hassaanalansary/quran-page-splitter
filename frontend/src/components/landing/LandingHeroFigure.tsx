import { useTranslation } from "react-i18next";

import { HERO_LINES, SURA_TITLE, type DrawnItem } from "./quranSamples";

/** A word's box, as the viewer draws it over a scan. */
const WORD_BOX = "rounded-[2px] outline outline-[1.5px] outline-offset-1 outline-ov-word";

// The legend sits on the deep band, so its swatches are the overlay colours lifted
// towards white; on the page above they are drawn as they are.
const LEGEND = [
  {
    key: "lines",
    swatch: "h-3 w-3 rounded-[2px] bg-[color-mix(in_oklab,var(--ov-line-selected),white_45%)]",
  },
  { key: "selectedAya", swatch: "h-3 w-3 rounded-[2px] bg-gold" },
  { key: "ayaCuts", swatch: "h-3 w-[3px] bg-[color-mix(in_oklab,var(--ov-aya-cut),white_30%)]" },
  {
    key: "words",
    swatch:
      "h-3 w-3 rounded-[2px] border-[1.5px] border-[color-mix(in_oklab,var(--ov-word),white_40%)]",
  },
  {
    key: "ornaments",
    swatch:
      "h-3 w-3 rounded-full border-[1.5px] border-[color-mix(in_oklab,var(--ov-ornament),white_40%)]",
  },
] as const;

/**
 * The hero's picture: three lines of al-Baqara set in the Quran font as a stand-in
 * for a scan, with the overlays the viewer draws (line boxes and cuts, word boxes,
 * aya-end ornaments with the aya cut after each, and aya 1 lit as if selected). The
 * page stays light in both themes, as scans do; the text scales with the page's width.
 */
export function LandingHeroFigure() {
  const { t } = useTranslation();

  return (
    <figure className="m-0 flex min-w-0 flex-[1_1_440px] flex-col gap-3">
      <div
        aria-hidden="true"
        className="@container border border-page-frame bg-page px-6 pb-[26px] pt-[22px] text-ov-body shadow-[0_16px_40px_rgba(0,0,0,0.35)]"
      >
        <div className="mb-1.5 border border-band-frame bg-band py-1 text-center outline outline-[1.5px] outline-offset-2 outline-ov-ornament">
          <span lang="ar" className="font-quran text-[22px] text-ov-text">
            {SURA_TITLE}
          </span>
        </div>
        <div
          dir="rtl"
          lang="ar"
          className="flex flex-col font-quran leading-[2] [font-size:clamp(13px,4.6cqi,25px)]"
        >
          {HERO_LINES.map((items, index) => (
            <div
              key={index}
              className={`flex items-center justify-between gap-1 bg-ov-line-selected/[0.06] px-1 ${
                index < HERO_LINES.length - 1
                  ? "border-b border-dashed border-ov-line-selected/45"
                  : ""
              }`}
            >
              {items.map((item, position) => (
                <DrawnLineItem key={position} item={item} />
              ))}
            </div>
          ))}
        </div>
      </div>
      <figcaption className="flex flex-col gap-2">
        <span className="sr-only">{t("landing.hero.figureLabel")}</span>
        <ul
          aria-label={t("landing.hero.legendLabel")}
          className="m-0 flex list-none flex-wrap gap-x-4 gap-y-2 p-0 text-[13px] text-on-deep-2"
        >
          {LEGEND.map(({ key, swatch }) => (
            <li key={key} className="inline-flex items-center gap-1.5">
              <span aria-hidden="true" className={`flex-none ${swatch}`} />
              {t(`landing.hero.legend.${key}`)}
            </li>
          ))}
        </ul>
      </figcaption>
    </figure>
  );
}

function DrawnLineItem({ item }: { item: DrawnItem }) {
  if ("ornament" in item) {
    // The ornament closes its aya, so the cut comes after it: to its left.
    return (
      <span className="inline-flex flex-none items-center gap-1">
        <span className="inline-flex h-[1.05em] w-[1.05em] items-center justify-center rounded-full border-2 border-ov-ornament text-[0.6em] leading-none">
          {item.ornament}
        </span>
        <span className="h-[1.35em] w-0.5 bg-ov-aya-cut" />
      </span>
    );
  }
  return (
    <span className={`${WORD_BOX} ${item.lit ? "bg-[var(--ov-aya-lit)] px-1" : ""}`}>
      {item.word}
    </span>
  );
}
