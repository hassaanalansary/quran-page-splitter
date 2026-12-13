import { Link } from "@tanstack/react-router";
import { useTranslation } from "react-i18next";

import { TUTORIAL_HEADING, TutorialCard } from "./TutorialCard";
import { KeyTable } from "./TutorialKeys";
import { VIEWER_SECTION_ID } from "./tutorialSections";

/** "Reading a published mushaf": what the public viewer shows and how to drive it.
 * The viewer's "How to read this" links here. Its keys are MushafViewer's and
 * ViewerCanvas's (Ctrl + wheel). */
export function TutorialViewer() {
  const { t } = useTranslation();

  return (
    <TutorialCard id={VIEWER_SECTION_ID} className="bg-sheet">
      <h2 id={`${VIEWER_SECTION_ID}-heading`} className={TUTORIAL_HEADING}>
        {t("tutorial.viewer.title")}
      </h2>
      <p className="m-0 text-[15px] leading-[1.6] text-ink-2">{t("tutorial.viewer.body")}</p>
      <ul className="m-0 flex list-disc flex-col gap-2 ps-5 text-[15px] leading-normal text-ink-2 marker:text-ink-4">
        <li>{t("tutorial.viewer.layers", { show: t("viewer.show") })}</li>
        <li>{t("tutorial.viewer.word")}</li>
        <li>{t("tutorial.viewer.aya")}</li>
        <li>{t("tutorial.viewer.lineImages", { lines: t("viewer.mode.lines") })}</li>
        <li>{t("tutorial.viewer.notDone")}</li>
      </ul>
      <KeyTable
        rows={[
          { keys: ["←"], label: t("tutorial.keys.viewerNext") },
          { keys: ["→"], label: t("tutorial.keys.viewerPrevious") },
          { keys: ["Esc"], label: t("tutorial.keys.viewerClear") },
          { keys: ["Ctrl+wheel"], label: t("tutorial.keys.zoom") },
        ]}
      />
      <Link
        to="/gallery"
        className="inline-flex h-12 items-center self-start rounded-control bg-lapis px-5 text-[15px] font-bold text-on-lapis no-underline transition-colors hover:bg-lapis/90"
      >
        {t("tutorial.viewer.cta")}
      </Link>
    </TutorialCard>
  );
}
