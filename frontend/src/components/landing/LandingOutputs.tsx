import { useTranslation } from "react-i18next";

import { TextWithAppName } from "@/components/app/TextWithAppName";
import linesSelectedLineImage from "@/assets/landing/lines-selected-line.png";
import reviewAyaCutsImage from "@/assets/landing/review-aya-cuts.png";
import wordLitWithMarksImage from "@/assets/landing/word-lit-with-marks.png";

import {
  GRID_OF_280,
  LANDING_CARD,
  SECTION_BOX,
  SECTION_HEADING,
  SECTION_INTRO,
} from "./landingStyles";

/** "What SATR makes": lines, ayat, words and harakat, each shown as the step that
 * makes it and with its download's name. */
export function LandingOutputs() {
  const { t } = useTranslation();

  return (
    <section
      id="what"
      aria-labelledby="landing-what"
      className={`${SECTION_BOX} scroll-mt-4 py-14`}
    >
      <h2 id="landing-what" className={`mb-2 ${SECTION_HEADING}`}>
        <TextWithAppName text={t("landing.what.title")} />
      </h2>
      <p className={`mb-7 max-w-[640px] ${SECTION_INTRO}`}>{t("landing.what.intro")}</p>
      <div className={GRID_OF_280}>
        <OutputCard
          imageSrc={linesSelectedLineImage}
          imageAlt={t("landing.what.lines.imageAlt")}
          title={t("landing.what.lines.title")}
          body={t("landing.what.lines.body")}
          format="lines.zip"
        />
        <OutputCard
          imageSrc={reviewAyaCutsImage}
          imageAlt={t("landing.what.ayat.imageAlt")}
          title={t("landing.what.ayat.title")}
          body={t("landing.what.ayat.body")}
          format="aya-bbox/v1"
        />
        <OutputCard
          imageSrc={wordLitWithMarksImage}
          imageAlt={t("landing.what.words.imageAlt")}
          title={t("landing.what.words.title")}
          body={t("landing.what.words.body")}
          format="mushaf-export/v2"
        />
      </div>
    </section>
  );
}

/** One result: a screenshot of the step that makes it, what it is, and the
 * download that carries it. The screenshots are close to 16:7, so one frame lines
 * the three cards up; a shot a little taller loses only its top and bottom margin. */
function OutputCard({
  imageSrc,
  imageAlt,
  title,
  body,
  format,
}: {
  imageSrc: string;
  imageAlt: string;
  title: string;
  body: string;
  /** The name of the download that carries it. */
  format: string;
}) {
  return (
    <article className={`${LANDING_CARD} flex flex-col gap-3.5`}>
      <img
        src={imageSrc}
        alt={imageAlt}
        loading="lazy"
        decoding="async"
        className="block aspect-[16/7] w-full rounded-md border border-rule object-cover"
      />
      <h3 className="m-0 text-[19px] font-semibold">{title}</h3>
      <p className="m-0 text-[14.5px] leading-[1.6] text-ink-2">{body}</p>
      <span
        dir="ltr"
        className="self-start rounded-xs bg-sunk px-2 py-0.5 font-mono text-[12px] text-ink"
      >
        {format}
      </span>
    </article>
  );
}
