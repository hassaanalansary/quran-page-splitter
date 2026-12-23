import type { CSSProperties } from "react";
import { useTranslation } from "react-i18next";

import type { ExportLine, ExportPage } from "@/lib/api";

/** What the lines are drawn on: the checkerboard that shows their transparency, or a
 * reading app's light or dark page. */
export type LineStripSurface = "checkerboard" | "light" | "dark";

type Props = {
  page: ExportPage;
  /** Exported line PNG URLs, by line number. */
  lineImages: Record<string, string>;
  surface?: LineStripSurface;
};

/** A reading app's two pages, the same whatever the site's own theme. */
const READING_PAGE: Record<Exclude<LineStripSurface, "checkerboard">, CSSProperties> = {
  light: { backgroundColor: "#fbf8f1", color: "#5b5548" },
  dark: { backgroundColor: "#16181c", color: "#a9a397" },
};

/** A transparent PNG shows the well through it: the usual checkerboard, in the app's own rules. */
const CHECKERBOARD = {
  backgroundColor: "var(--card)",
  backgroundImage:
    "linear-gradient(45deg, var(--sunk) 25%, transparent 25%, transparent 75%, var(--sunk) 75%), linear-gradient(45deg, var(--sunk) 25%, transparent 25%, transparent 75%, var(--sunk) 75%)",
  backgroundSize: "16px 16px",
  backgroundPosition: "0 0, 8px 8px",
};

/** On a dark page, a text or besmella line's ink turns light — its file is ink on
 * transparency, black or ink-as-alpha alike — and a sura header keeps its colours. */
function lineImageStyle(line: ExportLine, surface: LineStripSurface): CSSProperties | undefined {
  return surface === "dark" && line.type !== "sura_header" ? { filter: "invert(1)" } : undefined;
}

/** "Line images": each exported line PNG as an app receives it, in line order — on
 * the checkerboard, or on a reading app's light or dark page. */
export function ViewerLineStrips({ page, lineImages, surface = "checkerboard" }: Props) {
  const { t } = useTranslation();
  const onCheckerboard = surface === "checkerboard";

  return (
    <div
      className={`flex-1 px-5 py-7 lg:overflow-auto ${onCheckerboard ? "canvas-well" : ""}`}
      style={onCheckerboard ? undefined : READING_PAGE[surface]}
    >
      <div className="mx-auto flex w-full max-w-[860px] flex-col gap-2.5">
        {page.lines.map((line) => {
          const url = lineImages[String(line.line)];
          const file = `line-${String(line.line).padStart(2, "0")}.png`;
          const kind =
            line.type === "sura_header"
              ? t("viewer.lineStrips.suraHeader")
              : line.type === "besmella"
                ? t("viewer.lineStrips.besmella")
                : null;
          return (
            <figure key={line.line} className="m-0 flex flex-col gap-1">
              <figcaption
                className={`flex justify-between gap-3 font-mono text-[12px] ${onCheckerboard ? "text-ink-2" : ""}`}
              >
                <span dir="ltr">
                  {file}
                  {kind && (
                    <span className={`ms-2 font-sans ${onCheckerboard ? "text-ink-3" : ""}`}>
                      {kind}
                    </span>
                  )}
                </span>
                <span dir="ltr">
                  {t("viewer.lineStrips.size", { w: line.png.size[0], h: line.png.size[1] })}
                </span>
              </figcaption>
              {url && line.png.exported ? (
                <div
                  className={onCheckerboard ? "border border-rule-2" : undefined}
                  style={onCheckerboard ? CHECKERBOARD : undefined}
                >
                  <img
                    src={url}
                    alt={t("viewer.lineStrips.alt", { line: line.line, page: page.page })}
                    loading="lazy"
                    className="block h-auto w-full"
                    style={lineImageStyle(line, surface)}
                  />
                </div>
              ) : (
                <div className="rounded-[4px] border border-dashed border-rule-2 bg-card px-3 py-2.5 text-[13px] text-ink-3">
                  {t("viewer.lineStrips.notExported")}
                </div>
              )}
            </figure>
          );
        })}
        {onCheckerboard && (
          <p className="m-0 mt-1 text-[13px] leading-[1.55] text-ink-2">
            {t("viewer.lineStrips.note")}
          </p>
        )}
      </div>
    </div>
  );
}
