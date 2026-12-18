import { Link } from "@tanstack/react-router";
import { ArrowRight } from "lucide-react";
import { useTranslation } from "react-i18next";

import { SECTION_BOX } from "./landingStyles";
import { SAMPLE_WORD } from "./quranSamples";

// A word as the full export writes it, with the sample numbers the export-format page
// and docs/EXPORT_FORMAT.md use: the line was cut from page x 100, so 2410 on the page
// is 2310 in the PNG; on the page the word is as tall as the line's band (116), in the
// PNG as tall as the PNG (140).
const SAMPLE_JSON = `{
  "ref": "2:5:1",
  "text": "${SAMPLE_WORD}",
  "box": { "page": [2410, 300, 186, 116],
           "png":  [2310,   0, 186, 140] },
  "blobs": [12, 13, 15]
}

png_x = page_x - crop_x + offset_x`;

const DOWNLOADS = ["coordinates", "lines", "export"] as const;

/** "Built for Mushaf apps": the two coordinate spaces, the three downloads, a word
 * from the export and the link to its format. */
export function LandingDevelopers() {
  const { t } = useTranslation();

  return (
    <section
      id="developers"
      aria-labelledby="landing-developers"
      className="scroll-mt-4 bg-deep text-on-deep"
    >
      <div className={`${SECTION_BOX} flex flex-wrap items-start gap-x-14 gap-y-8 py-16`}>
        <div className="flex min-w-0 flex-[1_1_380px] flex-col gap-3.5">
          <h2
            id="landing-developers"
            className="m-0 font-display text-[28px] font-semibold leading-[1.2] sm:text-[34px]"
          >
            {t("landing.developers.title")}
          </h2>
          <p className="m-0 text-[16px] leading-[1.6] text-on-deep-2">
            {t("landing.developers.body")}
          </p>
          <ul className="m-0 flex list-disc flex-col gap-2 ps-[18px] text-[15px] leading-normal">
            {DOWNLOADS.map((download) => (
              <li key={download}>
                <b className="font-semibold">{t(`landing.developers.${download}.name`)}</b>{" "}
                {t(`landing.developers.${download}.detail`)}
              </li>
            ))}
          </ul>
          <Link
            to="/export-format"
            className="inline-flex items-center gap-1.5 self-start text-[15px] font-semibold text-gold-on-deep no-underline hover:underline"
          >
            {t("landing.developers.formatLink")}
            <ArrowRight className="h-3.5 w-3.5 rtl:rotate-180" aria-hidden="true" />
          </Link>
        </div>
        <figure className="m-0 min-w-0 flex-[1_1_480px]">
          <figcaption className="sr-only">{t("landing.developers.sampleLabel")}</figcaption>
          <pre
            dir="ltr"
            className="m-0 overflow-x-auto rounded-card bg-term px-[22px] py-5 font-mono text-[13px] leading-[1.65] text-on-term"
          >
            {SAMPLE_JSON}
          </pre>
        </figure>
      </div>
    </section>
  );
}
