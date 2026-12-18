import { Link } from "@tanstack/react-router";
import type { ReactNode } from "react";
import { useTranslation } from "react-i18next";

import { TextWithCode } from "./TextWithCode";
import { FORMAT_SECTIONS, FORMAT_SECTION_TITLES } from "./formatSections";

const GROUP_LABEL =
  "px-2 pb-0.5 pt-2.5 text-[11.5px] font-bold uppercase tracking-[0.06em] text-gold-text rtl:tracking-normal";

function ContentsLink({
  id,
  indented,
  children,
}: {
  id: string;
  indented: boolean;
  children: ReactNode;
}) {
  return (
    <Link
      to="/export-format"
      hash={id}
      className={`rounded-control py-2 pe-2 text-[14px] text-ink no-underline transition-colors hover:bg-sunk ${indented ? "ps-4" : "ps-2"}`}
    >
      {children}
    </Link>
  );
}

/** The page's contents: a card that stays in view beside the sections on wide
 * screens, and sits above them on a phone. The full export's parts are grouped under
 * its name. */
export function FormatContents() {
  const { t } = useTranslation();
  const firstInExport = FORMAT_SECTIONS.findIndex((section) => section.inExport);

  return (
    <nav
      aria-label={t("exportFormat.contents.label")}
      className="flex flex-col gap-0.5 rounded-card border border-rule bg-sheet p-4 lg:sticky lg:top-6 lg:w-[260px] lg:flex-none"
    >
      <h2 className="m-0 px-2 pb-2 text-[12px] font-bold uppercase tracking-[0.08em] text-ink-3 rtl:tracking-normal">
        {t("exportFormat.contents.title")}
      </h2>
      {FORMAT_SECTIONS.map(({ id, inExport }, index) => (
        <div key={id} className="flex flex-col">
          {index === firstInExport && (
            <span className={GROUP_LABEL}>{t("exportFormat.contents.inExport")}</span>
          )}
          <ContentsLink id={id} indented={inExport}>
            <TextWithCode text={t(FORMAT_SECTION_TITLES[id])} />
          </ContentsLink>
        </div>
      ))}
    </nav>
  );
}
