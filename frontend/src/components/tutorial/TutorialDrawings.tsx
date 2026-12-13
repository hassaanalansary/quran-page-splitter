import { useTranslation } from "react-i18next";

import { DrawnMarkedWord, DrawnOrnament } from "@/components/landing/DrawnParts";
import { LIGHT_CHECKERBOARD } from "@/components/landing/drawnStyles";
import {
  CUT_SAMPLE,
  LINE_SAMPLES,
  MARKED_WORDS,
  SURA_TITLE,
} from "@/components/landing/quranSamples";

// The small pictures beside each step: drawn stand-ins for the step's screen, on the
// canvas well like the real one. Pages and lines stay light in both themes, as scans
// do; the text in them scales with the picture's width.

const DRAWING_BOX =
  "@container flex min-h-[180px] min-w-0 flex-[1_1_280px] rounded-lg bg-well p-[18px]";

/** The filmstrip with the first and last Quran pages marked; the pages either side
 * (front and back matter) faded. */
export function SetupDrawing() {
  const { t } = useTranslation();
  const pages = ["faded", "first", "plain", "plain", "last", "faded"] as const;

  return (
    <div aria-hidden="true" className={`${DRAWING_BOX} items-end justify-center gap-2.5`}>
      {pages.map((kind, index) =>
        kind === "first" || kind === "last" ? (
          <div key={index} className="flex max-w-[62px] flex-1 flex-col items-center gap-1.5">
            <span className="text-[11px] font-bold text-done-text">
              {t(`tutorial.drawing.${kind}`)}
            </span>
            <div className="aspect-[62/88] w-full border-2 border-done bg-page" />
          </div>
        ) : (
          <div
            key={index}
            className={`aspect-[54/76] max-w-[54px] flex-1 border border-page-frame bg-page ${
              kind === "faded" ? "opacity-55" : ""
            }`}
          />
        ),
      )}
    </div>
  );
}

/** A sura header and an aya-end ornament, each in its dashed capture, and the
 * header's variable area in red. */
export function TemplatesDrawing() {
  const { t } = useTranslation();

  return (
    <div aria-hidden="true" className={`${DRAWING_BOX} flex-col justify-center gap-3.5`}>
      <div className="relative mx-1.5 border border-band-frame bg-band py-1 text-center">
        <span lang="ar" className="font-quran text-[20px] text-ov-text">
          {SURA_TITLE}
        </span>
        <span className="absolute -inset-1.5 border-2 border-dashed border-lapis" />
        <span className="absolute inset-y-0.5 start-[38%] end-[38%] border-2 border-ov-remove bg-ov-remove/10" />
      </div>
      <div className="flex justify-center">
        <span
          lang="ar"
          className="relative inline-flex h-[34px] w-[34px] items-center justify-center rounded-full border-2 border-ov-ornament bg-page font-quran text-[18px] text-ov-body"
        >
          ٥
          <span className="absolute -inset-[7px] border-2 border-dashed border-lapis" />
        </span>
      </div>
      <p className="m-0 text-center text-[12px] text-ink-2">{t("tutorial.drawing.templates")}</p>
    </div>
  );
}

/** A page with the text-region bounds dashed round its header and lines. */
export function ProcessDrawing() {
  return (
    <div aria-hidden="true" className={`${DRAWING_BOX} items-center justify-center`}>
      <div className="relative flex h-[230px] w-[170px] flex-col justify-between border border-page-frame bg-page px-[18px] py-[22px]">
        <span className="absolute inset-x-2.5 inset-y-3.5 border-2 border-dashed border-ov-bounds" />
        <div className="h-2.5 border border-band-frame bg-band" />
        {Array.from({ length: 6 }).map((_, index) => (
          <div key={index} className="h-[7px] rounded-[2px] bg-ov-text/55" />
        ))}
      </div>
    </div>
  );
}

/** A selected line with an aya-end ornament and its cut picked out. */
export function ReviewDrawing() {
  return (
    <div aria-hidden="true" className={`${DRAWING_BOX} items-center justify-center`}>
      <div
        dir="rtl"
        lang="ar"
        className="flex items-center gap-2 border border-page-frame bg-page px-3 py-2 font-quran leading-[1.9] text-ov-body outline outline-2 -outline-offset-2 outline-ov-line-selected [font-size:clamp(14px,7.4cqi,21px)]"
      >
        <span>{CUT_SAMPLE.before}</span>
        <DrawnOrnament number="٢" cutLit />
        <span>{CUT_SAMPLE.after}</span>
      </div>
    </div>
  );
}

/** One line image over a checkerboard, its trimmed top and bottom edges in blue. */
export function LinesDrawing() {
  const { t } = useTranslation();

  return (
    <div aria-hidden="true" className={`${DRAWING_BOX} flex-col justify-center gap-2`}>
      <div
        dir="rtl"
        lang="ar"
        style={LIGHT_CHECKERBOARD}
        className="border-y-[3px] border-ov-line-selected text-center font-quran leading-[2] text-ov-body [font-size:clamp(14px,7.4cqi,20px)]"
      >
        {LINE_SAMPLES[0]}
      </div>
      <p className="m-0 text-center font-mono text-[11.5px] text-ink-2">
        {t("tutorial.drawing.lines", { file: "line-02.png" })}
      </p>
    </div>
  );
}

/** Words in their boxes with their marks in the mark colour, each with its badge of
 * pieces of writing given against expected. */
export function InkDrawing() {
  return (
    <div
      aria-hidden="true"
      dir="rtl"
      className={`${DRAWING_BOX} items-center justify-center gap-3.5`}
    >
      {MARKED_WORDS.map((word) => (
        <div key={word.marked} className="flex flex-col items-center gap-1">
          <span
            lang="ar"
            className="bg-page px-1 font-quran leading-[1.7] [font-size:clamp(22px,11cqi,38px)]"
          >
            <DrawnMarkedWord marked={word.marked} bare={word.bare} />
          </span>
          <span
            dir="ltr"
            className="rounded-pill bg-done-wash px-[7px] py-px text-[11px] font-bold text-done-text"
          >
            {word.paws}/{word.paws}
          </span>
        </div>
      ))}
    </div>
  );
}
