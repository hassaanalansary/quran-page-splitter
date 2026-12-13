import { useTranslation } from "react-i18next";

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

// The app's three phases and six steps, named with the same keys the workspace's
// spine uses, so a step is called the same thing here and inside the app.
const PHASES = [
  { phase: "prepare", steps: ["setup", "templates"] },
  { phase: "linesAyat", steps: ["process", "review", "finalize"] },
  { phase: "words", steps: ["ink"] },
] as const;

/** Each step's number in the whole pipeline, counted on across the phases. */
const STEP_NUMBERS = new Map<string, number>(
  PHASES.flatMap(({ steps }) => steps).map((step, index) => [step, index + 1]),
);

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
          {PHASES.map(({ phase, steps }, index) => (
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
        {/* A plain link until the tutorial's route exists. */}
        <a href="/tutorial" className={`mt-6 inline-flex text-[15px] ${TEXT_LINK}`}>
          {t("landing.how.tutorialLink")}
        </a>
      </div>
    </section>
  );
}
