import { HelpCircle, PanelLeftClose, PanelLeftOpen } from "lucide-react";
import { useTranslation } from "react-i18next";

import type { StepSlug } from "@/components/app/details/helpers";
import { useShownPreference } from "@/hooks/use-shown-preference";
import type { MushafDetail } from "@/lib/api";
import { openGuide } from "@/lib/guide";
import { cn } from "@/lib/utils";

import { PHASES, useStepStates } from "./context";
import { SpineIdentity } from "./SpineIdentity";
import { SpineStep } from "./SpineStep";

/**
 * The spine: the mushaf's identity block, then every step in its phase, the current one
 * picked out. It folds to a narrow rail of the cover and the step numbers, which gives its
 * width to the canvas; the browser remembers that for every step and mushaf. On narrow
 * screens it is a row above the canvas instead, which never folds — so everything folding
 * changes is `lg:` only.
 */
export function Spine({ mushaf, active }: { mushaf: MushafDetail; active: StepSlug }) {
  const { t } = useTranslation();
  const states = useStepStates(mushaf);
  const names = useShownPreference("shell-spine-names-off");
  const folded = !names.shown;
  const foldLabel = t(folded ? "shell.unfoldSpine" : "shell.foldSpine");
  const FoldIcon = folded ? PanelLeftOpen : PanelLeftClose;
  const order = PHASES.flatMap((phase) => phase.steps);

  return (
    <nav
      aria-label={t("shell.pipeline")}
      className={cn(
        "flex w-[236px] flex-none flex-col overflow-y-auto border-e border-rule bg-sheet max-lg:w-full max-lg:flex-row max-lg:items-stretch max-lg:overflow-x-auto max-lg:overflow-y-hidden max-lg:border-b max-lg:border-e-0",
        folded && "lg:w-[60px]",
      )}
    >
      <SpineIdentity mushaf={mushaf} active={active} states={states} folded={folded} />

      <div
        className={cn(
          "relative flex flex-1 flex-col gap-0.5 px-2.5 pb-3 pt-2 max-lg:flex-row max-lg:items-center max-lg:gap-4 max-lg:py-2",
          folded && "lg:px-2",
        )}
      >
        {/* One button in both states, so the keyboard's focus stays on it. Open, it sits
            on the first phase's row, at its end. */}
        <button
          type="button"
          aria-expanded={!folded}
          aria-label={foldLabel}
          title={foldLabel}
          onClick={() => names.show(folded)}
          className={cn(
            "flex h-[26px] w-[26px] flex-none cursor-pointer items-center justify-center rounded-[6px] text-ink-3 transition-colors hover:bg-sunk hover:text-ink max-lg:hidden",
            folded ? "mb-1 self-center" : "absolute end-2.5 top-[15px]",
          )}
        >
          <FoldIcon size={16} className="rtl:-scale-x-100" aria-hidden="true" />
        </button>
        {PHASES.map((phase) => (
          <div
            key={phase.key}
            className={cn(
              "flex flex-col gap-0.5 max-lg:flex-row max-lg:items-center",
              folded && "lg:border-t lg:border-rule-soft lg:pt-1.5 lg:[&:not(:last-child)]:pb-1",
            )}
          >
            <span
              className={cn(
                "px-2.5 pb-1 pt-3 text-[11px] font-semibold uppercase tracking-[0.08em] text-ink-4 max-lg:hidden",
                folded && "lg:hidden",
              )}
            >
              {t(`shell.phase.${phase.key}`)}
            </span>
            {phase.steps.map((slug) => (
              <SpineStep
                key={slug}
                slug={slug}
                number={order.indexOf(slug) + 1}
                mushafId={mushaf.id}
                info={states.steps.get(slug)}
                current={slug === active}
                folded={folded}
              />
            ))}
          </div>
        ))}
      </div>

      <div
        className={cn(
          "flex-none border-t border-rule-soft px-4 pb-4 pt-3 max-lg:hidden",
          folded && "flex justify-center px-0",
        )}
      >
        <button
          type="button"
          onClick={openGuide}
          title={folded ? t("shell.howItWorks") : undefined}
          aria-label={folded ? t("shell.howItWorks") : undefined}
          className="inline-flex cursor-pointer items-center gap-2 text-[13px] font-semibold text-lapis-text hover:underline"
        >
          <HelpCircle
            className={folded ? "h-[18px] w-[18px]" : "h-[15px] w-[15px]"}
            aria-hidden="true"
          />
          {!folded && t("shell.howItWorks")}
        </button>
      </div>
    </nav>
  );
}
