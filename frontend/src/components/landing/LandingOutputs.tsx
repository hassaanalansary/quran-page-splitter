import type { ReactNode } from "react";
import { useTranslation } from "react-i18next";

import {
  GRID_OF_280,
  LANDING_CARD,
  SECTION_BOX,
  SECTION_HEADING,
  SECTION_INTRO,
} from "./landingStyles";
import { AYA_SAMPLE, LINE_SAMPLES, MARKED_WORDS } from "./quranSamples";

/** A transparent line image over a light checkerboard. Light in both themes: the
 * ink is dark, as it is in a real line PNG. */
const LIGHT_CHECKERBOARD = {
  backgroundColor: "var(--page)",
  backgroundImage:
    "linear-gradient(45deg, var(--band) 25%, transparent 25%, transparent 75%, var(--band) 75%), linear-gradient(45deg, var(--band) 25%, transparent 25%, transparent 75%, var(--band) 75%)",
  backgroundSize: "14px 14px",
  backgroundPosition: "0 0, 7px 7px",
};

const DRAWING = "h-24 rounded-md text-ov-body";
const DRAWN_PAGE = `${DRAWING} border border-page-frame bg-page`;

/** "What SATR makes": lines, ayat, words and harakat, each with its download's name. */
export function LandingOutputs() {
  const { t } = useTranslation();

  return (
    <section
      id="what"
      aria-labelledby="landing-what"
      className={`${SECTION_BOX} scroll-mt-4 py-14`}
    >
      <h2 id="landing-what" className={`mb-2 ${SECTION_HEADING}`}>
        {t("landing.what.title")}
      </h2>
      <p className={`mb-7 max-w-[640px] ${SECTION_INTRO}`}>{t("landing.what.intro")}</p>
      <div className={GRID_OF_280}>
        <OutputCard
          title={t("landing.what.lines.title")}
          body={t("landing.what.lines.body")}
          format="lines.zip"
        >
          <div
            aria-hidden="true"
            dir="rtl"
            lang="ar"
            style={LIGHT_CHECKERBOARD}
            className={`${DRAWING} flex flex-col justify-around px-3 py-1.5 font-quran text-[18px] leading-[1.3]`}
          >
            {LINE_SAMPLES.map((line) => (
              <div
                key={line}
                className="outline outline-1 outline-dashed outline-ov-line-selected/50"
              >
                {line}
              </div>
            ))}
          </div>
        </OutputCard>

        <OutputCard
          title={t("landing.what.ayat.title")}
          body={t("landing.what.ayat.body")}
          format="aya-bbox/v1"
        >
          <div
            aria-hidden="true"
            dir="rtl"
            lang="ar"
            className={`${DRAWN_PAGE} flex items-center justify-center gap-2 font-quran text-[20px]`}
          >
            <span className="rounded-[3px] bg-[var(--ov-aya-lit)] px-1.5 shadow-[0_0_0_1.5px_var(--ov-aya-lit-ring)]">
              {AYA_SAMPLE}
            </span>
            <span className="h-[34px] w-0.5 bg-ov-aya-cut" />
          </div>
        </OutputCard>

        <OutputCard
          title={t("landing.what.words.title")}
          body={t("landing.what.words.body")}
          format="mushaf-export/v2"
        >
          {/* Each word set twice in one place: whole, in the mark colour, then its
              letters alone on top in ink, so only the marks keep their colour. */}
          <div
            aria-hidden="true"
            dir="rtl"
            lang="ar"
            className={`${DRAWN_PAGE} flex items-center justify-center gap-3.5 font-quran text-[30px]`}
          >
            {MARKED_WORDS.map(({ marked, bare }) => (
              <span
                key={marked}
                className="relative rounded-[2px] text-ov-mark outline outline-[1.5px] outline-offset-1 outline-ov-word"
              >
                {marked}
                <span className="absolute inset-0 text-ov-body">{bare}</span>
              </span>
            ))}
          </div>
        </OutputCard>
      </div>
    </section>
  );
}

function OutputCard({
  title,
  body,
  format,
  children,
}: {
  title: string;
  body: string;
  /** The name of the download that carries it. */
  format: string;
  children: ReactNode;
}) {
  return (
    <article className={`${LANDING_CARD} flex flex-col gap-3.5`}>
      {children}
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
