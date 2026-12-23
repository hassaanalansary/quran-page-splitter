import { Link } from "@tanstack/react-router";
import { Moon, Sun } from "lucide-react";
import { useRef, useState } from "react";
import { useTranslation } from "react-i18next";

import { TextWithAppName } from "@/components/app/TextWithAppName";
import { ViewerLineStrips } from "@/components/viewer/ViewerLineStrips";
import { useNearViewport } from "@/hooks/use-near-viewport";
import { useSamplePage, type SamplePageData } from "@/lib/api";

import { SECTION_BOX, SECTION_HEADING, SECTION_INTRO, TEXT_LINK } from "./landingStyles";
import { SampleAyatView } from "./SampleAyatView";
import { SampleWordsView } from "./SampleWordsView";

type SampleView = "ayat" | "words" | "lines";
const SAMPLE_VIEWS: readonly SampleView[] = ["ayat", "words", "lines"];
type ReadingPage = "light" | "dark";
const READING_PAGES: readonly ReadingPage[] = ["light", "dark"];

/** A switch's pill and its buttons, as the Ink step's mode switch, on the card. */
const SWITCH = "inline-flex flex-none rounded-lg bg-sunk p-[3px]";
const switchButton = (on: boolean) =>
  `inline-flex h-[30px] cursor-pointer items-center gap-1.5 rounded-[6px] px-[13px] text-[13px] transition-colors ${
    on
      ? "bg-card font-bold text-ink shadow-[var(--shadow-card)]"
      : "font-medium text-ink-2 hover:text-ink"
  }`;

/**
 * "A finished page": one page of a published mushaf, picked at random, shown three
 * ways — its ayat on the scan, its words played one by one, and its line images on a
 * light or dark page. Read-only.
 *
 * Steps:
 *   1. wait until the section is near the screen;
 *   2. ask for a sample once;
 *   3. draw nothing while it comes, or when no page is finished.
 */
export function LandingSample() {
  const marker = useRef<HTMLDivElement>(null);
  const near = useNearViewport(marker);
  const sample = useSamplePage(near);
  if (!sample.data) return <div ref={marker} aria-hidden="true" />;
  return <SampleSection sample={sample.data} />;
}

function SampleSection({ sample }: { sample: SamplePageData }) {
  const { t } = useTranslation();
  const [view, setView] = useState<SampleView>("ayat");
  const [readingPage, setReadingPage] = useState<ReadingPage>("light");
  return (
    <section
      id="sample"
      aria-labelledby="landing-sample"
      className={`${SECTION_BOX} scroll-mt-4 py-14`}
    >
      <div className="mb-6 flex flex-wrap items-end justify-between gap-x-6 gap-y-3">
        <div>
          <h2 id="landing-sample" className={`mb-2 ${SECTION_HEADING}`}>
            {t("landing.sample.title")}
          </h2>
          <p className={`max-w-[640px] ${SECTION_INTRO}`}>
            <TextWithAppName text={t("landing.sample.intro")} />
          </p>
        </div>
        <Link
          to="/gallery/$mushafId/view"
          params={{ mushafId: sample.mushaf.id }}
          search={{ page: sample.page_number }}
          className={`text-[15px] ${TEXT_LINK}`}
        >
          {t("landing.sample.open")}
        </Link>
      </div>

      <div className="overflow-hidden rounded-card border border-rule bg-card">
        <div className="flex flex-wrap items-center gap-x-4 gap-y-2 border-b border-rule px-4 py-3">
          <div role="tablist" aria-label={t("landing.sample.views")} className={SWITCH}>
            {SAMPLE_VIEWS.map((value) => (
              <button
                key={value}
                id={`landing-sample-tab-${value}`}
                type="button"
                role="tab"
                aria-selected={view === value}
                aria-controls="landing-sample-view"
                onClick={() => setView(value)}
                className={switchButton(view === value)}
              >
                {t(`landing.sample.${value}`)}
              </button>
            ))}
          </div>
          <span dir="auto" className="ms-auto text-[13px] text-ink-2">
            {sample.mushaf.name} · {/* As the gallery shows a riwaya. */}
            {sample.mushaf.qiraa && <span className="capitalize">{sample.mushaf.qiraa} · </span>}
            {t("landing.sample.page", { page: sample.page_number })}
          </span>
        </div>

        <div className="flex flex-wrap items-center gap-x-4 gap-y-2 border-b border-rule bg-well px-4 py-2.5">
          <p className="m-0 max-w-[720px] flex-1 text-[13px] leading-[1.5] text-ink-2">
            {t(`landing.sample.${view}Hint`)}
          </p>
          {view === "lines" && (
            <div role="group" aria-label={t("landing.sample.readingPage")} className={SWITCH}>
              {READING_PAGES.map((value) => (
                <button
                  key={value}
                  type="button"
                  aria-pressed={readingPage === value}
                  onClick={() => setReadingPage(value)}
                  className={switchButton(readingPage === value)}
                >
                  {value === "light" ? (
                    <Sun size={14} aria-hidden="true" />
                  ) : (
                    <Moon size={14} aria-hidden="true" />
                  )}
                  {t(`landing.sample.${value}`)}
                </button>
              ))}
            </div>
          )}
        </div>

        <div
          id="landing-sample-view"
          role="tabpanel"
          aria-labelledby={`landing-sample-tab-${view}`}
          className="flex h-[min(680px,85vh)] flex-col"
        >
          {view === "ayat" && <SampleAyatView sample={sample} />}
          {view === "words" && <SampleWordsView sample={sample} />}
          {view === "lines" && (
            <div className="flex min-h-0 flex-1 flex-col overflow-auto">
              <ViewerLineStrips
                page={sample.page}
                lineImages={sample.line_images}
                surface={readingPage}
              />
            </div>
          )}
        </div>
      </div>
    </section>
  );
}
