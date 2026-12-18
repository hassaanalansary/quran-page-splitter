import { useTranslation } from "react-i18next";

import inkBlobsModeImage from "@/assets/tutorial/ink-blobs-mode.png";
import linesTrimAndEraseImage from "@/assets/tutorial/lines-trim-and-erase.png";
import processSettingsImage from "@/assets/tutorial/process-settings.png";
import reviewLineAndCutsImage from "@/assets/tutorial/review-line-and-cuts.png";
import setupMarkFirstPageImage from "@/assets/tutorial/setup-mark-first-page.png";
import setupMarkLastPageImage from "@/assets/tutorial/setup-mark-last-page.png";
import templatesAyaSeparatorImage from "@/assets/tutorial/templates-aya-separator.png";
import templatesRubHizbSymbolImage from "@/assets/tutorial/templates-rub-hizb-symbol.png";
import templatesSajdaSymbolImage from "@/assets/tutorial/templates-sajda-symbol.png";
import templatesSuraHeaderImage from "@/assets/tutorial/templates-sura-header.png";

import type { StepSlug } from "@/components/app/details/helpers";
import { PHASES } from "@/components/app/shell/context";
import { EYEBROW } from "@/components/landing/landingStyles";
import { STEP_NUMBERS } from "@/components/landing/pipelineSteps";
import { cn } from "@/lib/utils";

import { TUTORIAL_HEADING, TutorialCard } from "./TutorialCard";
import { KeyTable, type KeyRow } from "./TutorialKeys";
import { StepScreenshots, type StepImage } from "./TutorialScreenshots";
import { STEP_SECTION_IDS } from "./tutorialSections";

/** What one step's section says. Steps 1 to 5 read the in-app guide's own strings
 * (guide.*) and take their tip from the tour (tour.*), so the tutorial and the guide
 * can't drift apart; Ink has a shorter version of its guide under tutorial.ink. */
interface StepContent {
  title: string;
  items: string[];
  tip: string;
  keys: KeyRow[];
  keysNote?: string;
  /** Screenshots of the step, in the order its list goes through them. */
  screenshots: StepImage[];
}

// Every shortcut below was checked against its handler:
// setup FilmstripViewer.onKeyDown; templates and process PageStage, use-space-pan,
// PageCanvas (Ctrl + wheel); review ReviewEditCanvas and the review route (undo);
// lines FinalizeCanvas and the finalize route (undo); ink CalibrationEditor's
// keyboard effect. Change them together.

