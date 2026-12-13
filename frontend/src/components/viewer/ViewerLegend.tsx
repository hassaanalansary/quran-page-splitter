import type { CSSProperties } from "react";
import { useTranslation } from "react-i18next";

type LegendKey = "lineBox" | "lineCut" | "ayaCut" | "ornament" | "wordBox" | "haraka";

/** What each mark on the page means, in the colours the overlay draws them in. */
const ITEMS: { key: LegendKey; swatch: CSSProperties }[] = [
  {
    key: "lineBox",
    swatch: {
      width: 14,
      height: 10,
      background: "color-mix(in srgb, var(--ov-line-selected) 12%, transparent)",
      outline: "1px solid var(--ov-line)",
    },
  },
  { key: "lineCut", swatch: { width: 14, borderTop: "1px dashed var(--ov-line-selected)" } },
  { key: "ayaCut", swatch: { width: 3, height: 12, background: "var(--ov-aya-cut)" } },
  {
    key: "ornament",
    swatch: { width: 12, height: 12, borderRadius: 3, border: "2px solid var(--ov-ornament)" },
  },
  { key: "wordBox", swatch: { width: 14, height: 10, outline: "1.5px solid var(--ov-word)" } },
  {
    key: "haraka",
    swatch: {
      width: 8,
      height: 6,
      background: "color-mix(in srgb, var(--ov-mark) 22%, transparent)",
      outline: "1.25px solid var(--ov-mark)",
    },
  },
];

export function ViewerLegend() {
  const { t } = useTranslation();
  return (
    <div className="flex flex-wrap justify-center gap-x-[18px] gap-y-2 border-t border-rule bg-well px-4 py-2.5 text-[12.5px] text-ink-2">
      {ITEMS.map((item) => (
        <span key={item.key} className="inline-flex items-center gap-1.5">
          <span aria-hidden="true" className="box-border inline-block" style={item.swatch} />
          {t(`viewer.legend.${item.key}`)}
        </span>
      ))}
    </div>
  );
}
