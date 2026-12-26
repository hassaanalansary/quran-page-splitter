import type { ReactNode } from "react";
import { useTranslation } from "react-i18next";

import type { PageChanges } from "@/lib/calibration/types";
import { cn } from "@/lib/utils";

/** The bar above the page's lines: what is to be said, and its buttons. */
function CanvasNotice({
  strong = false,
  title,
  text,
  children,
}: {
  strong?: boolean;
  title: string;
  text: string;
  children: ReactNode;
}) {
  return (
    <div
      role="status"
      className={cn(
        "mx-[18px] mt-2.5 flex flex-shrink-0 flex-wrap items-center gap-x-4 gap-y-2 rounded-lg border-s-4 px-3.5 py-2.5",
        strong ? "border-warn bg-warn-wash" : "border-rule-2 bg-sheet",
      )}
    >
      <span className="flex min-w-[240px] flex-1 flex-col gap-0.5">
        <strong className={cn("text-[13px] font-semibold", strong ? "text-warn-text" : "text-ink")}>
          {title}
        </strong>
        <span className="text-[12.5px] leading-snug text-ink-2">{text}</span>
      </span>
      <span className="flex flex-none flex-wrap items-center gap-2">{children}</span>
    </div>
  );
}

/** Something changed around the page since Ink read it: worth another look, and never
 * more than that — the page takes edits, previews and confirmation all the while. Only
 * other *ayat* are said strongly, since then the words themselves may be other words. */
export function PageChangeNotice({
  changes,
  keeping,
  disabled,
  onKeep,
  onTurnOff,
  processAgain,
}: {
  changes: PageChanges;
  keeping: boolean;
  disabled: boolean;
  onKeep: () => void;
  onTurnOff: () => void;
  /** The page's own process button, which knows when it may be pressed. */
  processAgain: ReactNode;
}) {
  const { t } = useTranslation();
  const list = (numbers: number[]) => numbers.join(t("calibration.changes.separator"));
  const what = [
    changes.every_line
      ? t("calibration.changes.everyLine")
      : changes.lines.length > 0 && t("calibration.changes.lines", { lines: list(changes.lines) }),
    changes.pages.length > 0 && t("calibration.changes.pages", { pages: list(changes.pages) }),
    t(changes.ayat_differ ? "calibration.changes.ayatDiffer" : "calibration.changes.stillStands"),
  ];
  return (
    <CanvasNotice
      strong={changes.ayat_differ}
      title={t("calibration.changes.title")}
      text={what.filter(Boolean).join(" ")}
    >
      <button
        type="button"
        onClick={onKeep}
        disabled={disabled || keeping}
        className="inline-flex h-9 cursor-pointer items-center justify-center rounded-control border border-ink bg-transparent px-3.5 text-[13px] font-semibold text-ink transition-colors hover:bg-sunk disabled:cursor-default disabled:opacity-50"
      >
        {keeping ? t("common.saving") : t("calibration.changes.keep")}
      </button>
      {processAgain}
      <button
        type="button"
        onClick={onTurnOff}
        className="h-9 cursor-pointer px-1 text-[12.5px] font-semibold text-ink-3 transition-colors hover:text-ink"
      >
        {t("calibration.changes.turnOff")}
      </button>
    </CanvasNotice>
  );
}

/** The one draft that takes no edits: an older version of the app made it. */
export function OldDraftNotice({ processAgain }: { processAgain: ReactNode }) {
  const { t } = useTranslation();
  return (
    <CanvasNotice
      strong
      title={t("calibration.statusOldDraft")}
      text={t("calibration.oldDraftHint")}
    >
      {processAgain}
    </CanvasNotice>
  );
}

/** The switch, in the page's own card, where notices turned off are turned on again. */
export function ChangeNoticesSwitch({
  shown,
  onShow,
}: {
  shown: boolean;
  onShow: (shown: boolean) => void;
}) {
  const { t } = useTranslation();
  return (
    <label className="flex cursor-pointer items-start gap-2 text-[12.5px] leading-snug text-ink-2">
      <input
        type="checkbox"
        checked={shown}
        onChange={(event) => onShow(event.target.checked)}
        className="mt-px h-4 w-4 flex-none accent-lapis"
      />
      <span className="flex flex-col gap-0.5">
        {t("calibration.changes.switch")}
        <span className="text-[11.5px] text-ink-3">{t("calibration.changes.switchHelp")}</span>
      </span>
    </label>
  );
}
