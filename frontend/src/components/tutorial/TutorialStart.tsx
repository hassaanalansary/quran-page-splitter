import { useTranslation } from "react-i18next";

import { TextWithAppName } from "@/components/app/TextWithAppName";
import { GRID_OF_220 } from "@/components/landing/landingStyles";

import { TUTORIAL_HEADING, TutorialCard } from "./TutorialCard";

// In the order you meet them: the account comes first, then the PDF and the qiraa,
// which are picked in the same form when the mushaf is created.
const NEEDS = ["account", "pdf", "qiraa"] as const;

/** "Before you start": what you need, where the in-app guides are, and Ctrl on a Mac. */
export function TutorialStart() {
  const { t } = useTranslation();

  return (
    <TutorialCard id="start">
      <h2 id="start-heading" className={TUTORIAL_HEADING}>
        {t("tutorial.start.title")}
      </h2>
      <div className={GRID_OF_220}>
        {NEEDS.map((need) => (
          <div key={need} className="rounded-lg border border-rule-soft bg-sheet px-4 py-3.5">
            <h3 className="m-0 mb-1 text-[15px] font-semibold">
              {t(`tutorial.start.${need}.title`)}
            </h3>
            <p className="m-0 text-[14px] leading-[1.55] text-ink-2">
              <TextWithAppName text={t(`tutorial.start.${need}.body`)} />
            </p>
          </div>
        ))}
      </div>
      <p className="m-0 text-[14px] leading-normal text-ink-2">
        {t("tutorial.start.guideNote", { guide: t("guide.title"), tour: t("guide.replayTour") })}
      </p>
      <p className="m-0 text-[14px] leading-normal text-ink-2">{t("tutorial.start.macNote")}</p>
    </TutorialCard>
  );
}
