import { Link } from "@tanstack/react-router";
import { Fragment, type ReactNode } from "react";
import { useTranslation } from "react-i18next";

import { PHASES } from "@/components/app/shell/context";
import { STEP_NUMBERS } from "@/components/landing/pipelineSteps";

import { STEP_SECTION_IDS, VIEWER_SECTION_ID } from "./tutorialSections";

const GROUP_LABEL =
  "px-2 pb-0.5 pt-2.5 text-[11.5px] font-bold uppercase tracking-[0.06em] text-gold-text rtl:tracking-normal";

function ContentsLink({ id, children }: { id: string; children: ReactNode }) {
  return (
    <Link
      to="/tutorial"
      hash={id}
      className="rounded-control px-2 py-2 text-[14px] text-ink no-underline transition-colors hover:bg-sunk"
    >
      {children}
    </Link>
  );
}

/** The tutorial's contents: a card that stays in view beside the sections on wide
 * screens, and sits above them on a phone. The steps are grouped by phase. */
export function TutorialContents() {
  const { t } = useTranslation();

  return (
    <nav
      aria-label={t("tutorial.contents.label")}
      className="flex flex-col gap-0.5 rounded-card border border-rule bg-sheet p-4 lg:sticky lg:top-6 lg:w-[260px] lg:flex-none"
    >
      <h2 className="m-0 px-2 pb-2 text-[12px] font-bold uppercase tracking-[0.08em] text-ink-3 rtl:tracking-normal">
        {t("tutorial.contents.title")}
      </h2>
      <ContentsLink id="start">{t("tutorial.start.title")}</ContentsLink>
      {PHASES.map(({ key: phase, steps }) => (
        <Fragment key={phase}>
          <span className={GROUP_LABEL}>{t(`shell.phase.${phase}`)}</span>
          {steps.map((step) => (
            <ContentsLink key={step} id={STEP_SECTION_IDS[step]}>
              {t("tutorial.contents.step", {
                number: STEP_NUMBERS.get(step),
                name: t(`header.steps.${step}`),
              })}
            </ContentsLink>
          ))}
        </Fragment>
      ))}
      <div className="mx-2 my-2.5 h-px bg-rule" />
      <ContentsLink id="publish">{t("tutorial.publish.title")}</ContentsLink>
      <ContentsLink id={VIEWER_SECTION_ID}>{t("tutorial.viewer.title")}</ContentsLink>
    </nav>
  );
}
