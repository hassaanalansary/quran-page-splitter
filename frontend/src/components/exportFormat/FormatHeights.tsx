import { useTranslation } from "react-i18next";

import { FormatParagraph, FormatSection } from "./FormatParts";

// Three lines of a page, valley to valley, and the middle one's cut padded past them.
const BAND_TOPS = [15, 75, 135];
const BAND_HEIGHT = 60;
const CUT_PADDING = 14;
// Strokes standing in for writing, the same on every line: [x, width].
const WRITING = [
  [40, 70],
  [122, 110],
  [244, 46],
  [302, 128],
  [442, 60],
  [514, 46],
];

/** A drawing of the band and the cut: lines meet at their valleys; a padded cut
 * reaches into the lines above and below. */
function BandAndCutDrawing({ label }: { label: string }) {
  const middle = BAND_TOPS[1];
  return (
    <svg
      viewBox="0 0 600 210"
      role="img"
      aria-label={label}
      className="block h-auto w-full max-w-[560px]"
    >
      {BAND_TOPS.map((top) => (
        <g key={top}>
          {WRITING.map(([x, width]) => (
            <rect
              key={x}
              x={x}
              y={top + 22}
              width={width}
              height={16}
              rx={8}
              className="fill-ink-4/45"
            />
          ))}
        </g>
      ))}
      <rect
        x={20}
        y={middle}
        width={560}
        height={BAND_HEIGHT}
        className="fill-gold-wash stroke-gold"
        strokeWidth={2}
      />
      {WRITING.map(([x, width]) => (
        <rect
          key={x}
          x={x}
          y={middle + 22}
          width={width}
          height={16}
          rx={8}
          className="fill-ink-3"
        />
      ))}
      {[...BAND_TOPS, BAND_TOPS[2] + BAND_HEIGHT].map((y) => (
        <line
          key={y}
          x1={8}
          x2={592}
          y1={y}
          y2={y}
          strokeDasharray="6 6"
          className="stroke-ink-4"
        />
      ))}
      <rect
        x={12}
        y={middle - CUT_PADDING}
        width={576}
        height={BAND_HEIGHT + 2 * CUT_PADDING}
        rx={4}
        className="fill-none stroke-lapis"
        strokeWidth={2.5}
      />
    </svg>
  );
}

function LegendSwatch({ className, label }: { className: string; label: string }) {
  return (
    <span className="inline-flex items-center gap-2 text-[13.5px] text-ink-2">
      <span
        className={`inline-block h-3.5 w-6 flex-none rounded-[3px] ${className}`}
        aria-hidden="true"
      />
      {label}
    </span>
  );
}

/** Band and cut: the one idea every height in the downloads turns on. */
export function FormatHeights() {
  const { t } = useTranslation();

  return (
    <FormatSection id="heights" title={t("exportFormat.heights.title")}>
      <FormatParagraph text={t("exportFormat.heights.intro")} />
      <figure className="m-0 flex flex-col gap-3 rounded-lg border border-rule-soft bg-sheet p-4">
        <BandAndCutDrawing label={t("exportFormat.heights.drawing")} />
        <figcaption className="flex flex-wrap gap-x-6 gap-y-2">
          <LegendSwatch
            className="border-2 border-gold bg-gold-wash"
            label={t("exportFormat.heights.bandLegend")}
          />
          <LegendSwatch
            className="border-2 border-lapis"
            label={t("exportFormat.heights.cutLegend")}
          />
          <LegendSwatch
            className="border-t-2 border-dashed border-ink-4"
            label={t("exportFormat.heights.valleyLegend")}
          />
        </figcaption>
      </figure>
      <FormatParagraph text={t("exportFormat.heights.band")} />
      <FormatParagraph text={t("exportFormat.heights.cut")} />
      <FormatParagraph text={t("exportFormat.heights.png")} />
    </FormatSection>
  );
}
