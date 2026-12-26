import { Link } from "@tanstack/react-router";
import { useTranslation } from "react-i18next";

import type { StepInfo, StepSlug } from "@/components/app/details/helpers";
import { cn } from "@/lib/utils";

import { STEP_ROUTES } from "./context";

/** One step of the spine: its number (✓ once done), its name and a live sub-line. Folded,
 * only the number shows: the rest is its tooltip, still read to a screen reader, and a dot
 * stands for a sub-line that warns. */
export function SpineStep({
  slug,
  number,
  mushafId,
  info,
  current,
  folded,
}: {
  slug: StepSlug;
  number: number;
  mushafId: string;
  info: StepInfo | undefined;
  current: boolean;
  folded: boolean;
}) {
  const { t } = useTranslation();
  const name = t(`header.steps.${slug}`);
  const done = !current && info?.state === "done";
  return (
    <Link
      to={STEP_ROUTES[slug]}
      params={{ mushafId }}
      aria-current={current ? "page" : undefined}
      title={folded ? [name, info?.detail].filter(Boolean).join(" · ") : undefined}
      className={cn(
        "relative flex items-center gap-[11px] rounded-[7px] px-2.5 py-2 no-underline transition-colors",
        current ? "bg-lapis-wash text-lapis-text" : "text-ink hover:bg-sunk",
        folded && "lg:justify-center lg:px-0",
      )}
    >
      <span
        className={`relative flex h-6 w-6 flex-none items-center justify-center rounded-full text-[12px] font-bold ${
          current
            ? "bg-lapis text-on-lapis"
            : done
              ? "bg-done text-on-done"
              : "border-[1.5px] border-faint text-ink-3"
        }`}
      >
        {done ? "✓" : number}
        {folded && info?.warn && (
          <span
            className="absolute -end-1 -top-1 hidden h-2 w-2 rounded-full bg-warn lg:block"
            aria-hidden="true"
          />
        )}
      </span>
      <span className={cn("flex min-w-0 flex-col", folded && "lg:sr-only")}>
        <span className={`text-[14px] ${current ? "font-semibold" : "font-medium"}`}>{name}</span>
        {info && (
          <span
            className={`truncate text-[12px] max-lg:hidden ${
              info.warn ? "text-warn-text" : current ? "text-lapis-text" : "text-ink-3"
            }`}
          >
            {info.detail}
          </span>
        )}
      </span>
    </Link>
  );
}
