import { ChevronRight } from "lucide-react";
import type { ReactNode } from "react";

import { useShownPreference } from "@/hooks/use-shown-preference";

/** One kind of thing that asks for a look: its name and how many, then its rows. The
 * name folds the rows away, on every page until it is pressed again; the count stays,
 * so a folded kind still says when a page has some. */
export function LookGroup({
  kind,
  title,
  count,
  children,
}: {
  /** Names the kind in the browser's memory of what is folded. */
  kind: "acknowledge" | "shortages" | "noise";
  title: string;
  count: number;
  children: ReactNode;
}) {
  const rows = useShownPreference(`calibration-look-${kind}-off`);
  return (
    <div className="flex flex-col gap-1.5">
      <button
        type="button"
        aria-expanded={rows.shown}
        onClick={() => rows.show(!rows.shown)}
        className="-mx-1.5 flex min-h-7 cursor-pointer items-center gap-1.5 rounded-control px-1.5 text-start transition-colors hover:bg-sheet"
      >
        <ChevronRight
          size={14}
          aria-hidden="true"
          className={`flex-none text-ink-4 transition-transform ${rows.shown ? "rotate-90" : "rtl:rotate-180"}`}
        />
        <span className="min-w-0 flex-1 text-[13px] font-semibold">{title}</span>
        <span className="font-mono text-[12px] text-warn-text">{count}</span>
      </button>
      {rows.shown && children}
    </div>
  );
}

/** A row that opens its line: where it is, what it is, and the word when known. */
export function LookRow({
  tag,
  title,
  word,
  disabled,
  onClick,
  children,
}: {
  tag: string;
  title: string;
  word?: string;
  disabled?: boolean;
  onClick: () => void;
  children: ReactNode;
}) {
  return (
    <button
      type="button"
      title={title}
      disabled={disabled}
      onClick={onClick}
      className="flex min-h-[34px] cursor-pointer items-center gap-2.5 rounded-control bg-warn-wash px-2.5 py-1 text-start transition-[filter] hover:brightness-[0.97] disabled:cursor-default"
    >
      <span className="flex-none font-mono text-[11.5px] font-semibold text-warn-text">{tag}</span>
      <span dir="auto" className="min-w-0 flex-1 text-[12.5px] leading-snug text-ink-2">
        {children}
      </span>
      {word && (
        <span lang="ar" dir="rtl" className="flex-none font-quran text-[17px] leading-normal">
          {word}
        </span>
      )}
    </button>
  );
}