function useStepContent(step: StepSlug): StepContent {
  const { t } = useTranslation();
  const pageStageKeys: KeyRow[] = [
    { keys: ["V"], label: t("tutorial.keys.selectTool") },
    { keys: ["H"], label: t("tutorial.keys.handTool") },
    { keys: ["Space"], label: t("tutorial.keys.holdToPan") },
    { keys: ["←"], label: t("tutorial.keys.nextPage") },
    { keys: ["→"], label: t("tutorial.keys.previousPage") },
    { keys: ["Ctrl+wheel"], label: t("tutorial.keys.zoom") },
  ];
  const undoKeys: KeyRow[] = [
    { keys: ["Ctrl+Z"], label: t("tutorial.keys.undo") },
    { keys: ["Ctrl+Shift+Z", "Ctrl+Y"], label: t("tutorial.keys.redo") },
  ];

  switch (step) {
    case "setup":
      return {
        title: t("tutorial.steps.setup"),
        items: [t("guide.setup.s1"), t("guide.setup.s2"), t("guide.setup.s3")],
        tip: t("tour.setup.t3_body"),
        keys: [
          { keys: ["←"], label: t("tutorial.keys.nextPage") },
          { keys: ["→"], label: t("tutorial.keys.previousPage") },
          { keys: ["Home", "End"], label: t("tutorial.keys.setupEnds") },
        ],
        keysNote: t("tutorial.keys.setupNote"),
        screenshots: [
          {
            src: setupMarkFirstPageImage,
            alt: t("tutorial.screenshots.setupFirst"),
            label: t("tutorial.screenshotLabels.setupFirst"),
          },
          {
            src: setupMarkLastPageImage,
            alt: t("tutorial.screenshots.setupLast"),
            label: t("tutorial.screenshotLabels.setupLast"),
          },
        ],
      };
    case "templates":
      return {
        title: t("tutorial.steps.templates"),
        items: [
          t("guide.templates.s1"),
          t("guide.templates.s2"),
          t("guide.templates.s2b"),
          t("guide.templates.s3"),
          t("guide.templates.s4"),
        ],
        tip: t("tour.templates.t2_body"),
        keys: pageStageKeys,
        screenshots: [
          {
            src: templatesSuraHeaderImage,
            alt: t("tutorial.screenshots.templates"),
            label: t("templates.name_sura_header"),
          },
          {
            src: templatesAyaSeparatorImage,
            alt: t("tutorial.screenshots.templatesAya"),
            label: t("templates.name_aya_separator"),
          },
          {
            src: templatesSajdaSymbolImage,
            alt: t("tutorial.screenshots.templatesSajda"),
            label: t("templates.name_sajda"),
          },
          {
            src: templatesRubHizbSymbolImage,
            alt: t("tutorial.screenshots.templatesRub"),
            label: t("templates.name_rub_hizb"),
          },
        ],
      };
    case "process":
      return {
        title: t("tutorial.steps.process"),
        items: [
          t("guide.process.s1"),
          t("guide.process.s2"),
          t("guide.process.s3"),
          t("guide.process.s4"),
          t("guide.process.s5"),
        ],
        tip: t("tour.process.t4_body"),
        keys: pageStageKeys,
        screenshots: [{ src: processSettingsImage, alt: t("tutorial.screenshots.process") }],
      };
    case "review":
      return {
        title: t("tutorial.steps.review"),
        items: [
          t("guide.review.s1"),
          t("guide.review.s2"),
          t("guide.review.s3"),
          t("guide.review.s4"),
          t("guide.review.s5"),
        ],
        tip: t("tour.review.t3_body"),
        keys: [
          { keys: ["↑", "↓"], label: t("tutorial.keys.reviewLines") },
          { keys: ["←", "→"], label: t("tutorial.keys.reviewNudge") },
          { keys: ["Delete", "Backspace"], label: t("tutorial.keys.reviewRemove") },
          { keys: ["V", "H"], label: t("tutorial.keys.selectOrHand") },
          { keys: ["Space"], label: t("tutorial.keys.holdToPan") },
          { keys: ["Ctrl+wheel"], label: t("tutorial.keys.zoom") },
          ...undoKeys,
        ],
        screenshots: [{ src: reviewLineAndCutsImage, alt: t("tutorial.screenshots.review") }],
      };
    case "finalize":
      return {
        title: t("tutorial.steps.finalize"),
        items: [
          t("guide.finalize.s1"),
          t("guide.finalize.s2"),
          t("guide.finalize.s3"),
          t("guide.finalize.s4"),
          t("guide.finalize.s5"),
        ],
        tip: t("tour.finalize.t3_body"),
        keys: [
          { keys: ["V", "E", "H"], label: t("tutorial.keys.finalizeTools") },
          { keys: ["Shift"], label: t("tutorial.keys.finalizeErase") },
          { keys: ["Space"], label: t("tutorial.keys.holdToPan") },
          { keys: ["Ctrl+wheel"], label: t("tutorial.keys.zoom") },
          ...undoKeys,
        ],
        screenshots: [{ src: linesTrimAndEraseImage, alt: t("tutorial.screenshots.finalize") }],
      };
    case "ink":
      return {
        title: t("tutorial.steps.ink"),
        items: [
          t("tutorial.ink.s1"),
          t("tutorial.ink.s2"),
          t("tutorial.ink.s3"),
          t("tutorial.ink.s4"),
          t("tutorial.ink.s5"),
        ],
        tip: t("tutorial.ink.tip", { ready: t("calibration.bulk.level.ready") }),
        keys: [
          { keys: ["N", "Shift+N"], label: t("tutorial.keys.inkLook") },
          { keys: ["←", "→"], label: t("tutorial.keys.inkBlob") },
          { keys: ["↓", "↑"], label: t("tutorial.keys.inkLine") },
          { keys: ["Shift+←", "Shift+→"], label: t("tutorial.keys.inkExtend") },
          { keys: ["Ctrl+←", "Ctrl+→"], label: t("tutorial.keys.inkWord") },
          { keys: ["B", "M"], label: t("tutorial.keys.inkRole") },
          { keys: ["1–9", "0"], label: t("tutorial.keys.inkType") },
          { keys: ["Shift+0–9"], label: t("tutorial.keys.inkAddType") },
          { keys: ["A"], label: t("tutorial.keys.inkAccept") },
          { keys: ["Delete"], label: t("tutorial.keys.inkErase") },
          { keys: ["Esc"], label: t("tutorial.keys.inkEscape") },
          { keys: ["Ctrl+S"], label: t("tutorial.keys.inkSave") },
          ...undoKeys,
        ],
        keysNote: t("tutorial.keys.inkNote"),
        screenshots: [{ src: inkBlobsModeImage, alt: t("tutorial.screenshots.ink") }],
      };
  }
}

/** The six steps, in pipeline order, each under its phase. */
export function TutorialSteps() {
  return (
    <>
      {PHASES.flatMap(({ key: phase, steps }) =>
        steps.map((step) => <TutorialStep key={step} step={step} phase={phase} />),
      )}
    </>
  );
}

function TutorialStep({ step, phase }: { step: StepSlug; phase: (typeof PHASES)[number]["key"] }) {
  const { t } = useTranslation();
  const id = STEP_SECTION_IDS[step];
  const content = useStepContent(step);

  return (
    <TutorialCard id={id} className="gap-6">
      <div className="flex min-w-0 max-w-[720px] flex-col gap-3">
        <p className={cn(EYEBROW, "font-bold")}>
          {t("guide.stepEyebrow", { n: STEP_NUMBERS.get(step), name: t(`shell.phase.${phase}`) })}
        </p>
        <h2 id={`${id}-heading`} className={TUTORIAL_HEADING}>
          {content.title}
        </h2>
        <ol className="m-0 flex list-decimal flex-col gap-2 ps-5 text-[15px] leading-[1.55] text-ink-2 marker:text-ink-4">
          {content.items.map((item) => (
            <li key={item} className="ps-1">
              {item}
            </li>
          ))}
        </ol>
        <p className="m-0 rounded-control bg-gold-wash px-3 py-2.5 text-[13.5px] leading-normal text-ink-2">
          <b className="font-semibold text-gold-text">{t("tutorial.tip")}</b> {content.tip}
        </p>
      </div>
      <StepScreenshots images={content.screenshots} title={content.title} />
      <KeyTable rows={content.keys} note={content.keysNote} />
    </TutorialCard>
  );
}
