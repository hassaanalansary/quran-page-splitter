import { useTranslation } from "react-i18next";

import type { ExportPage } from "@/lib/api";

type Props = {
  page: ExportPage;
  /** Exported line PNG URLs, by line number. */
  lineImages: Record<string, string>;
};

/** A transparent PNG shows the well through it: the usual checkerboard, in the app's own rules. */
const CHECKERBOARD = {
  backgroundColor: "var(--card)",
  backgroundImage:
    "linear-gradient(45deg, var(--sunk) 25%, transparent 25%, transparent 75%, var(--sunk) 75%), linear-gradient(45deg, var(--sunk) 25%, transparent 25%, transparent 75%, var(--sunk) 75%)",
  backgroundSize: "16px 16px",
  backgroundPosition: "0 0, 8px 8px",
};

/** "Line images": each exported line PNG as an app receives it, in line order. */
export function ViewerLineStrips({ page, lineImages }: Props) {
  const { t } = useTranslation();

  return (
    <div className="canvas-well flex-1 px-5 py-7 lg:overflow-auto">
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
              <figcaption className="flex justify-between gap-3 font-mono text-[12px] text-ink-2">
                <span dir="ltr">
                  {file}
                  {kind && <span className="ms-2 font-sans text-ink-3">{kind}</span>}
                </span>
                <span dir="ltr">
                  {t("viewer.lineStrips.size", { w: line.png.size[0], h: line.png.size[1] })}
                </span>
              </figcaption>
              {url && line.png.exported ? (
                <div className="border border-rule-2" style={CHECKERBOARD}>
                  <img
                    src={url}
                    alt={t("viewer.lineStrips.alt", { line: line.line, page: page.page })}
                    loading="lazy"
                    className="block h-auto w-full"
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
        <p className="m-0 mt-1 text-[13px] leading-[1.55] text-ink-2">
          {t("viewer.lineStrips.note")}
        </p>
      </div>
    </div>
  );
}
