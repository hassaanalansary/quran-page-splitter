import { useTranslation } from "react-i18next";

/** How many pages of a new PDF have their image. Nobody has to wait for it. */
export function PagesReadyBar({ ready, total }: { ready: number; total: number }) {
  const { t } = useTranslation();
  return (
    <div className="flex flex-shrink-0 items-center gap-3 px-4 pb-2.5 text-[12.5px] text-ink-2">
      <span className="whitespace-nowrap tabular-nums">
        {t("setup.pagesReady", { ready, total })}
      </span>
      <div
        role="progressbar"
        aria-label={t("setup.pagesReady", { ready, total })}
        aria-valuenow={ready}
        aria-valuemax={total}
        className="h-1 min-w-0 flex-1 overflow-hidden rounded-full bg-sunk"
      >
        <div
          className="h-full rounded-full bg-lapis transition-[width] duration-700"
          style={{ width: `${(ready / total) * 100}%` }}
        />
      </div>
    </div>
  );
}
