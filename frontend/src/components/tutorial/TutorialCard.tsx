import type { ReactNode } from "react";

import { cn } from "@/lib/utils";

/** A tutorial section's heading. */
export const TUTORIAL_HEADING =
  "m-0 font-display text-[24px] font-semibold leading-[1.2] sm:text-[26px]";

/** One section of the tutorial: a card with an anchor, labelled by its heading. */
export function TutorialCard({
  id,
  className,
  children,
}: {
  id: string;
  className?: string;
  children: ReactNode;
}) {
  return (
    <section
      id={id}
      aria-labelledby={`${id}-heading`}
      className={cn(
        "flex scroll-mt-6 flex-col gap-3.5 rounded-panel border border-rule bg-card px-5 py-[26px] sm:px-7",
        className,
      )}
    >
      {children}
    </section>
  );
}
