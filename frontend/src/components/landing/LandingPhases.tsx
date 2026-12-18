import { Link } from "@tanstack/react-router";
import { useTranslation } from "react-i18next";

import { PHASES } from "@/components/app/shell/context";
import { cn } from "@/lib/utils";

import {
  EYEBROW,
  GRID_OF_300,
  LANDING_CARD,
  SECTION_BOX,
  SECTION_HEADING,
  SECTION_INTRO,
  TEXT_LINK,
} from "./landingStyles";
import { STEP_NUMBERS } from "./pipelineSteps";

/** "How it works": the three phases with each step in a sentence, then the tutorial. */
export function LandingPhases() {
  const { t } = useTranslation();

  return (
    <section
      id="how"
      aria-labelledby="landing-how"
      className="scroll-mt-4 border-y border-rule bg-sheet"
    >
      <div className={`${SECTION_BOX} py-16`}>
        <h2 id="landing-how" className={`mb-2 ${SECTION_HEADING}`}>
          {t("landing.how.title")}
        </h2>
        <p className={`mb-8 max-w-[680px] ${SECTION_INTRO}`}>{t("landing.how.intro")}</p>
        <ol className={`m-0 list-none p-0 ${GRID_OF_300}`}>
          {PHASES.map(({ key: phase, steps }, index) => (
            <li key={phase} className={`${LANDING_CARD} flex flex-col gap-3`}>
              <h3 className={cn(EYEBROW, "font-bold")}>
                {t("landing.how.phase", {
                  number: index + 1,
                  name: t(`shell.phase.${phase}`),
                })}
              </h3>
              <ol className="m-0 flex list-none flex-col gap-2.5 p-0 text-[14.5px] leading-[1.55] text-ink-2">
                {steps.map((step) => (
                  <li key={step}>
                    <b className="font-semibold text-ink">
                      {t("landing.how.stepName", {
                        number: STEP_NUMBERS.get(step),
                        name: t(`header.steps.${step}`),
                      })}
                    </b>{" "}
                    {t(`landing.how.steps.${step}`)}
                  </li>
                ))}
              </ol>
            </li>
          ))}
        </ol>
        <Link to="/tutorial" className={`mt-6 inline-flex text-[15px] ${TEXT_LINK}`}>
          {t("landing.how.tutorialLink")}
        </Link>
      </div>
    </section>
  );
}
